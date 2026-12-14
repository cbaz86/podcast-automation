#!/usr/bin/env python3
"""
Matt & Bob Podcast Automation Pipeline

This script automates:
1. Checking RSS feed for new episodes
2. Downloading the podcast MP3
3. Transcribing with MLX Whisper (via existing transcriber)
4. Analyzing with Claude API
5. Sending notification for approval
6. Posting to WordPress upon approval
"""

import os
import sys
import json
import re
import subprocess
import smtplib
import time
import shutil
from pathlib import Path
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional
import xml.etree.ElementTree as ET
import urllib.request

# ============================================================================
# CONFIGURATION
# ============================================================================

CONFIG = {
    # Paths
    "base_dir": os.path.expanduser("~/podcast-automation"),
    "downloads_dir": os.path.expanduser("~/podcast-automation/downloads"),
    "transcripts_dir": os.path.expanduser("~/podcast-automation/transcripts"),
    "outputs_dir": os.path.expanduser("~/podcast-automation/outputs"),
    
    # TrueNAS backup paths (SMB mounted)
    "truenas_audio_dir": "/Volumes/Myfiles/raw_audio",
    "truenas_transcripts_dir": "/Volumes/Myfiles/transcripts",
    
    # Chappie (WordPress server) for self-hosted audio
    "chappie_host": "chris@192.168.1.128",
    "chappie_podcast_dir": "/mnt/podcasts",
    "podcast_base_url": "https://bazancast.com/podcasts",
    
    # MLX Transcription - use existing transcriber setup
    "mlx_transcriber_dir": "/Users/chrisbazan/Documents/podcast-transcriber",
    "mlx_to_transcribe_dir": "/Users/chrisbazan/Documents/podcast-transcriber/to_transcribe",
    "mlx_transcripts_dir": "/Users/chrisbazan/Documents/podcast-transcriber/transcripts",
    
    # RSS Feed
    "rss_url": "https://waterloo-rss.streamguys1.com/matt-and-bob/mornings-with-matt-and-bob-itunes.xml",
    
    # Claude API
    "anthropic_api_key": os.environ.get("ANTHROPIC_API_KEY", ""),
    "claude_model": "claude-sonnet-4-6",
    "api_delay_seconds": 60,
    
    # WordPress
    "wordpress_url": os.environ.get("WORDPRESS_URL", ""),
    "wordpress_user": os.environ.get("WORDPRESS_USER", ""),
    "wordpress_app_password": os.environ.get("WORDPRESS_APP_PASSWORD", ""),
    
    # Email notifications
    "smtp_server": "smtp.gmail.com",
    "smtp_port": 587,
    "email_sender": os.environ.get("EMAIL_SENDER", ""),
    "email_password": os.environ.get("EMAIL_PASSWORD", ""),
    "email_recipient": os.environ.get("EMAIL_RECIPIENT", ""),
    
    # Processing
    "state_file": os.path.expanduser("~/podcast-automation/state.json"),
}

# ============================================================================
# PROMPTS FOR CLAUDE
# ============================================================================

SYSTEM_PROMPT = """You are analyzing transcripts from "Mornings with Matt and Bob", 
a radio show on 93.7 KLBJ FM in Austin, Texas. The three main hosts are Matt Bearden, 
Bob Fonseca, and Chuy. Provide detailed, well-organized, SEO-friendly responses.

SEO GUIDELINES:
- Use specific names, places, and topics (not vague references)
- Include full names of celebrities, bands, restaurants, and locations
- Write descriptive headers that include searchable keywords
- Mention Austin, Texas references when relevant for local SEO

If timestamps are present in the transcript, include them in your answers."""

PROMPT_SECTION_1 = """I'm providing the first third of today's radio show transcript.

Analyze and provide these sections (put emoji at END of each header, use standard - bullets, NO tables, NO standalone --- lines):

Is it a Hot Dog Friday Show? 🌭
Food Items/Restaurants Discussed 🍔
News Stories Discussed 📰
Click Click Boom Segment 💥
Funny Moments & Memorable Quotes 😂
Phone Callers ☎️
Bob's Rock and Roll News – 5 Paragraph Summary 🎸
Rock and Roll Shoutout/Salute 🤘
Bands Mentioned During Rock and Roll News 🎵 (list as comma-separated, not one per line)

End with:
3 Paragraph Summary of This Portion (Excluding Rock and Roll News) 📝
Write 3 flowing paragraphs with creative subheadings (emoji at END like "The Morning Chaos 🌅"). Each paragraph 4-6 sentences covering main topics, funny moments, and vibe.

FORMATTING RULES (FOLLOW EXACTLY):
- BULLETS: Start each bullet with a hyphen-minus and space like this: "- Item here". NEVER start bullets with "– " (en-dash). Example of CORRECT format:
- First item
- Second item
- Third item
- Section headers: "Header Name 🎵" (emoji at END, never beginning)
- NO tables with | pipes
- NO standalone --- or — horizontal lines between sections (never output --- on its own line) between sections (never output --- on its own line)
- Bold names/places with **text**
- Include timestamps like (00:15:30)
- Skip sections with no content

Start with: First Hour Analysis 📻

TRANSCRIPT:
{transcript}"""

