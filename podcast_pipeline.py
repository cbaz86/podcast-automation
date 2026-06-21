#!/usr/bin/env python3
"""
Matt & Bob Podcast Automation Pipeline

This script automates:
1. Checking RSS feed for new episodes
2. Downloading the podcast MP3
3. Transcribing with WhisperX
4. Analyzing with Claude API
5. Sending notification for approval
6. Posting to WordPress upon approval

Author: Built with Claude
"""

import os
import sys
import json
import re
import subprocess
import smtplib
import hashlib
import time
from pathlib import Path
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional
import xml.etree.ElementTree as ET
import urllib.request
import urllib.parse

# ============================================================================
# CONFIGURATION - Edit these values
# ============================================================================

CONFIG = {
    # Paths (adjust for your Mac Mini)
    "base_dir": os.path.expanduser("~/podcast-automation"),
    "downloads_dir": os.path.expanduser("~/podcast-automation/downloads"),
    "transcripts_dir": os.path.expanduser("~/podcast-automation/transcripts"),
    "outputs_dir": os.path.expanduser("~/podcast-automation/outputs"),
    
    # RSS Feed
    "rss_url": "https://www.omnycontent.com/d/playlist/996e7c64-6e19-4a72-a184-ab49013497f4/694cb94c-eaaa-41d6-b929-ae19016dba19/8476ebeb-88d6-4e84-8a9e-ae19016fb4e6/podcast.rss",
    
    # Claude API
    "anthropic_api_key": os.environ.get("ANTHROPIC_API_KEY", ""),
    "claude_model": "claude-sonnet-4-20250514",  # Good balance of speed/quality
    
    # WordPress
    "wordpress_url": os.environ.get("WORDPRESS_URL", ""),  # e.g., https://yourdomain.com
    "wordpress_user": os.environ.get("WORDPRESS_USER", ""),
    "wordpress_app_password": os.environ.get("WORDPRESS_APP_PASSWORD", ""),
    
    # Email notifications
    "smtp_server": "smtp.gmail.com",
    "smtp_port": 587,
    "email_sender": os.environ.get("EMAIL_SENDER", ""),
    "email_password": os.environ.get("EMAIL_PASSWORD", ""),  # Gmail App Password
    "email_recipient": os.environ.get("EMAIL_RECIPIENT", ""),
    
    # WhisperX settings
    "whisperx_model": "large-v2",
    "whisperx_language": "en",
    
    # Processing
    "state_file": os.path.expanduser("~/podcast-automation/state.json"),
}

# ============================================================================
# PROMPTS FOR CLAUDE - Your exact prompts from the manual process
# ============================================================================

SYSTEM_PROMPT = """You are analyzing transcripts from "Mornings with Matt and Bob", 
a radio show on 93.7 KLBJ FM in Austin, Texas. The three main hosts are Matt Bearden, 
Bob Fonseca, and Chuy. Provide detailed, well-organized responses. 
If timestamps are present in the transcript, include them in your answers."""

PROMPT_SECTION_1 = """I'm providing the first third of today's radio show transcript.

Please analyze and provide:
- Is it a Hot Dog Friday Show?
- What food items/restaurants were talked about?
- Were there any news stories discussed?
- What was the "Click Click Boom" segment about? List any clickbait news mentioned.
- Were there any funny moments or memorable quotes?
- Were there any phone callers? Who and what was the call about?
- Provide a 5 paragraph summary of Bob's Rock and Roll News segment.
- Did anyone get a rock and roll shoutout/salute?
- List all bands mentioned during Bob's Rock and Roll News segment.
- Provide a 3 paragraph summary of this portion (excluding Bob's Rock and Roll News).

Include timestamps in your answers where available.

TRANSCRIPT:
{transcript}"""

PROMPT_SECTION_2 = """I'm providing the second third of today's radio show transcript.

Please analyze and provide:
- What food items/restaurants were talked about?
- Were there any news stories discussed?
- Were there any predictions made?
- Were there any interesting facts shared?
- Was there a Toxic Tuesday segment? If so, what was the topic and hosts' take?
- Were there any phone callers?
- Did they eat any hot dogs in the studio? If so, who made them and what was the recipe?
- Were there any funny or memorable quotes?
- Were there any guests in the studio or special visitors?
- Were there any recurring jokes or gags?
- Was there an "ABC's of Me" segment? What questions and answers?
- Was there a "This or That" segment? Who was asked, what questions, what answers?
- Provide a 5 paragraph summary of this portion.

Include timestamps in your answers where available.

TRANSCRIPT:
{transcript}"""

