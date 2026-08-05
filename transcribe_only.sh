#!/bin/bash
# Transcribe-only script - no analysis or posting
# Usage: ./transcribe_only.sh /path/to/audio.mp3 [more files...]
# Usage: ./transcribe_only.sh ~/Desktop/*.mp3

set -e

if [ -z "$1" ]; then
    echo "Usage: ./transcribe_only.sh /path/to/audio.mp3 [more files...]"
    echo "       ./transcribe_only.sh ~/Desktop/*.mp3"
    exit 1
fi

echo "========================================"
echo "Copying $# file(s) to transcriber folder"
echo "========================================"

for INPUT_FILE in "$@"; do
    if [ ! -f "$INPUT_FILE" ]; then
        echo "Warning: File not found, skipping: $INPUT_FILE"
        continue
    fi
    
    BASENAME=$(basename "$INPUT_FILE")
    echo "  Copying: $BASENAME"
    cp "$INPUT_FILE" ~/Documents/podcast-transcriber/to_transcribe/
done

echo ""
echo "========================================"
echo "Starting transcription (~43 min per file)"
echo "========================================"

cd ~/Documents/podcast-transcriber
python transcribe_mlx.py

echo ""
echo "========================================"
echo "✅ Transcription complete!"
echo "========================================"
echo "Output location: ~/Documents/podcast-transcriber/transcripts/"