PROMPT_SECTION_2 = """I'm providing the second third of today's radio show transcript.

Analyze and provide these sections (put emoji at END of each header, use standard - bullets, NO tables, NO standalone --- lines):

Food Items/Restaurants Discussed 🍕
News Stories Discussed 📰
Predictions Made 🎯
Interesting Facts Shared 🤓
Toxic Tuesday Segment (if applicable) ☢️
Events and Things to Do 🎟️
Phone Callers ☎️
Hot Dogs in Studio 🌭
Funny or Memorable Quotes 💬
Guests or Special Visitors 👥
Recurring Jokes or Gags 🔁

End with:
Summary 📝
Write 5 flowing paragraphs with creative subheadings (emoji at END like "The Steak Dinner Saga 🥩"). Each paragraph 4-6 sentences with a fun, descriptive title.

FORMATTING RULES (FOLLOW EXACTLY):
- BULLETS: Start each bullet with a hyphen-minus and space like this: "- Item here". NEVER start bullets with "– " (en-dash). Example of CORRECT format:
- First item
- Second item
- Third item
- Section headers: "Header Name 🎵" (emoji at END, never beginning)
- NO tables with | pipes
- NO standalone --- or — horizontal lines between sections (never output --- on its own line) between sections (never output --- on its own line)
- Bold names/places with **text**
- Include timestamps like (00:15:30)
- Skip sections with no content

Start with: Second Hour Analysis 🕙

TRANSCRIPT:
{transcript}"""

PROMPT_SECTION_3 = """I'm providing the final third of today's radio show transcript.

Analyze and provide these sections (put emoji at END of each header, use standard - bullets, NO tables, NO standalone --- lines):

Hot Dogs in Studio 🌭
Food Items/Restaurants Discussed 🍔
News Stories Discussed 📰
Interesting Facts Shared 🧠
Memorable Moments 🎤
Guests 👥
Phone Callers ☎️
"This or That" / Trivia Segment (if applicable) 🎮
Predictions Made 🔮
Facts of the Day 📋
Kick Out the Jams Segment 🎸

End with:
Five Paragraph Summary 📝
Write 5 flowing paragraphs with creative subheadings (emoji at END like "The Big Reveal 🎭"). Each paragraph 4-6 sentences with a fun, descriptive title.

FORMATTING RULES (FOLLOW EXACTLY):
- BULLETS: Start each bullet with a hyphen-minus and space like this: "- Item here". NEVER start bullets with "– " (en-dash). Example of CORRECT format:
- First item
- Second item
- Third item
- Section headers: "Header Name 🎵" (emoji at END, never beginning)
- NO tables with | pipes
- NO standalone --- or — horizontal lines between sections (never output --- on its own line) between sections (never output --- on its own line)
- Bold names/places with **text**
- Include timestamps like (00:15:30)
- Skip sections with no content

Start with: Third Hour Analysis 🕛

TRANSCRIPT:
{transcript}"""

PROMPT_TLDR = """Based on these three analysis sections from today's radio show, generate a compelling TL;DR summary.

Create a 2-3 sentence summary that:
- Highlights the most interesting/entertaining/searchable topics from the ENTIRE episode
- Is punchy and makes someone want to listen to the full show
- Mentions specific topics, guests, or memorable moments by name

FORMAT: Start with ## 🎯 **TL;DR - Today's Highlights** and then the 2-3 sentences.

SECTION 1 ANALYSIS:
{section_1}

SECTION 2 ANALYSIS:
{section_2}

SECTION 3 ANALYSIS:
{section_3}"""

PROMPT_SEO_TITLE = """Based on this TL;DR summary, generate an SEO-optimized title.

TL;DR:
{tldr}

RULES:
1. Extract the 2-3 most searchable/interesting topics mentioned
2. Put the TOPICS FIRST, date LAST
3. Use pipes (|) to separate topics from the show name
4. Keep under 60 characters if possible (Google truncates longer titles)
5. NO emojis in the title
6. Include "Matt and Bob" at the end with the date

EXAMPLES:
- "Carlos Mencia Tax Arrest, TSA Ranch Ban | Matt and Bob June 19, 2026"
- "Tom Petty 50th Anniversary, Rolling Stones Album | Matt and Bob June 18, 2026"
- "Bobs Late, Sunscreen Conspiracies | Matt and Bob June 17, 2026"

OUTPUT: Just the title, nothing else."""


# ============================================================================
# UTILITY FUNCTIONS
# ============================================================================

def fix_bullet_formatting(text):
    """Replace en-dash bullets with standard hyphen bullets."""
    # Replace en-dash at start of lines with hyphen
    text = re.sub(r'^– ', '- ', text, flags=re.MULTILINE)
    text = re.sub(r'^	– ', '	- ', text, flags=re.MULTILINE)
    return text


def log(message: str):
    """Print timestamped log message."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] {message}")


def ensure_dirs():
    """Create necessary directories if they don't exist."""
    for dir_key in ["base_dir", "downloads_dir", "transcripts_dir", "outputs_dir"]:
        Path(CONFIG[dir_key]).mkdir(parents=True, exist_ok=True)
    for subdir in ['txt', 'json', 'srt', 'vtt']:
        Path(os.path.join(CONFIG["transcripts_dir"], subdir)).mkdir(parents=True, exist_ok=True)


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
        headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        return response.read().decode("utf-8")