PROMPT_SECTION_3 = """I'm providing the final third of today's radio show transcript.

Please analyze and provide:
- Did they eat any hot dogs in the studio? If so, who made them and what was the recipe?
- What food items/restaurants were talked about?
- Were there any news stories discussed?
- Were there any interesting facts shared?
- Were there any memorable moments?
- Were there any guests on the show?
- Were there any phone callers?
- Was there an "ABC's of Me" segment? What questions and answers?
- Was there a "This or That" segment? Who was asked, what questions, what answers?
- Were there any predictions made?
- What were the "Facts of the Day" from that segment?
- What was the "Kick Out the Jams" segment about?
- Provide a 5 paragraph summary of this portion.

Include timestamps in your answers where available.

TRANSCRIPT:
{transcript}"""

# ============================================================================
# UTILITY FUNCTIONS
# ============================================================================

def log(message: str):
    """Print timestamped log message."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] {message}")


def ensure_dirs():
    """Create necessary directories if they don't exist."""
    for dir_key in ["base_dir", "downloads_dir", "transcripts_dir", "outputs_dir"]:
        Path(CONFIG[dir_key]).mkdir(parents=True, exist_ok=True)


def load_state() -> dict:
    """Load processing state from file."""
    state_file = Path(CONFIG["state_file"])
    if state_file.exists():
        with open(state_file) as f:
            return json.load(f)
    return {"processed_episodes": [], "pending_approval": None}


def save_state(state: dict):
    """Save processing state to file."""
    with open(CONFIG["state_file"], "w") as f:
        json.dump(state, f, indent=2, default=str)


# ============================================================================
# RSS FEED FUNCTIONS
# ============================================================================

def fetch_rss_feed() -> str:
    """Fetch RSS feed content."""
    log("Fetching RSS feed...")
    req = urllib.request.Request(
        CONFIG["rss_url"],
        headers={"User-Agent": "PodcastAutomation/1.0"}
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        return response.read().decode("utf-8")


def parse_latest_episode(rss_content: str) -> Optional[dict]:
    """Parse RSS and return latest episode info."""
    # Handle namespaces
    namespaces = {
        "itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd",
        "media": "http://search.yahoo.com/mrss/",
        "omny": "https://omny.fm/rss-extensions",
    }
    
    # Remove namespace prefixes for easier parsing
    rss_clean = re.sub(r'<(/?)(\w+):', r'<\1\2_', rss_content)
    
    root = ET.fromstring(rss_clean)
    channel = root.find("channel")
    
    if channel is None:
        return None
    
    # Get first item (latest episode)
    item = channel.find("item")
    if item is None:
        return None
    
    # Extract episode info
    title = item.find("title")
    pub_date = item.find("pubDate")
    enclosure = item.find("enclosure")
    link = item.find("link")
    guid = item.find("guid")
    
    if enclosure is None:
        return None
    
    return {
        "title": title.text if title is not None else "Unknown",
        "pub_date": pub_date.text if pub_date is not None else "",
        "audio_url": enclosure.get("url", ""),
        "link": link.text if link is not None else "",
        "guid": guid.text if guid is not None else "",
    }


def is_todays_episode(episode: dict) -> bool:
    """Check if episode was published today."""
    if not episode.get("pub_date"):
        return False
    
    try:
        # Parse RSS date format: "Wed, 17 Dec 2025 17:40:27 +0000"
        from email.utils import parsedate_to_datetime
        pub_datetime = parsedate_to_datetime(episode["pub_date"])
        today = datetime.now().date()
        return pub_datetime.date() == today
    except Exception as e:
        log(f"Error parsing date: {e}")
        return False


# ============================================================================
# DOWNLOAD FUNCTIONS
# ============================================================================

def download_episode(episode: dict) -> str:
    """Download episode MP3 and return file path."""
    # Create filename from title
    safe_title = re.sub(r'[^\w\s-]', '', episode["title"])
    safe_title = re.sub(r'\s+', '_', safe_title)
    filename = f"{safe_title}.mp3"
    filepath = os.path.join(CONFIG["downloads_dir"], filename)
    
    if os.path.exists(filepath):
        log(f"Episode already downloaded: {filename}")
        return filepath
    
    log(f"Downloading: {episode['title']}")
    log(f"URL: {episode['audio_url']}")
    
    req = urllib.request.Request(
        episode["audio_url"],
        headers={"User-Agent": "PodcastAutomation/1.0"}
    )
    
    with urllib.request.urlopen(req, timeout=300) as response:
        with open(filepath, "wb") as f:
            while True:
                chunk = response.read(8192)
                if not chunk:
                    break
                f.write(chunk)
    
    log(f"Downloaded: {filepath}")
    return filepath


# ============================================================================
# TRANSCRIPTION FUNCTIONS
# ============================================================================

def transcribe_audio(audio_path: str) -> str:
    """Transcribe audio using WhisperX and return transcript path."""
    audio_filename = Path(audio_path).stem
    output_dir = CONFIG["transcripts_dir"]
    vtt_path = os.path.join(output_dir, f"{audio_filename}.vtt")
    
    if os.path.exists(vtt_path):
        log(f"Transcript already exists: {vtt_path}")
        return vtt_path
    
    log("Starting transcription with WhisperX (this will take ~1 hour)...")
    log("Using GPU acceleration with diarization...")
    
    # Build WhisperX command
    cmd = [
        "whisperx",
        audio_path,
        "--model", CONFIG["whisperx_model"],
        "--language", CONFIG["whisperx_language"],
        "--output_dir", output_dir,
        "--output_format", "all",
        "--diarize",
    ]
    
    # Add HuggingFace token if available
    hf_token = os.environ.get("HF_TOKEN")
    if hf_token:
        cmd.extend(["--hf_token", hf_token])
    
    start_time = time.time()
    
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True
        )
        elapsed = (time.time() - start_time) / 60
        log(f"Transcription completed in {elapsed:.1f} minutes")
    except subprocess.CalledProcessError as e:
        log(f"Transcription failed: {e.stderr}")
        raise
    
    return vtt_path


