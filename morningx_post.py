#!/usr/bin/env python3
"""
Analyze and post Morning X episodes as DRAFT
"""

import os
import sys
import json
import time

sys.path.insert(0, os.path.expanduser("~/podcast-automation"))
import podcast_pipeline as pp

# Morning X prompts
SYSTEM_PROMPT_MX = """You are analyzing transcripts from "Morning X", 
a morning radio show on 101X in Austin, Texas. The hosts are:
- Trevin (veteran broadcaster, dad, Oak Hill OG, taco lover)
- Sawyer Stull (young comedian, 30 years old, stand-up comic)

They have great chemistry - the veteran and the rookie, the dad and the dude.
Provide detailed, entertaining responses that capture their vibe.
If timestamps are present in the transcript, include them in your answers."""

PROMPT_MX = """I'm providing a portion of a Morning X radio show transcript.

Please analyze and provide:
- What topics did Trevin and Sawyer discuss?
- Were there any funny moments or jokes from Sawyer?
- What Austin-related topics came up? (local news, events, restaurants, things to do)
- Were there any sports discussions?
- Were there any music discussions or song mentions?
- Were there any phone callers? Who and what was the call about?
- Were there any guests on the show?
- Were there any news stories discussed?
- Were there any personal stories shared by the hosts?
- What food/restaurants/tacos were mentioned?
- Were there any comedy bits or recurring segments?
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

def analyze_mx_transcript(transcript: str, title: str) -> dict:
    """Analyze Morning X transcript using Claude API."""
    pp.log("Splitting transcript into sections...")
    sections = pp.split_transcript(transcript, 3)
    
    analysis = {"analysis": {}}
    
    for i, section in enumerate(sections, 1):
        pp.log(f"Analyzing section {i}/3...")
        
        if i > 1:
            pp.log(f"Waiting {pp.CONFIG['api_delay_seconds']} seconds before next API call...")
            time.sleep(pp.CONFIG["api_delay_seconds"])
        
        try:
            prompt = PROMPT_MX.format(transcript=section)
            
            request_body = json.dumps({
                "model": pp.CONFIG["claude_model"],
                "max_tokens": 4096,
                "system": SYSTEM_PROMPT_MX,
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
    
    # Read transcript
    vtt_path = "/Users/chrisbazan/Documents/podcast-transcriber/transcripts/vtt/1e830d6a-5988-54ae-a637-4ed317575b66.vtt"
    
    print("Reading transcript...")
    with open(vtt_path) as f:
        transcript = f.read()
    
    # Get episode date
    from datetime import datetime
    today = datetime.now().strftime("%m-%d-%y")
    
    title = f"Morning X {today} - Trevin and Sawyer"
    
    print(f"Analyzing: {title}")
    analysis = analyze_mx_transcript(transcript, title)
    
    # Save analysis
    output_file = f"~/podcast-automation/outputs/morningx_{today}_analysis.json"
    output_file = os.path.expanduser(output_file)
    with open(output_file, 'w') as f:
        json.dump(analysis, f, indent=2)
    print(f"Analysis saved: {output_file}")
    
    # Format content (no audio for now)
    episode = {"title": title, "link": ""}
    post_content = pp.format_post_content(analysis, episode, None)
    
    # Post as DRAFT
    post_title = f"Morning X {today} - Trevin & Sawyer on 101X"
    print(f"\nPosting as DRAFT: {post_title}")
    
    result = pp.post_to_wordpress(post_title, post_content, status="draft")
    print(f"\n✅ Draft created: {result.get('link', '')}")
    print("\n👉 Go to WordPress to review and publish when ready!")

if __name__ == "__main__":
    main()
