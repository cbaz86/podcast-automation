#!/bin/bash
# Transcribe-only script - no analysis or posting
# Usage: ./transcribe_only.sh /path/to/audio.mp3

set -e

if [ -z "$1" ]; then
    echo "Usage: ./transcribe_only.sh /path/to/audio.mp3"
    exit 1
fi

INPUT_FILE="$1"

if [ ! -f "$INPUT_FILE" ]; then
    echo "Error: File not found: $INPUT_FILE"
    exit 1
fi

BASENAME=$(basename "$INPUT_FILE" .mp3)

echo "========================================"
echo "Transcribing: $BASENAME"
echo "========================================"

# Copy to transcriber folder
echo "[1/2] Copying to transcriber folder..."
cp "$INPUT_FILE" ~/Documents/podcast-transcriber/to_transcribe/${BASENAME}.mp3

# Run transcription
echo "[2/2] Running transcription (this takes ~43 min)..."
cd ~/Documents/podcast-transcriber
python transcribe_mlx.py

echo ""
echo "========================================"
echo "✅ Transcription complete!"
echo "========================================"
echo "Output files:"
echo "  TXT:  ~/Documents/podcast-transcriber/transcripts/txt/${BASENAME}.txt"
echo "  VTT:  ~/Documents/podcast-transcriber/transcripts/vtt/${BASENAME}.vtt"
echo "  SRT:  ~/Documents/podcast-transcriber/transcripts/srt/${BASENAME}.srt"
echo "  JSON: ~/Documents/podcast-transcriber/transcripts/json/${BASENAME}.json"