def read_transcript(vtt_path: str) -> str:
    """Read VTT file and return text content."""
    with open(vtt_path, "r") as f:
        content = f.read()
    return content


def split_transcript(transcript: str, num_sections: int = 3) -> list:
    """Split transcript into roughly equal sections."""
    lines = transcript.split("\n")
    
    # Filter out VTT metadata, keep content lines
    content_lines = []
    for line in lines:
        # Skip WEBVTT header, timestamps, and empty lines for splitting purposes
        # but we'll include timestamps in the actual content
        if line.strip() and not line.startswith("WEBVTT"):
            content_lines.append(line)
    
    # Rejoin and split by character count for roughly equal sections
    full_text = "\n".join(content_lines)
    section_length = len(full_text) // num_sections
    
    sections = []
    start = 0
    
    for i in range(num_sections):
        if i == num_sections - 1:
            # Last section gets the remainder
            sections.append(full_text[start:])
        else:
            # Find a good break point (end of line) near the target length
            end = start + section_length
            # Look for newline within 500 chars of target
            newline_pos = full_text.find("\n", end - 250, end + 250)
            if newline_pos != -1:
                end = newline_pos
            sections.append(full_text[start:end])
            start = end
    
    return sections


# ============================================================================
# CLAUDE API FUNCTIONS
# ============================================================================

def query_claude(prompt: str, transcript_section: str) -> str:
    """Send query to Claude API and return response."""
    import json
    
    api_key = CONFIG["anthropic_api_key"]
    if not api_key:
        raise ValueError("ANTHROPIC_API_KEY not set")
    
    full_prompt = prompt.format(transcript=transcript_section)
    
    request_body = json.dumps({
        "model": CONFIG["claude_model"],
        "max_tokens": 4096,
        "system": SYSTEM_PROMPT,
        "messages": [
            {"role": "user", "content": full_prompt}
        ]
    }).encode("utf-8")
    
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=request_body,
        headers={
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
        method="POST"
    )
    
    log("Querying Claude API...")
    
    with urllib.request.urlopen(req, timeout=120) as response:
        result = json.loads(response.read().decode("utf-8"))
    
    # Extract text from response
    if "content" in result and len(result["content"]) > 0:
        return result["content"][0]["text"]
    
    return ""


