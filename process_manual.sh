#!/bin/bash
# Manual podcast processing script
# Usage: ./process_manual.sh /path/to/audio.mp3

set -e

# Check if file provided
if [ -z "$1" ]; then
    echo "Usage: ./process_manual.sh /path/to/audio.mp3"
    exit 1
fi

INPUT_FILE="$1"

# Check if file exists
if [ ! -f "$INPUT_FILE" ]; then
    echo "Error: File not found: $INPUT_FILE"
    exit 1
fi

# Extract date from filename or prompt for it
# Expected format: Matt_and_Bob_MM-DD-YY.mp3
BASENAME=$(basename "$INPUT_FILE" .mp3)

# Try to extract date from filename
if [[ "$BASENAME" =~ ([0-9]{2})-([0-9]{2})-([0-9]{2}) ]]; then
    DATE_STR="${BASH_REMATCH[0]}"
    FORMATTED_NAME="Matt_and_Bob_${DATE_STR}"
else
    echo "Could not detect date from filename."
    echo "Enter date in MM-DD-YY format (e.g., 07-23-26):"
    read DATE_STR
    FORMATTED_NAME="Matt_and_Bob_${DATE_STR}"
fi

echo "========================================"
echo "Processing: $FORMATTED_NAME"
echo "========================================"

# Step 1: Copy to transcriber folder
echo "[1/8] Copying to transcriber folder..."
cp "$INPUT_FILE" ~/Documents/podcast-transcriber/to_transcribe/${FORMATTED_NAME}.mp3

# Step 2: Run transcription
echo "[2/8] Running transcription (this takes ~43 min)..."
cd ~/Documents/podcast-transcriber
python transcribe_mlx.py

# Step 3: Copy transcripts to pipeline folders
echo "[3/8] Copying transcripts to pipeline..."
cd ~/podcast-automation
cp ~/Documents/podcast-transcriber/transcripts/txt/${FORMATTED_NAME}.txt transcripts/txt/
cp ~/Documents/podcast-transcriber/transcripts/json/${FORMATTED_NAME}.json transcripts/json/
cp ~/Documents/podcast-transcriber/transcripts/srt/${FORMATTED_NAME}.srt transcripts/srt/
cp ~/Documents/podcast-transcriber/transcripts/vtt/${FORMATTED_NAME}.vtt transcripts/vtt/

# Step 4: Copy audio to downloads
echo "[4/8] Copying audio to downloads..."
cp "$INPUT_FILE" ~/podcast-automation/downloads/${FORMATTED_NAME}.mp3

# Step 5-8: Run Python pipeline (backup, upload, analyze, post)
echo "[5/8] Backing up, uploading, analyzing, and posting..."
cd ~/podcast-automation
python3 << PYTHON
import podcast_pipeline as pp
import json
import os
import urllib.request
import re
from datetime import datetime

# Load env
with open('.env') as f:
    for line in f:
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            key, value = line.split('=', 1)
            os.environ[key.strip()] = value.strip()

pp.CONFIG['anthropic_api_key'] = os.environ.get('ANTHROPIC_API_KEY', '')
pp.CONFIG['wordpress_url'] = os.environ.get('WORDPRESS_URL', '')
pp.CONFIG['wordpress_user'] = os.environ.get('WORDPRESS_USER', '')
pp.CONFIG['wordpress_app_password'] = os.environ.get('WORDPRESS_APP_PASSWORD', '')
pp.CONFIG['podcast_base_url'] = 'https://bazancast.com/podcasts'

audio_filename = '${FORMATTED_NAME}'

print('[5/8] Backing up to TrueNAS...')
os.system(f'cp downloads/{audio_filename}.mp3 /Volumes/Myfiles/raw_audio/')
os.system(f'cp transcripts/txt/{audio_filename}.txt /Volumes/Myfiles/transcripts/')
os.system(f'cp transcripts/vtt/{audio_filename}.vtt /Volumes/Myfiles/transcripts/')

print('[6/8] Uploading to chappie...')
pp.upload_to_chappie(f'downloads/{audio_filename}.mp3')

print('[7/8] Analyzing transcript...')
transcript = pp.read_transcript(f'transcripts/vtt/{audio_filename}.vtt')
analysis = pp.analyze_transcript(transcript, f'Matt and Bob ${DATE_STR}')

output_path = f'outputs/{datetime.now().strftime("%Y-%m-%d")}_{audio_filename}_analysis.json'
episode = {'title': f'Matt and Bob ${DATE_STR}', 'link': '', 'pub_date': datetime.now().strftime('%a, %d %b %Y')}
with open(output_path, 'w') as f:
    json.dump({'episode': episode, 'analysis': analysis}, f, indent=2)
print(f'Analysis saved: {output_path}')

tldr_text = analysis.get('analysis', {}).get('tldr', '')
if tldr_text:
    post_title = pp.generate_seo_title(tldr_text, episode['title'])
else:
    post_title = f'Matt and Bob ${DATE_STR}'

print('[8/8] Posting to WordPress...')
mp3_filename = f'{audio_filename}.mp3'
post_content = pp.format_post_content(analysis, episode, mp3_filename)
result = pp.post_to_wordpress(post_title, post_content, status='publish')
print(f'Posted: {result.get("link", "")}')

# Add fallback date marker AND RSS GUID to state.json to prevent duplicate processing
from datetime import datetime
fallback_guid = f"fallback-{datetime.now().strftime('%Y%m%d')}"
try:
    with open('state.json', 'r') as f:
        state = json.load(f)
    if fallback_guid not in state['processed_episodes']:
        state['processed_episodes'].append(fallback_guid)
        with open('state.json', 'w') as f:
            json.dump(state, f, indent=2)
        print(f'Added fallback GUID: {fallback_guid}')
except Exception as e:
    print(f'Warning: Could not add fallback GUID: {e}')

print('Fetching RSS GUID...')
try:
    rss_url = 'https://waterloo-rss.streamguys1.com/matt-and-bob/mornings-with-matt-and-bob-itunes.xml'
    with urllib.request.urlopen(rss_url, timeout=30) as response:
        rss_content = response.read().decode('utf-8')
    # Find first GUID (latest episode)
    guid_match = re.search(r'<guid[^>]*>([^<]+)</guid>', rss_content)
    if guid_match:
        guid = guid_match.group(1)
        with open('state.json', 'r') as f:
            state = json.load(f)
        if guid not in state['processed_episodes']:
            state['processed_episodes'].append(guid)
            with open('state.json', 'w') as f:
                json.dump(state, f, indent=2)
            print(f'Added GUID to state.json: {guid}')
        else:
            print('GUID already in state.json')
except Exception as e:
    print(f'Warning: Could not add GUID to state.json: {e}')

print('')
print('======================================')
print('✅ Manual processing complete!')
print('======================================')
PYTHON
