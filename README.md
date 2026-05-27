# Podcast Automation Pipeline

Automated transcription and analysis pipeline for the Matt & Bob in the Mornings radio show.

## What It Does

```
12:15 PM ──▶ Check RSS ──▶ Download ──▶ Transcribe ──▶ Analyze ──▶ Notify ──▶ Approve ──▶ Post
                                         (1 hour)      (Claude)    (Email)    (Manual)   (WordPress)
```

1. **Checks RSS feed** for today's episode
2. **Downloads** the MP3 automatically
3. **Transcribes** using WhisperX with speaker diarization (~1 hour on Mac Mini GPU)
4. **Analyzes** transcript with Claude API using custom prompts for show segments
5. **Sends email** notification with preview for quality control
6. **Posts to WordPress** after manual approval

## Quick Start

```bash
# First time setup
cd ~/podcast-automation
cp .env.example .env
# Edit .env with your API keys and passwords

# Test configuration
python3 podcast_pipeline.py --check

# Run manually
python3 podcast_pipeline.py

# Approve and post
python3 podcast_pipeline.py --approve
```

## Requirements

- macOS with GPU (for WhisperX acceleration)
- Python 3.8+
- WhisperX installed and working
- Claude API key
- WordPress site with REST API
- Gmail account (for notifications)

## Setup

See [SETUP.md](SETUP.md) for detailed instructions.

## Commands

| Command | Description |
|---------|-------------|
| `python3 podcast_pipeline.py` | Run full pipeline |
| `python3 podcast_pipeline.py --approve` | Approve pending and post to WordPress |
| `python3 podcast_pipeline.py --reject` | Reject pending, mark as processed |
| `python3 podcast_pipeline.py --check` | Verify configuration |
| `python3 podcast_pipeline.py --help` | Show help |

## Configuration

All settings are in `.env`:

```bash
ANTHROPIC_API_KEY=sk-ant-...
WORDPRESS_URL=https://yourdomain.com
WORDPRESS_USER=admin
WORDPRESS_APP_PASSWORD=xxxx xxxx xxxx xxxx
EMAIL_SENDER=you@gmail.com
EMAIL_PASSWORD=xxxx xxxx xxxx xxxx
EMAIL_RECIPIENT=you@gmail.com
HF_TOKEN=hf_...
```

## Cron Schedule

Add to crontab for daily automation:

```cron
15 12 * * 1-5 cd ~/podcast-automation && /usr/bin/python3 podcast_pipeline.py >> logs/cron.log 2>&1
```

## Project Structure

```
~/podcast-automation/
├── podcast_pipeline.py    # Main automation script
├── .env                   # Your configuration (don't commit!)
├── .env.example           # Template for configuration
├── state.json             # Tracks processed episodes
├── downloads/             # Downloaded MP3 files
├── transcripts/           # WhisperX output files
├── outputs/               # Claude analysis JSON files
└── logs/                  # Cron job logs
```
