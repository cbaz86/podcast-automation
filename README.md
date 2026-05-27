# Podcast Automation Pipeline

Automated recording, transcription, and publishing pipeline for the **Mornings with Matt and Bob** radio show on 93.7 KLBJ FM, Austin TX.

Published to: [bazancast.com](https://bazancast.com)

---

## How It Works

```
5:58 AM  ──▶ Record KLBJ-FM stream (ffmpeg, 5 hrs) ──▶ saved as backup MP3
                                                                │
11:00 AM ──▶ Check Omny RSS ──▶ Download MP3 ──▶ Transcribe ──▶ Analyze ──▶ Post ──▶ Email
                                                  (~45 min)    (Claude)  (WordPress) (confirmation)
```

1. **Records** the live KLBJ-FM stream every weekday at 5:58 AM as a backup
2. **Checks RSS feed** for today's Omny upload starting at 11:00 AM
3. **Downloads** the MP3 automatically
4. **Transcribes** using MLX Whisper with Pyannote speaker diarization (~45 min on Mac Mini M1)
5. **Analyzes** transcript with Claude API using custom prompts for show segments
6. **Posts to WordPress** automatically
7. **Sends email** confirmation with link to the published post

---

## Architecture

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   Mac Mini M1   │────▶│    TrueNAS      │     │    Chappie      │
│  192.168.1.69   │     │  192.168.1.78   │     │  192.168.1.128  │
│                 │────▶│                 │     │                 │
│  - MLX Whisper  │     │  - raw_audio/   │     │  - WordPress    │
│  - Claude API   │     │  - transcripts/ │     │  - Audio files  │
│  - ffmpeg       │     │                 │     │                 │
│  - Cron jobs    │     │                 │     │                 │
└─────────────────┘     └─────────────────┘     └─────────────────┘
         │                                               │
         └───────────────────────────────────────────────┘
                            SCP Upload
```

---

## Post Output

Each published episode includes:

- 🎵 Self-hosted HTML5 audio player
- 📻 Hour-by-hour show breakdown
- 🌭 Hot Dog Friday status
- 🎸 Bob's Rock and Roll News summary
- 📰 News stories discussed
- 💬 Memorable quotes with timestamps
- 🎤 Phone caller summaries

---

## Cron Schedule

```
TRANSFORMERS_OFFLINE=1
HF_DATASETS_OFFLINE=1

# Stream recorder — records 5 hrs of KLBJ-FM starting at 5:58 AM
58 5 * * 1-5 /bin/bash ~/podcast-automation/record_klbj_stream.sh

# Pipeline — checks Omny RSS, retries every 15 min until episode is found
0,15,30,45 11 * * 1-5 /bin/bash ~/podcast-automation/run_pipeline.sh
0,15 12 * * 1-5 /bin/bash ~/podcast-automation/run_pipeline.sh
0 16 * * 1-5 /bin/bash ~/podcast-automation/run_pipeline.sh

# RAG ingestion — indexes new transcripts into search database
30 13 * * * cd /Users/chrisbazan/radio_rag && source venv/bin/activate && python ingest.py "/Volumes/Myfiles/transcripts" >> /Users/chrisbazan/radio_rag/ingest.log 2>&1
45 13 * * * cd /Users/chrisbazan/radio_rag && source venv/bin/activate && python ingest.py ~/podcast-automation/outputs --ext .json >> /Users/chrisbazan/radio_rag/ingest.log 2>&1
00 14 * * * cd /Users/chrisbazan/radio_rag && source venv/bin/activate && python ingest.py "/Users/chrisbazan/Documents/podcast-transcriber/transcripts/vtt" >> /Users/chrisbazan/radio_rag/ingest.log 2>&1

# TrueNAS backup
0 2 * * * rsync -az -e "ssh -i /Users/chrisbazan/.ssh/truenas_backup" /Users/chrisbazan/radio_rag /Volumes/Myfiles/
```

---

## Stream Recording Backup

`record_klbj_stream.sh` records the KLBJ-FM live stream directly via ffmpeg every weekday morning, completely independent of the main pipeline. If Omny is late or never uploads, the recording is there as a fallback.

- **Stream URL:** `https://playerservices.streamtheworld.com/api/livestream-redirect/KLBJFM.mp3`
- **Output:** `~/podcast-automation/stream_recordings/klbj_stream_YYYY-MM-DD.mp3`
- **Log:** `~/podcast-automation/logs/stream_recorder.log`
- **Size:** ~275 MB per recording at 128kbps

If you need to manually run the pipeline against a stream recording:

```bash
python3 podcast_pipeline.py --stream-file \
  ~/podcast-automation/stream_recordings/klbj_stream_YYYY-MM-DD.mp3
```

---

## Project Structure

```
podcast-automation/
├── podcast_pipeline.py        # Main automation script
├── run_pipeline.sh            # Cron wrapper script
├── record_klbj_stream.sh      # KLBJ-FM live stream recorder
├── transcribe_mlx.py          # MLX Whisper transcription script
├── bulk_post_generator.py     # Batch post generator for back catalog
├── morningx_post.py           # Show-specific post formatter
├── fix_audio.py               # Audio repair utility
├── .env.example               # Environment variable template
├── .gitignore
├── radio_rag/                 # Archive search system
│   ├── app.py                 # Streamlit search interface
│   ├── ingest.py              # Transcript ingestion + vector embedding
│   └── requirements.txt
├── downloads/                 # Downloaded MP3s from Omny
├── stream_recordings/         # Recorded KLBJ-FM stream files
├── transcripts/               # Transcription outputs (txt, json, srt, vtt)
├── outputs/                   # Claude analysis JSON files
└── logs/                      # Cron execution logs
```

---

## Setup

### 1. Clone and configure

```bash
git clone https://github.com/cbaz86/podcast-automation.git
cd podcast-automation
cp .env.example .env
# Edit .env with your credentials
```

### 2. Install dependencies

```bash
pip install anthropic requests
brew install ffmpeg
```

### 3. Configure MLX Whisper transcriber

The pipeline expects the MLX Whisper transcriber at:

```
/Users/chrisbazan/Documents/podcast-transcriber/
```

### 4. Set up cron jobs

```bash
(crontab -l; cat <<'EOF'
TRANSFORMERS_OFFLINE=1
HF_DATASETS_OFFLINE=1
58 5 * * 1-5 /bin/bash ~/podcast-automation/record_klbj_stream.sh
0,15,30,45 11 * * 1-5 /bin/bash ~/podcast-automation/run_pipeline.sh
0,15 12 * * 1-5 /bin/bash ~/podcast-automation/run_pipeline.sh
0 16 * * 1-5 /bin/bash ~/podcast-automation/run_pipeline.sh
EOF
) | crontab -
```

---

## Configuration

```env
ANTHROPIC_API_KEY=your-key-here
WORDPRESS_URL=https://bazancast.com
WORDPRESS_USER=username
WORDPRESS_APP_PASSWORD=xxxx xxxx xxxx xxxx
EMAIL_SENDER=your@gmail.com
EMAIL_PASSWORD=app-password
EMAIL_RECIPIENT=your@gmail.com
HF_TOKEN=your-huggingface-token
```

---

## Commands

```bash
# Run pipeline manually
python3 podcast_pipeline.py

# Check configuration
python3 podcast_pipeline.py --check

# Run against a stream recording instead of Omny
python3 podcast_pipeline.py --stream-file ~/podcast-automation/stream_recordings/klbj_stream_YYYY-MM-DD.mp3

# View pipeline log
tail -f ~/podcast-automation/logs/cron.log

# View stream recorder log
tail -f ~/podcast-automation/logs/stream_recorder.log

# Check today's stream recording
ls -lh ~/podcast-automation/stream_recordings/

# Check if pipeline is running
ps aux | grep python | grep podcast

# Ingest transcripts into RAG search
cd radio_rag && python ingest.py

# Launch search interface
cd radio_rag && streamlit run app.py
```

---

## Tech Stack

| Tool | Purpose |
|------|---------|
| Python 3 | Main automation |
| MLX Whisper | GPU-accelerated speech-to-text (Apple Silicon) |
| Pyannote | Speaker diarization |
| ffmpeg | Live stream recording |
| Claude API | AI-powered transcript analysis |
| WordPress REST API | Automated publishing |
| TrueNAS | Network storage backup |
| Streamlit | Search web interface |
| ChromaDB | Local vector database |
| Cron | Scheduled execution |

## Hardware

| Machine | Role | Specs |
|---------|------|-------|
| Mac Mini M1 (192.168.1.69) | Transcription & orchestration | M1, 8GB RAM |
| TrueNAS (192.168.1.78) | Storage backup | 2.3TB ZFS pool |
| Chappie (192.168.1.128) | WordPress + audio hosting | i5-10500T, 8GB RAM, 500GB external HDD |

---

## Cost

- Claude API: ~$0.50 per episode
- Monthly total: ~$10 for daily weekday processing

---

## License

MIT

## Author

Chris Bazan — [bazancast.com](https://bazancast.com)
