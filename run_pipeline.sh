#!/bin/bash
# Podcast Automation Wrapper Script

LOCKFILE="/tmp/podcast_pipeline.lock"

# Check if already running
if [ -f "$LOCKFILE" ]; then
    # Check if the process is actually still running
    if ps -p $(cat "$LOCKFILE") > /dev/null 2>&1; then
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] Pipeline already running, skipping" >> ~/podcast-automation/logs/cron.log
        exit 0
    else
        # Stale lock file, remove it
        rm -f "$LOCKFILE"
    fi
fi

# Create lock file with our PID
echo $$ > "$LOCKFILE"

# Cleanup on exit
trap "rm -f $LOCKFILE" EXIT

# Add Homebrew paths (where ffmpeg is installed)
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

# Load conda
source ~/miniconda3/etc/profile.d/conda.sh

# Activate base environment
conda activate base

# Change to automation directory
cd ~/podcast-automation

# Run the pipeline with unbuffered output
python3 -u podcast_pipeline.py >> ~/podcast-automation/logs/cron.log 2>&1