def analyze_transcript(transcript: str, episode_title: str) -> dict:
    """Analyze full transcript with Claude, section by section."""
    log("Splitting transcript into sections...")
    sections = split_transcript(transcript, 3)
    
    prompts = [PROMPT_SECTION_1, PROMPT_SECTION_2, PROMPT_SECTION_3]
    results = {}
    
    for i, (section, prompt) in enumerate(zip(sections, prompts), 1):
        log(f"Analyzing section {i}/3...")
        try:
            response = query_claude(prompt, section)
            results[f"section_{i}"] = response
            log(f"Section {i} analysis complete")
            # Small delay between API calls
            time.sleep(2)
        except Exception as e:
            log(f"Error analyzing section {i}: {e}")
            results[f"section_{i}"] = f"Error: {e}"
    
    return {
        "title": episode_title,
        "date": datetime.now().strftime("%Y-%m-%d"),
        "analysis": results
    }


# ============================================================================
# NOTIFICATION FUNCTIONS
# ============================================================================

def send_email_notification(subject: str, body: str, html_body: str = None):
    """Send email notification."""
    if not all([CONFIG["email_sender"], CONFIG["email_password"], CONFIG["email_recipient"]]):
        log("Email not configured, skipping notification")
        return False
    
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = CONFIG["email_sender"]
    msg["To"] = CONFIG["email_recipient"]
    
    msg.attach(MIMEText(body, "plain"))
    if html_body:
        msg.attach(MIMEText(html_body, "html"))
    
    try:
        with smtplib.SMTP(CONFIG["smtp_server"], CONFIG["smtp_port"]) as server:
            server.starttls()
            server.login(CONFIG["email_sender"], CONFIG["email_password"])
            server.send_message(msg)
        log("Email notification sent")
        return True
    except Exception as e:
        log(f"Failed to send email: {e}")
        return False


def notify_for_approval(episode_title: str, analysis: dict, output_path: str):
    """Send notification with analysis for approval."""
    subject = f"🎙️ Podcast Ready for Review: {episode_title}"
    
    # Create preview of analysis
    preview_lines = []
    for section_name, content in analysis["analysis"].items():
        preview_lines.append(f"\n=== {section_name.upper()} ===\n")
        # First 500 chars of each section
        preview_lines.append(content[:500] + "..." if len(content) > 500 else content)
    
    body = f"""
Podcast Analysis Complete!

Episode: {episode_title}
Date: {analysis['date']}

The full analysis has been saved to:
{output_path}

--- PREVIEW ---
{''.join(preview_lines)}

--- ACTIONS ---
To approve and post to WordPress, run:
    python3 podcast_pipeline.py --approve

To reject and skip this episode:
    python3 podcast_pipeline.py --reject

To view the full analysis:
    cat "{output_path}"
"""
    
    send_email_notification(subject, body)


def notify_posted(episode_title: str, post_url: str):
    """Send notification that post was published."""
    subject = f"✅ Posted: {episode_title}"
    body = f"""
Episode successfully posted to WordPress!

Title: {episode_title}
URL: {post_url}
"""
    send_email_notification(subject, body)


# ============================================================================
# WORDPRESS FUNCTIONS
# ============================================================================

def format_post_content(analysis: dict, episode: dict) -> str:
    """Format analysis into WordPress post HTML."""
    html_parts = []
    
    # Add audio embed if we have the episode link
    if episode.get("link"):
        # Omny.fm embed format
        embed_url = episode["link"] + "/embed"
        html_parts.append(f'''
<div class="podcast-player">
<iframe src="{embed_url}" width="100%" height="180" frameborder="0" 
        allow="autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture" 
        loading="lazy"></iframe>
</div>
<hr>
''')
    
    # Add each section's analysis
    section_titles = [
        "First Hour Analysis",
        "Second Hour Analysis", 
        "Third Hour Analysis"
    ]
    
    for i, (section_key, content) in enumerate(analysis["analysis"].items()):
        title = section_titles[i] if i < len(section_titles) else section_key
        # Convert plain text to HTML paragraphs
        paragraphs = content.split("\n\n")
        formatted_content = "".join(f"<p>{p.strip()}</p>" for p in paragraphs if p.strip())
        
        html_parts.append(f'''
<h2>{title}</h2>
{formatted_content}
<hr>
''')
    
    return "\n".join(html_parts)


