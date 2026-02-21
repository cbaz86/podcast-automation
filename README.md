# Podcast Automation Pipeline

A fully automated system that downloads, transcribes, analyzes, and publishes daily podcast episodes with zero manual intervention.

## What It Does

Every weekday at 12:15 PM, this pipeline automatically:

1. **Downloads** the latest episode from the RSS feed
2. **Transcribes** audio using GPU-accelerated MLX Whisper with speaker diarization (~45-60 min)
3. **Backs up** audio and transcripts to TrueNAS storage
4. **Uploads** audio to self-hosted WordPress server
5. **Analyzes** the transcript using Claude API with custom prompts for show segments
6. **Publishes** a formatted blog post with embedded audio player and emoji-formatted show notes
7. **Sends** email notification on completion

## Architecture
```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   Mac Mini M1   │────▶│    TrueNAS      │     │    Chappie      │
│  (Transcription)│     │  (NAS Backup)   │     │  (WordPress)    │
│                 │────▶│                 │     │                 │
│  - MLX Whisper  │     │  - raw_audio/   │     │  - Self-hosted  │
│  - Claude API   │     │  - transcripts/ │     │    audio files  │
│  - Cron job     │     │                 │     │                 │
└─────────────────┘     └─────────────────┘     └─────────────────┘
         │                                               │
         └───────────────────────────────────────────────┘
                         SCP Upload
```

## Tech Stack

- **Python 3** - Main automation script
- **MLX Whisper** - GPU-accelerated speech-to-text (Apple Silicon optimized)
- **Pyannote** - Speaker diarization
- **Claude API** - AI-powered transcript analysis
- **WordPress REST API** - Automated publishing
- **TrueNAS** - Network storage backup via SMB
- **Cron** - Scheduled execution

## Hardware

| Machine | Role | Specs |
|---------|------|-------|
| Mac Mini M1 | Transcription & orchestration | M1, 8GB RAM |
| TrueNAS | Storage backup | 2.3TB ZFS pool |
| Chappie (HP ProDesk) | WordPress hosting | i5-10500T, 8GB RAM, 500GB external |

## Files
```
podcast-automation/
├── podcast_pipeline.py    # Main automation script
├── run_pipeline.sh        # Cron wrapper script
├── .env                   # API keys and credentials (not in repo)
├── downloads/             # Downloaded MP3 files
├── transcripts/           # Transcription outputs (txt, json, srt, vtt)
├── outputs/               # Analysis JSON files
└── logs/                  # Cron execution logs
```

## Setup

### 1. Clone and configure
```bash
git clone https://github.com/yourusername/podcast-automation.git
cd podcast-automation
cp .env.example .env
# Edit .env with your credentials
```

### 2. Install dependencies
```bash
pip install anthropic requests
```

### 3. Configure MLX Whisper transcriber

The pipeline expects an MLX Whisper transcriber at:
```
/Users/chrisbazan/Documents/podcast-transcriber/
```

### 4. Set up cron job
```bash
crontab -e
# Add:
15 12 * * 1-5 /bin/bash ~/podcast-automation/run_pipeline.sh
```

## Configuration

Create a `.env` file with:
```bash
# Claude API
ANTHROPIC_API_KEY=your-key-here

# WordPress
WORDPRESS_URL=https://yoursite.com
WORDPRESS_USER=username
WORDPRESS_APP_PASSWORD=xxxx xxxx xxxx xxxx

# Email notifications
EMAIL_SENDER=your@email.com
EMAIL_PASSWORD=app-password
EMAIL_RECIPIENT=your@email.com
```

## Commands
```bash
# Run pipeline manually
python3 podcast_pipeline.py

# Check configuration
python3 podcast_pipeline.py --check

# View logs
tail -f ~/podcast-automation/logs/cron.log

# Check if pipeline is running
ps aux | grep python | grep podcast
```

## Output Example

Each episode generates a WordPress post with:
- 🎵 Self-hosted HTML5 audio player
- 📻 Hour-by-hour show breakdown
- 🌭 Hot Dog Friday status
- 🎸 Bob's Rock and Roll News summary
- 📰 News stories discussed
- 💬 Memorable quotes with timestamps
- 🎤 Phone caller summaries

## Cost

- **Claude API**: ~$0.05-0.15 per episode
- **Monthly total**: ~$2-4 for daily processing

## License

MIT

## Author

Chris Bazan - [bazancast.com](https://bazancast.com)
