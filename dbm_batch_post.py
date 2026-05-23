#!/usr/bin/env python3
"""
Batch process and post Dudley and Bob with Matt episodes
"""

import os
import sys
import json
import re
import time
from pathlib import Path
from datetime import datetime

# Add podcast-automation to path
sys.path.insert(0, os.path.expanduser("~/podcast-automation"))
import podcast_pipeline as pp

# DBM-specific prompts
SYSTEM_PROMPT_DBM = """You are analyzing transcripts from "Dudley and Bob with Matt", 
a legendary radio show that aired on KLBJ FM in Austin, Texas. The main hosts are 
Dale Dudley (the lead host), Bob Fonseca, and Matt Bearden. 
Provide detailed, well-organized responses. 
If timestamps are present in the transcript, include them in your answers."""

PROMPT_DBM = """I'm providing a portion of a Dudley and Bob with Matt radio show transcript.

Please analyze and provide:
- What topics did Dale, Bob, and Matt discuss?
- What did Dale yell about?
- Was Dale mad at someone? Who and why?
- Were there any funny moments or memorable quotes?
- Were there any phone callers? Who and what was the call about?
- Were there any guests on the show?
- Were there any news stories discussed?
- Were there any personal stories shared by the hosts?
- What food/restaurants were mentioned?
- Were there any recurring bits or segments?
- Provide a detailed summary of this portion.

Include timestamps in your answers where available.

FORMAT YOUR RESPONSE FOR WORDPRESS with fun emojis and clean formatting:
- Use ### headers with relevant emojis for each section
- Add fun, relevant emojis throughout the text
- Use bullet points with * for lists
- Bold important names with **text**
- Include timestamps in parentheses
- Add emojis at the end of paragraphs
- If a section has no content, mark it with ❌

TRANSCRIPT:
{transcript}"""

def analyze_dbm_transcript(transcript: str, title: str) -> dict:
    """Analyze DBM transcript using Claude API."""
    pp.log("Splitting transcript into sections...")
    sections = pp.split_transcript(transcript, 3)
    
    analysis = {"analysis": {}}
    
    for i, section in enumerate(sections, 1):
        pp.log(f"Analyzing section {i}/3...")
        
        if i > 1:
            pp.log(f"Waiting {pp.CONFIG['api_delay_seconds']} seconds before next API call...")
            time.sleep(pp.CONFIG["api_delay_seconds"])
        
        try:
            # Use DBM prompt
            prompt = PROMPT_DBM.format(transcript=section)
            
            request_body = json.dumps({
                "model": pp.CONFIG["claude_model"],
                "max_tokens": 4096,
                "system": SYSTEM_PROMPT_DBM,
                "messages": [{"role": "user", "content": prompt}]
            }).encode("utf-8")
            
            import urllib.request
            req = urllib.request.Request(
                "https://api.anthropic.com/v1/messages",
                data=request_body,
                headers={
                    "Content-Type": "application/json",
                    "x-api-key": pp.CONFIG["anthropic_api_key"],
                    "anthropic-version": "2023-06-01",
                },
                method="POST"
            )
            
            pp.log("Querying Claude API...")
            with urllib.request.urlopen(req, timeout=180) as response:
                result = json.loads(response.read().decode("utf-8"))
            
            if "content" in result and len(result["content"]) > 0:
                analysis["analysis"][f"section_{i}"] = result["content"][0]["text"]
                pp.log(f"Section {i} analysis complete")
            
        except Exception as e:
            pp.log(f"Error analyzing section {i}: {e}")
            analysis["analysis"][f"section_{i}"] = f"Error: {e}"
    
    return analysis

def main():
    # Load environment
    env_file = os.path.expanduser("~/podcast-automation/.env")
    with open(env_file) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ[key.strip()] = value.strip()
    
    pp.CONFIG["anthropic_api_key"] = os.environ.get("ANTHROPIC_API_KEY", "")
    pp.CONFIG["wordpress_url"] = os.environ.get("WORDPRESS_URL", "")
    pp.CONFIG["wordpress_user"] = os.environ.get("WORDPRESS_USER", "")
    pp.CONFIG["wordpress_app_password"] = os.environ.get("WORDPRESS_APP_PASSWORD", "")
    pp.CONFIG["podcast_base_url"] = "https://bazancast.com/podcasts"
    
    # Find DBM transcripts
    vtt_dir = "/Users/chrisbazan/Documents/podcast-transcriber/transcripts/vtt"
    dbm_files = [f for f in os.listdir(vtt_dir) if f.startswith("DBM") and f.endswith(".vtt")]
    
    print(f"Found {len(dbm_files)} DBM episodes to process:")
    for f in dbm_files:
        print(f"  - {f}")
    
    print("\nProcess all? (y/n): ", end="")
    if input().strip().lower() != "y":
        print("Aborted.")
        return
    
    for vtt_file in sorted(dbm_files):
        print(f"\n{'='*60}")
        print(f"Processing: {vtt_file}")
        print('='*60)
        
        # Read transcript
        vtt_path = os.path.join(vtt_dir, vtt_file)
        with open(vtt_path) as f:
            transcript = f.read()
        
        # Extract date and title from filename
        # Format: DBM 8-16-21 Party Review, Crushed It and Pedicure.vtt
        match = re.match(r"DBM (\d{1,2})-(\d{1,2})-(\d{2}) (.+)\.vtt", vtt_file)
        if match:
            month, day, year, title_part = match.groups()
            date_str = f"{month}-{day}-{year}"
            full_title = f"Dudley and Bob with Matt {date_str} - {title_part}"
        else:
            full_title = vtt_file.replace(".vtt", "")
            date_str = "unknown"
        
        # Analyze
        print("Analyzing transcript...")
        analysis = analyze_dbm_transcript(transcript, full_title)
        
        # Format content
        episode = {"title": full_title, "link": ""}
        mp3_filename = vtt_file.replace(".vtt", ".mp3")
        post_content = pp.format_post_content(analysis, episode, mp3_filename)
        
        # Post to WordPress
        post_title = f"DBM {date_str} - {title_part}" if match else full_title
        print(f"Posting: {post_title}")
        
        try:
            result = pp.post_to_wordpress(post_title, post_content, status="publish")
            print(f"✅ Posted: {result.get('link', '')}")
        except Exception as e:
            print(f"❌ Failed to post: {e}")
        
        # Wait between posts
        print("Waiting 30 seconds before next episode...")
        time.sleep(30)
    
    print("\n" + "="*60)
    print("All episodes processed!")
    print("="*60)

if __name__ == "__main__":
    main()