def post_to_wordpress(title: str, content: str, status: str = "draft") -> dict:
    """Create WordPress post via REST API."""
    if not all([CONFIG["wordpress_url"], CONFIG["wordpress_user"], CONFIG["wordpress_app_password"]]):
        raise ValueError("WordPress credentials not configured")
    
    # Prepare auth
    import base64
    credentials = f"{CONFIG['wordpress_user']}:{CONFIG['wordpress_app_password']}"
    encoded_credentials = base64.b64encode(credentials.encode()).decode()
    
    # Create post
    api_url = f"{CONFIG['wordpress_url'].rstrip('/')}/wp-json/wp/v2/posts"
    
    post_data = json.dumps({
        "title": title,
        "content": content,
        "status": status,  # "draft" or "publish"
    }).encode("utf-8")
    
    req = urllib.request.Request(
        api_url,
        data=post_data,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Basic {encoded_credentials}",
        },
        method="POST"
    )
    
    log(f"Posting to WordPress ({status})...")
    
    with urllib.request.urlopen(req, timeout=60) as response:
        result = json.loads(response.read().decode("utf-8"))
    
    log(f"Post created: {result.get('link', 'No link')}")
    return result


# ============================================================================
# MAIN PIPELINE FUNCTIONS
# ============================================================================

def run_pipeline():
    """Run the full automation pipeline."""
    ensure_dirs()
    state = load_state()
    
    # Step 1: Check RSS feed
    log("=" * 60)
    log("PODCAST AUTOMATION PIPELINE")
    log("=" * 60)
    
    try:
        rss_content = fetch_rss_feed()
        episode = parse_latest_episode(rss_content)
    except Exception as e:
        log(f"Failed to fetch RSS: {e}")
        return
    
    if not episode:
        log("No episode found in RSS feed")
        return
    
    log(f"Latest episode: {episode['title']}")
    log(f"Published: {episode['pub_date']}")
    
    # Check if already processed
    if episode["guid"] in state["processed_episodes"]:
        log("Episode already processed, skipping")
        return
    
    # Check if it's today's episode
    if not is_todays_episode(episode):
        log("Latest episode is not from today, skipping")
        return
    
    # Step 2: Download
    try:
        audio_path = download_episode(episode)
    except Exception as e:
        log(f"Download failed: {e}")
        return
    
    # Step 3: Transcribe
    try:
        transcript_path = transcribe_audio(audio_path)
    except Exception as e:
        log(f"Transcription failed: {e}")
        return
    
    # Step 4: Read and analyze transcript
    try:
        transcript = read_transcript(transcript_path)
        analysis = analyze_transcript(transcript, episode["title"])
    except Exception as e:
        log(f"Analysis failed: {e}")
        return
    
    # Step 5: Save analysis and notify for approval
    output_filename = f"{datetime.now().strftime('%Y-%m-%d')}_{Path(audio_path).stem}_analysis.json"
    output_path = os.path.join(CONFIG["outputs_dir"], output_filename)
    
    # Save full analysis
    with open(output_path, "w") as f:
        json.dump({
            "episode": episode,
            "analysis": analysis,
            "audio_path": audio_path,
            "transcript_path": transcript_path,
        }, f, indent=2, default=str)
    
    log(f"Analysis saved: {output_path}")
    
    # Update state with pending approval
    state["pending_approval"] = {
        "output_path": output_path,
        "episode": episode,
        "timestamp": datetime.now().isoformat(),
    }
    save_state(state)
    
    # Send notification
    notify_for_approval(episode["title"], analysis, output_path)
    
    log("=" * 60)
    log("Pipeline complete! Check your email for approval.")
    log(f"Run 'python3 podcast_pipeline.py --approve' to post")
    log("=" * 60)


def approve_and_post():
    """Approve pending analysis and post to WordPress."""
    state = load_state()
    
    if not state.get("pending_approval"):
        log("No pending approval found")
        return
    
    pending = state["pending_approval"]
    output_path = pending["output_path"]
    
    if not os.path.exists(output_path):
        log(f"Analysis file not found: {output_path}")
        return
    
    # Load the analysis
    with open(output_path) as f:
        data = json.load(f)
    
    episode = data["episode"]
    analysis = data["analysis"]
    
    # Format and post
    post_title = f"Matt & Bob {datetime.now().strftime('%m-%d-%Y')} - {episode['title']}"
    post_content = format_post_content(analysis, episode)
    
    try:
        result = post_to_wordpress(post_title, post_content, status="publish")
        post_url = result.get("link", "")
        
        # Update state
        state["processed_episodes"].append(episode["guid"])
        state["pending_approval"] = None
        save_state(state)
        
        # Notify success
        notify_posted(episode["title"], post_url)
        
        log(f"Successfully posted: {post_url}")
        
    except Exception as e:
        log(f"Failed to post to WordPress: {e}")


