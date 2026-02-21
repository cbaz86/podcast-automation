#!/bin/bash
# Podcast Automation Wrapper Script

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