def parse_latest_episode(rss_content: str) -> Optional[dict]:
    """Parse RSS and return latest episode info."""
    rss_clean = re.sub(r'<(/?)(\w+):', r'<\1\2_', rss_content)
    root = ET.fromstring(rss_clean)
    channel = root.find("channel")
    
    if channel is None:
        return None
    
    item = channel.find("item")
    if item is None:
        return None
    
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
    safe_title = re.sub(r'[^\w\s-]', '', episode["title"])
    safe_title = re.sub(r'\s+', '_', safe_title)
    filename = f"{safe_title}.mp3"
    filepath = os.path.join(CONFIG["downloads_dir"], filename)
    
    if os.path.exists(filepath):
        log(f"Episode already downloaded: {filename}")
        return filepath
    
    log(f"Downloading: {episode['title']}")
    
    req = urllib.request.Request(
        episode["audio_url"],
        headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}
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


def try_apple_podcasts_fallback():
    """Try to download today's episode from KLBJ/streamguys, then Apple Podcasts."""
    import subprocess
    from datetime import datetime
    import re
    
    today = datetime.now()
    date_pattern = today.strftime("%m-%d-%y")
    safe_date = today.strftime("%m-%d-%y")
    filename = f"Matt_and_Bob_{safe_date}.mp3"
    download_filepath = os.path.join(CONFIG["downloads_dir"], filename)
    
    if os.path.exists(download_filepath):
        log(f"Episode already downloaded: {filename}")
        episode = {
            "title": f"Matt and Bob {safe_date}",
            "guid": f"fallback-{today.strftime('%Y%m%d')}",
            "pub_date": today.strftime("%a, %d %b %Y"),
            "link": "",
            "audio_url": ""
        }
        return (download_filepath, episode)
    
    # Try KLBJ/streamguys first
    log("Checking KLBJ website for today's episode...")
    try:
        result = subprocess.run(
            ["curl", "-s", "-A", "Mozilla/5.0", "https://www.klbjfm.com/podcasts/"],
            capture_output=True, text=True, timeout=30
        )
        
        if result.returncode == 0:
            # Look for streamguys URLs with today's date (format: 08-10-26 or 8-10-26)
            date_nodash = today.strftime("%m-%d-%y")
            date_alt = today.strftime("%-m-%-d-%y")
            
            # Find streamguys MP3 URLs
            urls = re.findall(r'(https://waterloo-od\.streamguys1\.com/matt-and-bob/[^"\s]+\.mp3)', result.stdout)
            
            episode_url = None
            for url in urls:
                if date_nodash.replace("-", "") in url or date_nodash in url or date_alt in url:
                    episode_url = url
                    break
                # Also check format like "MattandBob08-10-26" 
                date_compact = today.strftime("%m-%d-%y")
                if date_compact in url:
                    episode_url = url
                    break
            
            if episode_url:
                log(f"Found today's episode on KLBJ: {episode_url}")
                log("Downloading from KLBJ/streamguys...")
                
                dl_result = subprocess.run(
                    ["curl", "-A", "Mozilla/5.0", "-L", "-o", download_filepath, episode_url],
                    capture_output=True, text=True, timeout=900
                )
                
                if dl_result.returncode == 0 and os.path.exists(download_filepath):
                    file_size = os.path.getsize(download_filepath)
                    if file_size > 1000000:  # At least 1MB
                        log(f"Downloaded from KLBJ: {download_filepath} ({file_size // 1024 // 1024}MB)")
                        episode = {
                            "title": f"Matt and Bob {safe_date}",
                            "guid": f"fallback-{today.strftime('%Y%m%d')}",
                            "pub_date": today.strftime("%a, %d %b %Y"),
                            "link": episode_url,
                            "audio_url": episode_url
                        }
                        return (download_filepath, episode)
                    else:
                        log(f"Downloaded file too small ({file_size} bytes), trying Apple...")
                        os.remove(download_filepath)
    except Exception as e:
        log(f"KLBJ check failed: {e}")
    
    # Fall back to Apple Podcasts
    log("Checking Apple Podcasts for today's episode...")
    try:
        podcast_url = "https://podcasts.apple.com/us/podcast/mornings-with-matt-and-bob/id1606920968"
        result = subprocess.run(
            ["curl", "-s", podcast_url],
            capture_output=True, text=True, timeout=30
        )
        
        if result.returncode != 0:
            log("Failed to fetch Apple Podcasts page")
            return None
        
        date_pattern_alt = today.strftime("%-m-%-d-%y")
        urls = re.findall(r'href="(https://podcasts\.apple\.com/us/podcast/[^"]*)"', result.stdout)
        
        episode_url = None
        for url in urls:
            if date_pattern in url or date_pattern_alt in url:
                episode_url = url
                break
        
        if not episode_url:
            log(f"No episode found for today ({date_pattern}) on Apple Podcasts")
            return None
        
        log(f"Found today's episode on Apple: {episode_url}")
        log("Downloading from Apple Podcasts...")
        
        result = subprocess.run(
            ["yt-dlp", "-o", download_filepath, episode_url],
            capture_output=True, text=True, timeout=600
        )
        
        if result.returncode != 0 or not os.path.exists(download_filepath):
            log(f"Apple download failed: {result.stderr}")
            return None
        
        log(f"Downloaded: {download_filepath}")
        
        episode = {
            "title": f"Matt and Bob {safe_date}",
            "guid": f"fallback-{today.strftime('%Y%m%d')}",
            "pub_date": today.strftime("%a, %d %b %Y"),
            "link": episode_url,
            "audio_url": episode_url
        }
        return (download_filepath, episode)
        
    except Exception as e:
        log(f"Apple Podcasts fallback error: {e}")
        return None


