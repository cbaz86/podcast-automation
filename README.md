# Podcast Automation Pipeline

A fully automated system that downloads, transcribes, analyzes, and publishes daily podcast episodes — and makes the entire archive semantically searchable.

---

## Two Tools, One System

| Tool | What it does |
|------|-------------|
| `podcast_pipeline.py` | Handles today's episode — download, transcribe, analyze, publish |
| `radio_rag/` | Turns the entire back catalog into a searchable, playable archive |

---

## podcast_pipeline.py — Daily Automation

Every weekday at 12:15 PM, this pipeline automatically:

1. **Downloads** the latest episode from the RSS feed
2. **Transcribes** audio using GPU-accelerated MLX Whisper with speaker diarization (~45-60 min)
3. **Backs up** audio and transcripts to TrueNAS storage
4. **Uploads** audio to self-hosted WordPress server
5. **Analyzes** the transcript using Claude API with custom prompts for show segments
6. **Publishes** a formatted blog post with embedded audio player and emoji-formatted show notes
7. **Sends** email notification on completion

### Architecture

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

### Output Example

Each episode generates a WordPress post with:
- 🎵 Self-hosted HTML5 audio player
- 📻 Hour-by-hour show breakdown
- 🌭 Hot Dog Friday status
- 🎸 Bob's Rock and Roll News summary
- 📰 News stories discussed
- 💬 Memorable quotes with timestamps
- 🎤 Phone caller summaries

---

## radio_rag/ — Archive Search

Once you have thousands of episodes, how do you find anything in them?

`radio_rag` turns the entire back catalog into a searchable, playable database at [search.bazancast.com](https://search.bazancast.com).

### What it does

Search by meaning, not just keywords. Type "hot dog friday" or "prince purple rain" or "dirty martins" and it finds every episode where those topics were discussed — showing you the exact conversation with speaker labels and playing the audio at that exact timestamp.

### How it works

**`ingest.py`** — Builds the search index:
- Reads VTT transcript files, JSON analysis files, and TXT/MD files
- Breaks them into chunks
- Converts chunks into vector embeddings (mathematical representations of meaning)
- Stores everything in a local ChromaDB vector database

**`app.py`** — The search interface (Streamlit):
- Semantic search across thousands of episodes
- Results show exact transcript excerpt with speaker labels
- Embedded audio player jumps to the exact timestamp in the correct episode

### Setup

```bash
cd radio_rag
pip install -r requirements.txt
cp ../.env.example .env

# Ingest your transcript archive
python ingest.py

# Launch the search app
streamlit run app.py
```

---

## Full Tech Stack

| Tool | Purpose |
|------|---------|
| Python 3 | Main automation |
| MLX Whisper | GPU-accelerated speech-to-text (Apple Silicon) |
| Pyannote | Speaker diarization |
| Claude API | AI-powered transcript analysis |
| WordPress REST API | Automated publishing |
| TrueNAS | Network storage backup via SMB |
| Streamlit | Search web interface |
| ChromaDB | Local vector database |
| Cron | Scheduled execution |

---

## Hardware

| Machine | Role | Specs |
|---------|------|-------|
| Mac Mini M1 | Transcription & orchestration | M1, 8GB RAM |
| TrueNAS | Storage backup | 2.3TB ZFS pool |
| Chappie (HP ProDesk) | WordPress hosting | i5-10500T, 8GB RAM, 500GB external |

---

## File Structure

```
podcast-automation/
├── podcast_pipeline.py    # Main automation script
├── run_pipeline.sh        # Cron wrapper script
├── .env.example           # Environment variable template
├── .gitignore
├── radio_rag/             # Archive search system
│   ├── app.py             # Streamlit search interface
│   ├── ingest.py          # Transcript ingestion + vector embedding
│   └── requirements.txt
├── downloads/             # Downloaded MP3 files
├── transcripts/           # Transcription outputs (txt, json, srt, vtt)
├── outputs/               # Analysis JSON files
└── logs/                  # Cron execution logs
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

---

## Configuration

Create a `.env` file with:

```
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

---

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

# Ingest transcripts into RAG search
cd radio_rag && python ingest.py

# Launch search interface
cd radio_rag && streamlit run app.py
```

---

## Cost

- Claude API: ~$0.05-0.15 per episode
- Monthly total: ~$2-4 for daily processing

---

## License

MIT

---

## Author

Chris Bazan — [bazancast.com](https://bazancast.com)
Chris Bazan - [bazancast.com](https://bazancast.com)
