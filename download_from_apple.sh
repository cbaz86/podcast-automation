#!/bin/bash
# Download podcast from Apple Podcasts using yt-dlp
# Usage: ./download_from_apple.sh [apple_podcast_url]
# If no URL provided, it fetches the latest episode automatically

set -e

PODCAST_ID="1606920968"  # Mornings with Matt and Bob

if [ -n "$1" ]; then
    URL="$1"
else
    # Get latest episode URL
    echo "Fetching latest episode from Apple Podcasts..."
    URL="https://podcasts.apple.com/us/podcast/mornings-with-matt-and-bob/id${PODCAST_ID}"
fi

echo "Downloading from: $URL"
cd ~/Desktop

yt-dlp --no-playlist -o "%(title)s.%(ext)s" "$URL"

echo ""
echo "========================================"
echo "✅ Download complete!"
echo "========================================"
ls -la ~/Desktop/*.mp3 | tail -5