# ============================================================================
# TRANSCRIPTION FUNCTIONS
# ============================================================================

def transcribe_audio(audio_path: str) -> str:
    """Transcribe audio using MLX Whisper and return VTT path."""
    audio_filename = Path(audio_path).stem
    
    # Check if already transcribed in our folder
    vtt_path = os.path.join(CONFIG["transcripts_dir"], "vtt", f"{audio_filename}.vtt")
    if os.path.exists(vtt_path):
        log(f"Transcript already exists: {vtt_path}")
        return vtt_path
    
    # Check if already transcribed in MLX folder
    mlx_vtt = os.path.join(CONFIG["mlx_transcripts_dir"], "vtt", f"{audio_filename}.vtt")
    if os.path.exists(mlx_vtt):
        log(f"Found existing transcript in MLX folder, copying...")
        copy_transcripts(audio_filename)
        return vtt_path
    
    log("Starting transcription with MLX Whisper...")
    log("Copying audio to transcriber folder...")
    
    # Copy audio to MLX to_transcribe folder
    dest_audio = os.path.join(CONFIG["mlx_to_transcribe_dir"], Path(audio_path).name)
    shutil.copy2(audio_path, dest_audio)
    
    # Run the MLX transcriber
    log("Running MLX transcriber (this will take ~1 hour)...")
    
    cmd = f'''
    cd "{CONFIG["mlx_transcriber_dir"]}"
    python transcribe_mlx.py
    '''
    
    start_time = time.time()
    
    try:
        result = subprocess.run(
            ["bash", "-c", cmd],
            capture_output=True,
            text=True,
            check=True
        )
        elapsed = (time.time() - start_time) / 60
        log(f"Transcription completed in {elapsed:.1f} minutes")
        
        # Print output for debugging
        if result.stdout:
            for line in result.stdout.split('\n')[-10:]:
                if line.strip():
                    log(f"  {line}")
                    
    except subprocess.CalledProcessError as e:
        log(f"Transcription failed: {e.stderr}")
        raise
    
    # Copy transcripts to our folder
    copy_transcripts(audio_filename)
    
    # Clean up the audio from to_transcribe folder
    if os.path.exists(dest_audio):
        os.remove(dest_audio)
    
    return vtt_path


def copy_transcripts(audio_filename: str):
    """Copy all transcript formats from MLX folder to automation folder."""
    for fmt in ['txt', 'json', 'srt', 'vtt']:
        src = os.path.join(CONFIG["mlx_transcripts_dir"], fmt, f"{audio_filename}.{fmt}")
        dst = os.path.join(CONFIG["transcripts_dir"], fmt, f"{audio_filename}.{fmt}")
        if os.path.exists(src):
            shutil.copy2(src, dst)
            log(f"Copied {fmt}: {dst}")


def upload_to_chappie(audio_path: str) -> bool:
    """Upload audio file to chappie WordPress server via SCP."""
    try:
        filename = Path(audio_path).name
        dest = f"{CONFIG['chappie_host']}:{CONFIG['chappie_podcast_dir']}/{filename}"
        
        log(f"📤 Uploading to chappie: {filename}")
        
        result = subprocess.run(
            ["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=30", audio_path, dest],
            capture_output=True,
            text=True,
            timeout=300
        )
        
        if result.returncode == 0:
            log(f"✅ Uploaded to chappie: {filename}")
            return True
        else:
            log(f"⚠️ Upload to chappie failed: {result.stderr}")
            return False
    except Exception as e:
        log(f"⚠️ Upload to chappie failed: {e}")
        return False


def backup_to_truenas(audio_path: str, audio_filename: str):
    """Backup audio and transcripts to TrueNAS with timeout."""
    import signal
    
    def timeout_handler(signum, frame):
        raise TimeoutError("Backup operation timed out")
    
    # Check if TrueNAS is mounted
    if not os.path.exists("/Volumes/Myfiles"):
        log("⚠️ TrueNAS not mounted, skipping backup")
        return False
    
    try:
        # Set 60 second timeout for entire backup operation
        signal.signal(signal.SIGALRM, timeout_handler)
        signal.alarm(60)
        
        # Backup audio file
        audio_dest = os.path.join(CONFIG["truenas_audio_dir"], Path(audio_path).name)
        if not os.path.exists(audio_dest):
            shutil.copy2(audio_path, audio_dest)
            log(f"📦 Backed up audio to TrueNAS: {audio_dest}")
        else:
            log(f"Audio already exists on TrueNAS: {audio_dest}")
        
        # Backup all transcript formats
        for fmt in ['txt', 'json', 'srt', 'vtt']:
            src = os.path.join(CONFIG["transcripts_dir"], fmt, f"{audio_filename}.{fmt}")
            dst = os.path.join(CONFIG["truenas_transcripts_dir"], f"{audio_filename}.{fmt}")
            if os.path.exists(src) and not os.path.exists(dst):
                shutil.copy2(src, dst)
                log(f"📦 Backed up {fmt} to TrueNAS: {dst}")
        
        signal.alarm(0)  # Cancel alarm
        return True
    except TimeoutError:
        signal.alarm(0)
        log(f"⚠️ Backup to TrueNAS timed out after 60 seconds - continuing anyway")
        return False
    except Exception as e:
        signal.alarm(0)
        log(f"⚠️ Backup to TrueNAS failed: {e} - continuing anyway")
        return False