def reject_pending():
    """Reject pending approval without posting."""
    state = load_state()
    
    if not state.get("pending_approval"):
        log("No pending approval found")
        return
    
    pending = state["pending_approval"]
    episode = pending.get("episode", {})
    
    # Mark as processed but don't post
    if episode.get("guid"):
        state["processed_episodes"].append(episode["guid"])
    state["pending_approval"] = None
    save_state(state)
    
    log("Pending approval rejected. Episode marked as processed.")


def check_config():
    """Verify configuration is complete."""
    log("Checking configuration...")
    
    issues = []
    
    if not CONFIG["anthropic_api_key"]:
        issues.append("ANTHROPIC_API_KEY not set")
    
    if not CONFIG["wordpress_url"]:
        issues.append("WORDPRESS_URL not set")
    
    if not CONFIG["wordpress_user"]:
        issues.append("WORDPRESS_USER not set")
        
    if not CONFIG["wordpress_app_password"]:
        issues.append("WORDPRESS_APP_PASSWORD not set")
    
    if not CONFIG["email_sender"]:
        issues.append("EMAIL_SENDER not set (notifications won't work)")
    
    if issues:
        log("Configuration issues found:")
        for issue in issues:
            log(f"  ❌ {issue}")
        log("\nSet these in your environment or .env file")
        return False
    
    log("✅ Configuration looks good!")
    return True


# ============================================================================
# COMMAND LINE INTERFACE
# ============================================================================

def print_usage():
    """Print usage information."""
    print("""
Matt & Bob Podcast Automation Pipeline

Usage:
    python3 podcast_pipeline.py              Run the full pipeline
    python3 podcast_pipeline.py --approve    Approve pending and post to WordPress
    python3 podcast_pipeline.py --reject     Reject pending without posting
    python3 podcast_pipeline.py --check      Check configuration
    python3 podcast_pipeline.py --help       Show this help

Environment Variables (set in .env or export):
    ANTHROPIC_API_KEY       Your Claude API key
    WORDPRESS_URL           Your WordPress site URL (https://...)
    WORDPRESS_USER          WordPress username
    WORDPRESS_APP_PASSWORD  WordPress application password
    EMAIL_SENDER            Gmail address for notifications
    EMAIL_PASSWORD          Gmail app password
    EMAIL_RECIPIENT         Where to send notifications
    HF_TOKEN                HuggingFace token (for diarization)
""")


if __name__ == "__main__":
    # Load .env file if it exists
    env_file = os.path.join(CONFIG["base_dir"], ".env")
    if os.path.exists(env_file):
        with open(env_file) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    os.environ[key.strip()] = value.strip().strip('"\'')
        # Reload config from environment
        CONFIG["anthropic_api_key"] = os.environ.get("ANTHROPIC_API_KEY", "")
        CONFIG["wordpress_url"] = os.environ.get("WORDPRESS_URL", "")
        CONFIG["wordpress_user"] = os.environ.get("WORDPRESS_USER", "")
        CONFIG["wordpress_app_password"] = os.environ.get("WORDPRESS_APP_PASSWORD", "")
        CONFIG["email_sender"] = os.environ.get("EMAIL_SENDER", "")
        CONFIG["email_password"] = os.environ.get("EMAIL_PASSWORD", "")
        CONFIG["email_recipient"] = os.environ.get("EMAIL_RECIPIENT", "")
    
    # Parse command line
    if len(sys.argv) > 1:
        arg = sys.argv[1]
        if arg == "--approve":
            approve_and_post()
        elif arg == "--reject":
            reject_pending()
        elif arg == "--check":
            check_config()
        elif arg in ["--help", "-h"]:
            print_usage()
        else:
            print(f"Unknown argument: {arg}")
            print_usage()
    else:
        run_pipeline()