def read_transcript(vtt_path: str) -> str:
    """Read VTT file and return text content."""
    with open(vtt_path, "r") as f:
        content = f.read()
    return content


def split_transcript(transcript: str, num_sections: int = 3) -> list:
    """Split transcript into roughly equal sections."""
    lines = transcript.split("\n")
    content_lines = [line for line in lines if line.strip() and not line.startswith("WEBVTT")]
    
    full_text = "\n".join(content_lines)
    section_length = len(full_text) // num_sections
    
    sections = []
    start = 0
    
    for i in range(num_sections):
        if i == num_sections - 1:
            sections.append(full_text[start:])
        else:
            end = start + section_length
            newline_pos = full_text.find("\n", end - 250, end + 250)
            if newline_pos != -1:
                end = newline_pos
            sections.append(full_text[start:end])
            start = end
    
    return sections


# ============================================================================
# CLAUDE API FUNCTIONS
# ============================================================================

def query_claude(prompt: str, transcript_section: str = None) -> str:
    """Send query to Claude API and return response."""
    api_key = CONFIG["anthropic_api_key"]
    if not api_key:
        raise ValueError("ANTHROPIC_API_KEY not set")
    
    if transcript_section:
        full_prompt = prompt.format(transcript=transcript_section)
    else:
        full_prompt = prompt
    
    request_body = json.dumps({
        "model": CONFIG["claude_model"],
        "max_tokens": 8192,
        "system": SYSTEM_PROMPT,
        "messages": [{"role": "user", "content": full_prompt}]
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
    
    with urllib.request.urlopen(req, timeout=180) as response:
        result = json.loads(response.read().decode("utf-8"))
    
    if "content" in result and len(result["content"]) > 0:
        return next((c.get("text", "") for c in result["content"] if c.get("type") == "text"), "")
    
    return ""


def generate_tldr(section_results: dict) -> str:
    """Generate overall TL;DR from all three section analyses."""
    log("Generating overall TL;DR...")
    
    tldr_prompt = PROMPT_TLDR.format(
        section_1=section_results.get("section_1", ""),
        section_2=section_results.get("section_2", ""),
        section_3=section_results.get("section_3", "")
    )
    
    try:
        tldr = query_claude(tldr_prompt)
        log("TL;DR generated successfully")
        return tldr
    except Exception as e:
        log(f"Error generating TL;DR: {e}")
        return ""




def generate_seo_title(tldr_text, episode_title):
    """Generate SEO-optimized title from TL;DR."""
    log("Generating SEO title...")
    
    # Extract date from episode title (e.g., "Matt and Bob 06-19-26...")
    date_match = re.search(r'(\d{1,2}-\d{1,2}-\d{2})', episode_title)
    episode_date = date_match.group(1) if date_match else datetime.now().strftime("%m-%d-%y")
    
    # Format date nicely
    try:
        dt = datetime.strptime(episode_date, "%m-%d-%y")
        formatted_date = dt.strftime("%B %d, %Y")
    except:
        formatted_date = episode_date
    
    prompt = PROMPT_SEO_TITLE.format(tldr=tldr_text)
    
    try:
        title = query_claude(prompt)
        title = title.strip().strip('"').strip("'")
        
        # Ensure date is included at the end
        if formatted_date not in title and "202" not in title:
            # Remove trailing "Matt and Bob" if present, then add with date
            if title.endswith("Matt and Bob"):
                title = title[:-12].rstrip(" |")
            title = f"{title} | Matt and Bob {formatted_date}"
        
        log(f"SEO title generated: {title}")
        return title
    except Exception as e:
        log(f"Error generating SEO title: {e}")
        return f"Matt and Bob {formatted_date}"

def analyze_transcript(transcript: str, episode_title: str) -> dict:
    """Analyze full transcript with Claude, section by section."""
    log("Splitting transcript into sections...")
    sections = split_transcript(transcript, 3)
    
    prompts = [PROMPT_SECTION_1, PROMPT_SECTION_2, PROMPT_SECTION_3]
    results = {}
    
    for i, (section, prompt) in enumerate(zip(sections, prompts), 1):
        log(f"Analyzing section {i}/3...")
        
        if i > 1:
            delay = CONFIG["api_delay_seconds"]
            log(f"Waiting {delay} seconds before next API call...")
            time.sleep(delay)
        
        try:
            response = query_claude(prompt, section)
            results[f"section_{i}"] = fix_bullet_formatting(response)
            log(f"Section {i} analysis complete")
        except Exception as e:
            log(f"Error analyzing section {i}: {e}")
            results[f"section_{i}"] = f"Error: {e}"
    
    # Generate overall TL;DR from all sections
    delay = CONFIG["api_delay_seconds"]
    log(f"Waiting {delay} seconds before TL;DR API call...")
    time.sleep(delay)
    
    tldr = generate_tldr(results)
    if tldr:
        results["tldr"] = tldr
    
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
    
    preview_lines = []
    for section_name, content in analysis["analysis"].items():
        preview_lines.append(f"\n=== {section_name.upper()} ===\n")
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
    python3 ~/podcast-automation/podcast_pipeline.py --approve

To reject and skip this episode:
    python3 ~/podcast-automation/podcast_pipeline.py --reject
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

def format_post_content(analysis: dict, episode: dict, audio_filename: str = None) -> str:
    """Format analysis into WordPress post HTML."""
    html_parts = []
    
    if audio_filename:
        # Use self-hosted audio
        audio_url = f"{CONFIG['podcast_base_url']}/{audio_filename}"
        html_parts.append(f'''
<div class="podcast-player">
<audio controls style="width: 100%;">
    <source src="{audio_url}" type="audio/mpeg">
    Your browser does not support the audio element.
</audio>
</div>
<hr>
''')
    elif episode.get("link"):
        # Fallback to Omny.fm embed
        embed_url = episode["link"] + "/embed"
        html_parts.append(f'''
<div class="podcast-player">
<iframe src="{embed_url}" width="100%" height="180" frameborder="0" 
        allow="autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture" 
        loading="lazy"></iframe>
</div>
<hr>
''')
    
    # Add TL;DR first if it exists
    if "tldr" in analysis["analysis"]:
        tldr_content = analysis["analysis"]["tldr"]
        formatted_tldr = tldr_content
        formatted_tldr = re.sub(r'^## (.+)$', r'<h2>\1</h2>', formatted_tldr, flags=re.MULTILINE)
        formatted_tldr = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', formatted_tldr)
        
        lines = formatted_tldr.split('\n')
        final_lines = []
        for line in lines:
            line = line.strip()
            if line and not line.startswith('<'):
                final_lines.append(f'<p>{line}</p>')
            elif line:
                final_lines.append(line)
        
        html_parts.append('\n'.join(final_lines))
        html_parts.append('<hr>')
    
    # Add section analyses
    for section_key, content in analysis["analysis"].items():
        if section_key == "tldr":
            continue  # Already added above
            
        # Convert markdown-style formatting to HTML
        formatted = content


        # Remove any prompt leakage (Claude sometimes echoes instructions)
        formatted = re.sub(r"Human:.*?(?=\n\n|\n#|$)", "", formatted, flags=re.DOTALL)

        # Remove duplicate section headers (Claude sometimes repeats itself)
        if "# 🕛 Third Hour" in formatted:
            parts = formatted.split("# 🕛 Third Hour")
            if len(parts) > 2:
                formatted = "# 🕛 Third Hour" + parts[1]
        if "# 🕙 Second Hour" in formatted:
            parts = formatted.split("# 🕙 Second Hour")
            if len(parts) > 2:
                formatted = "# 🕙 Second Hour" + parts[1]
        if "# 📻 First Hour" in formatted:
            parts = formatted.split("# 📻 First Hour")
            if len(parts) > 2:
                formatted = "# 📻 First Hour" + parts[1]

        formatted = re.sub(r'^# (.+)$', r'<h1>\1</h1>', formatted, flags=re.MULTILINE)
        formatted = re.sub(r'^### (.+)$', r'<h3>\1</h3>', formatted, flags=re.MULTILINE)
        formatted = re.sub(r'^## (.+)$', r'<h2>\1</h2>', formatted, flags=re.MULTILINE)
        
        # Bold
        formatted = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', formatted)
        
        # Bullet points - convert * items to HTML list
        lines = formatted.split('\n')
        in_list = False
        new_lines = []
        for line in lines:
            if line.strip().startswith('* '):
                if not in_list:
                    new_lines.append('<ul>')
                    in_list = True
                new_lines.append(f'<li>{line.strip()[2:]}</li>')
            else:
                if in_list:
                    new_lines.append('</ul>')
                    in_list = False
                new_lines.append(line)
        if in_list:
            new_lines.append('</ul>')
        formatted = '\n'.join(new_lines)
        
        # Paragraphs - wrap non-HTML lines in <p> tags
        final_lines = []
        for line in formatted.split('\n'):
            line = line.strip()
            if line and not line.startswith('<'):
                final_lines.append(f'<p>{line}</p>')
            elif line:
                final_lines.append(line)
        
        html_parts.append('\n'.join(final_lines))
        html_parts.append('<hr>')
    
    return "\n".join(html_parts)


from functools import lru_cache


@lru_cache(maxsize=8)
def get_or_create_category(name: str) -> int:
    """Look up a WordPress category ID by name, creating it if it doesn't exist."""
    import requests

    api_url = f"{CONFIG['wordpress_url'].rstrip('/')}/wp-json/wp/v2/categories"
    auth = (CONFIG['wordpress_user'], CONFIG['wordpress_app_password'])

    resp = requests.get(api_url, params={"search": name, "per_page": 100}, auth=auth, timeout=30)
    resp.raise_for_status()
    for cat in resp.json():
        if cat["name"].lower() == name.lower():
            return cat["id"]

    log(f"Category '{name}' not found, creating it...")
    create_resp = requests.post(api_url, json={"name": name}, auth=auth, timeout=30)
    create_resp.raise_for_status()
    new_id = create_resp.json()["id"]
    log(f"Created category '{name}' (id {new_id})")
    return new_id


def post_to_wordpress(title: str, content: str, status: str = "draft", category: str = "Matt and Bob") -> dict:
    """Create WordPress post via REST API."""
    if not all([CONFIG["wordpress_url"], CONFIG["wordpress_user"], CONFIG["wordpress_app_password"]]):
        raise ValueError("WordPress credentials not configured")

    import requests

    api_url = f"{CONFIG['wordpress_url'].rstrip('/')}/wp-json/wp/v2/posts"

    log(f"Posting to WordPress ({status})...")

    try:
        category_id = get_or_create_category(category)
        categories = [category_id]
    except Exception as e:
        log(f"Could not resolve category '{category}', posting without one: {e}")
        categories = []

    payload = {
        "title": title,
        "content": content,
        "status": status,
    }
    if categories:
        payload["categories"] = categories

    response = requests.post(
        api_url,
        auth=(CONFIG['wordpress_user'], CONFIG['wordpress_app_password']),
        json=payload,
        timeout=60
    )
    response.raise_for_status()
    result = response.json()

    log(f"Post created: {result.get('link', 'No link')}")
    return result


# ============================================================================
# MAIN PIPELINE FUNCTIONS
# ============================================================================

def run_pipeline():
    """Run the full automation pipeline."""
    ensure_dirs()
    state = load_state()
    
    log("=" * 60)
    log("PODCAST AUTOMATION PIPELINE")
    log("=" * 60)
    
    try:
        rss_content = fetch_rss_feed()
        episode = parse_latest_episode(rss_content)
    except Exception as e:
        log(f"Failed to fetch RSS: {e}")
        log("Trying KLBJ/Apple fallback...")
        apple_result = try_apple_podcasts_fallback()
        if apple_result:
            audio_path, episode = apple_result
            # Skip to transcription since we already have the audio
            try:
                transcript_path = transcribe_audio(audio_path)
            except Exception as e:
                log(f"Transcription failed: {e}")
                return
            audio_filename = Path(audio_path).stem
            backup_to_truenas(audio_path, audio_filename)
            upload_to_chappie(audio_path)
            transcript = read_transcript(transcript_path)
            analysis = analyze_transcript(transcript, episode["title"])
            # Save analysis
            output_filename = f"{datetime.now().strftime('%Y-%m-%d')}_{audio_filename}_analysis.json"
            output_path = os.path.join(CONFIG["outputs_dir"], output_filename)
            with open(output_path, "w") as f:
                json.dump({
                    "episode": episode,
                    "analysis": analysis,
                    "audio_path": audio_path,
                    "transcript_path": transcript_path,
                }, f, indent=2, default=str)
            log(f"Analysis saved: {output_path}")
            tldr_text = analysis.get("analysis", {}).get("tldr", "")
            if tldr_text:
                post_title = generate_seo_title(tldr_text, episode["title"])
            else:
                post_title = episode["title"]
            post_content = format_post_content(analysis, episode, Path(audio_path).name)
            result = post_to_wordpress(post_title, post_content, status="publish")
            state["processed_episodes"].append(episode["guid"])
            save_state(state)
            send_email_notification(episode, result.get("link", ""))
            log(f"============================================================")
            log(f"✅ Pipeline complete! Post published: {result.get('link', '')}")
            log(f"============================================================")
            return
        else:
            log("No episode found via fallback either, skipping")
            return
    
    if not episode:
        log("No episode found in RSS feed")
        return
    
    log(f"Latest episode: {episode['title']}")
    log(f"Published: {episode['pub_date']}")
    
    if not is_todays_episode(episode):
        log("Latest episode is not from today, trying Apple Podcasts...")
        apple_result = try_apple_podcasts_fallback()
        if apple_result:
            audio_path, episode = apple_result
            # Continue with the downloaded file
        else:
            log("No new episode found on Apple Podcasts either, skipping")
            return
    elif episode["guid"] in state["processed_episodes"]:
        log("Episode already processed, skipping")
        return
    else:
        # Also check if we already processed via Apple fallback today
        from datetime import datetime
        today_fallback = f"fallback-{datetime.now().strftime('%Y%m%d')}"
        if today_fallback in state["processed_episodes"]:
            log("Episode already processed via Apple Podcasts fallback today, skipping")
            return
        # Download from Omny RSS
        try:
            audio_path = download_episode(episode)
        except Exception as e:
            log(f"Download failed: {e}")
            return
    
    # Download handled above
    
    # Transcribe
    try:
        transcript_path = transcribe_audio(audio_path)
    except Exception as e:
        log(f"Transcription failed: {e}")
        return
    
    # Get audio filename for backups
    audio_filename = Path(audio_path).stem
    
    # Backup to TrueNAS
    backup_to_truenas(audio_path, audio_filename)
    
    # Upload to chappie (WordPress server)
    upload_to_chappie(audio_path)
    
    # Analyze
    try:
        transcript = read_transcript(transcript_path)
        analysis = analyze_transcript(transcript, episode["title"])
    except Exception as e:
        log(f"Analysis failed: {e}")
        return
    
    # Save analysis
    output_filename = f"{datetime.now().strftime('%Y-%m-%d')}_{audio_filename}_analysis.json"
    output_path = os.path.join(CONFIG["outputs_dir"], output_filename)
    
    with open(output_path, "w") as f:
        json.dump({
            "episode": episode,
            "analysis": analysis,
            "audio_path": audio_path,
            "transcript_path": transcript_path,
        }, f, indent=2, default=str)
    
    log(f"Analysis saved: {output_path}")
    
    # Auto-publish to WordPress with SEO title
    tldr_text = analysis.get("analysis", {}).get("tldr", "")
    if tldr_text:
        post_title = generate_seo_title(tldr_text, episode["title"])
    else:
        post_title = f"Matt & Bob {datetime.now().strftime('%m-%d-%Y')} - {episode['title']}"
    mp3_filename = Path(audio_path).name
    post_content = format_post_content(analysis, episode, mp3_filename)
    
    try:
        result = post_to_wordpress(post_title, post_content, status="publish")
        post_url = result.get("link", "")
        
        # Mark as processed
        state["processed_episodes"].append(episode["guid"])
        state["pending_approval"] = None
        save_state(state)
        
        # Send success notification
        notify_posted(episode["title"], post_url)
        
        log("=" * 60)
        log(f"✅ Pipeline complete! Post published: {post_url}")
        log("=" * 60)
        
    except Exception as e:
        log(f"Failed to post to WordPress: {e}")
        # Still save as pending in case we need to retry
        state["pending_approval"] = {
            "output_path": output_path,
            "episode": episode,
            "timestamp": datetime.now().isoformat(),
        }
        save_state(state)
        notify_for_approval(episode["title"], analysis, output_path)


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
    
    with open(output_path) as f:
        data = json.load(f)
    
    episode = data["episode"]
    analysis = data["analysis"]
    audio_path = data.get("audio_path", "")
    
    # Generate SEO title
    tldr_text = analysis.get("analysis", {}).get("tldr", "")
    if tldr_text:
        post_title = generate_seo_title(tldr_text, episode["title"])
    else:
        post_title = f"Matt & Bob {datetime.now().strftime('%m-%d-%Y')} - {episode['title']}"
    mp3_filename = Path(audio_path).name if audio_path else None
    post_content = format_post_content(analysis, episode, mp3_filename)
    
    try:
        result = post_to_wordpress(post_title, post_content, status="publish")
        post_url = result.get("link", "")
        
        state["processed_episodes"].append(episode["guid"])
        state["pending_approval"] = None
        save_state(state)
        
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
    
    if episode.get("guid"):
        state["processed_episodes"].append(episode["guid"])
    state["pending_approval"] = None
    save_state(state)
    
    log("Pending approval rejected. Episode marked as processed.")


def check_config():
    """Verify configuration is complete."""
    log("Checking configuration...")
    
    issues = []
    warnings = []
    
    if not CONFIG["anthropic_api_key"]:
        issues.append("ANTHROPIC_API_KEY not set")
    if not CONFIG["wordpress_url"]:
        issues.append("WORDPRESS_URL not set")
    if not CONFIG["wordpress_user"]:
        issues.append("WORDPRESS_USER not set")
    if not CONFIG["wordpress_app_password"]:
        issues.append("WORDPRESS_APP_PASSWORD not set")
    if not CONFIG["email_sender"]:
        issues.append("EMAIL_SENDER not set")
    if not os.path.exists(CONFIG["mlx_transcriber_dir"]):
        issues.append(f"MLX transcriber not found: {CONFIG['mlx_transcriber_dir']}")
    
    # Check TrueNAS mount (warning, not error)
    if not os.path.exists("/Volumes/Myfiles"):
        warnings.append("TrueNAS not mounted at /Volumes/Myfiles - backups will be skipped")
    else:
        if not os.path.exists(CONFIG["truenas_audio_dir"]):
            warnings.append(f"TrueNAS audio dir not found: {CONFIG['truenas_audio_dir']}")
        if not os.path.exists(CONFIG["truenas_transcripts_dir"]):
            warnings.append(f"TrueNAS transcripts dir not found: {CONFIG['truenas_transcripts_dir']}")
    
    if issues:
        log("Configuration issues found:")
        for issue in issues:
            log(f"  ❌ {issue}")
        return False
    
    if warnings:
        log("Warnings:")
        for warning in warnings:
            log(f"  ⚠️ {warning}")
    
    log("✅ Configuration looks good!")
    return True


def print_usage():
    print("""
Matt & Bob Podcast Automation Pipeline

Usage:
    python3 podcast_pipeline.py              Run the full pipeline
    python3 podcast_pipeline.py --approve    Approve pending and post to WordPress
    python3 podcast_pipeline.py --reject     Reject pending without posting
    python3 podcast_pipeline.py --check      Check configuration
    python3 podcast_pipeline.py --help       Show this help
""")


if __name__ == "__main__":
    # Load .env file
    env_file = os.path.join(CONFIG["base_dir"], ".env")
    if os.path.exists(env_file):
        with open(env_file) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    os.environ[key.strip()] = value.strip().strip('"\'')
        CONFIG["anthropic_api_key"] = os.environ.get("ANTHROPIC_API_KEY", "")
        CONFIG["wordpress_url"] = os.environ.get("WORDPRESS_URL", "")
        CONFIG["wordpress_user"] = os.environ.get("WORDPRESS_USER", "")
        CONFIG["wordpress_app_password"] = os.environ.get("WORDPRESS_APP_PASSWORD", "")
        CONFIG["email_sender"] = os.environ.get("EMAIL_SENDER", "")
        CONFIG["email_password"] = os.environ.get("EMAIL_PASSWORD", "")
        CONFIG["email_recipient"] = os.environ.get("EMAIL_RECIPIENT", "")
    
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
