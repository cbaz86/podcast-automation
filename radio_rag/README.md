# Radio Archive RAG Search System

A semantic search engine for your entire radio show back catalog. Search thousands of episodes by meaning, not just keywords — and play the audio at the exact timestamp where a topic was mentioned.

**Live demo:** [search.bazancast.com](https://search.bazancast.com)

> Part of the [Podcast Automation Pipeline](https://github.com/cbaz86/podcast-automation) — the pipeline handles today's episode, this handles every episode you've ever recorded.

---

## What It Does

Once you have hundreds or thousands of transcripts, finding anything becomes impossible. This system turns your entire archive into a searchable, playable database:

- Search **"hot dog friday"** → find every episode where hot dogs were discussed
- Search **"prince purple rain"** → get the exact moment Bob talked about it, with a player that jumps there
- Search **"dirty martins closing"** → semantic search finds it even if you don't remember the exact words
- Filter by **date range**, **speaker**, or **file type**

---

## Architecture

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   Mac Mini M1   │────▶│    ChromaDB     │     │    Chappie      │
│  (Search Host)  │     │  (Vector DB)    │     │  (Cloudflare    │
│                 │     │                 │     │   Tunnel)       │
│  - Streamlit    │     │  - 575K chunks  │     │                 │
│  - sentence-    │     │  - Embeddings   │     │  - Routes       │
│    transformers │     │  - Metadata     │     │    traffic via  │
│  - nginx        │     │                 │     │    Tailscale    │
│  - Cron ingest  │     │                 │     │                 │
└─────────────────┘     └─────────────────┘     └─────────────────┘
         │                                               │
         └───────────────────────────────────────────────┘
              search.bazancast.com (Cloudflare Tunnel)
```

---

## How It Works

1. **Ingest** — `ingest.py` reads your VTT, JSON, TXT, and MD files, chunks them into overlapping segments, converts them to vector embeddings using `sentence-transformers`, and stores everything in ChromaDB
2. **Search** — `app.py` takes your query, embeds it the same way, finds the most semantically similar chunks in the database, and returns results with speaker labels, timestamps, and match scores
3. **Play** — each result includes an HTML5 audio player that streams the MP3 from TrueNAS and seeks to the exact timestamp

---

## Supported File Types

| Format | Source | What Gets Indexed |
|--------|--------|-------------------|
| `.vtt` | MLX Whisper diarization | Speaker turns with timestamps |
| `.json` | Claude API analysis | Show summaries, food mentions, caller names, quotes |
| `.txt` | Query question files | Plain text content |
| `.md` | Notes and documentation | Markdown content |

---

## Tech Stack

| Component | Technology |
|-----------|------------|
| Vector database | ChromaDB (local, persistent) |
| Embeddings | sentence-transformers `all-MiniLM-L6-v2` |
| Web UI | Streamlit |
| Audio serving | nginx |
| Tunnel | Cloudflare + Tailscale |
| Service management | launchd (macOS) |

---

## Setup

### 1. Install dependencies

```bash
cd radio_rag
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Ingest your transcripts

```bash
# VTT transcripts
python ingest.py /path/to/your/transcripts

# JSON analysis files
python ingest.py /path/to/outputs --ext .json

# Text/markdown files
python ingest.py /path/to/notes --ext .txt .md

# Re-ingest everything (force overwrite)
python ingest.py /path/to/transcripts --force
```

Ingestion is **incremental** — running it again skips files already in the database. Safe to run daily.

### 3. Configure Streamlit

```bash
mkdir -p ~/.streamlit
cat > ~/.streamlit/config.toml << 'TOML'
[server]
headless = true
port = 8501
address = "0.0.0.0"
enableCORS = false
enableXsrfProtection = false
enableStaticServing = true

[browser]
gatherUsageStats = false
serverAddress = "your-domain.com"
serverPort = 443
TOML
```

### 4. Set up audio serving (optional)

Create symlinks so Streamlit can serve your MP3 files:

```bash
mkdir -p ~/radio_rag/static
ln -s /path/to/your/mp3s ~/radio_rag/static/raw_audio
```

### 5. Run the app

```bash
source venv/bin/activate
streamlit run app.py
```

Open **http://localhost:8501**

### 6. Run as a service (macOS)

```bash
cat > ~/Library/LaunchAgents/com.yourname.radio-search.plist << 'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.yourname.radio-search</string>
    <key>ProgramArguments</key>
    <array>
        <string>/Users/yourname/radio_rag/venv/bin/streamlit</string>
        <string>run</string>
        <string>/Users/yourname/radio_rag/app.py</string>
        <string>--server.port</string>
        <string>8501</string>
        <string>--server.address</string>
        <string>0.0.0.0</string>
        <string>--server.headless</string>
        <string>true</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
</dict>
</plist>
PLIST

launchctl load ~/Library/LaunchAgents/com.yourname.radio-search.plist
launchctl start com.yourname.radio-search
```

### 7. Daily auto-ingest (cron)

```bash
EDITOR=nano crontab -e
```

Add:
```
0 6 * * * cd /Users/yourname/radio_rag && source venv/bin/activate && python ingest.py /path/to/transcripts >> /Users/yourname/radio_rag/ingest.log 2>&1
0 6 * * * cd /Users/yourname/radio_rag && source venv/bin/activate && python ingest.py /path/to/outputs --ext .json >> /Users/yourname/radio_rag/ingest.log 2>&1
```

---

## Database Stats

| Metric | Value |
|--------|-------|
| Total chunks | 575,712 |
| VTT files | 977 |
| JSON analysis files | 61 |
| TXT/MD files | 143 |
| Database size | ~2.8 GB |
| Embedding model | all-MiniLM-L6-v2 |

---

## Troubleshooting

### App shows "No database found"
You haven't ingested any files yet. Run `python ingest.py /path/to/your/vtts` first.

### Ingestion is very slow
By default the embeddings run on CPU. If you have an NVIDIA GPU, change `device="cpu"` to `device="cuda"` in both `ingest.py` and `app.py`. On Apple Silicon (M1/M2/M3) CPU is the correct setting — it's still fast.

### Search returns no results
- Check that ingestion completed successfully (`Total chunks in database` should be > 0)
- Try a broader search term
- Switch from "Keyword" to "Semantic" search mode
- Remove any date or speaker filters

### White page / app won't load through Cloudflare
Streamlit uses WebSockets. Make sure:
1. WebSockets is enabled in Cloudflare dashboard → Network
2. `enableCORS = false` and `enableXsrfProtection = false` are set in `~/.streamlit/config.toml`
3. The `serverAddress` in config.toml matches your actual domain

### Raw HTML showing in search results (`<span class="time">...`)
The app is running an old cached version. Kill Streamlit and restart:
```bash
pkill -f streamlit
launchctl start com.yourname.radio-search
```

### Audio player shows but plays wrong episode
The filename matching confidence threshold wasn't met and fell back to a partial match. This shouldn't happen with the current threshold of 25. If it does, check that your MP3 filenames closely match your VTT filenames (same date format and show name).

### Audio player doesn't show on some results
This is expected — it means no MP3 was found with sufficient confidence for that transcript. Better no player than the wrong audio. Check that the MP3 exists in your audio directory with a similar filename to the VTT.

### Audio plays but doesn't seek to the right timestamp
The `#t=seconds` URL parameter requires the browser to support it. Most modern browsers do. If seeking doesn't work, try Chrome or Firefox.

### launchd service won't start — "Port 8501 not available"
Another Streamlit instance is already running. Kill it first:
```bash
pkill -f streamlit
sleep 3
launchctl start com.yourname.radio-search
```

### Cloudflare tunnel 502 Bad Gateway
Check that:
1. The Streamlit service is running: `launchctl list | grep radio`
2. It's listening on the right address: `lsof -i :8501`
3. Your cloudflared config points to the correct IP/port
4. If using Tailscale for cross-subnet routing, verify the Tailscale IP is reachable: `ping 100.x.x.x`

### ChromaDB errors during ingestion
If you see `sqlite3` or collection errors, the database may be corrupt. Back it up and recreate:
```bash
cp -r ~/radio_rag_db ~/radio_rag_db_backup
rm -rf ~/radio_rag_db
python ingest.py /path/to/transcripts
```

### "UNEXPECTED: embeddings.position_ids" warning during ingestion
This is harmless — ignore it. It's a model architecture mismatch warning that doesn't affect search quality.

### nginx not serving audio files
```bash
# Check nginx is running
lsof -i :8502

# Check config syntax
nginx -t -c /opt/homebrew/etc/nginx/nginx.conf

# Restart nginx
pkill -f nginx
/opt/homebrew/opt/nginx/bin/nginx -c /opt/homebrew/etc/nginx/nginx.conf
```

### TrueNAS SMB mount disconnected
If audio stops working or ingestion hangs, the SMB mount may have dropped. Remount:
```bash
# Check if mounted
df -h | grep truenas

# If not mounted, open Finder and reconnect to the network share
# or use: mount -t smbfs //guest@truenas.local/Myfiles /Volumes/Myfiles
```

---

## File Structure

```
radio_rag/
├── app.py              ← Streamlit search UI with audio player
├── ingest.py           ← Multi-format ingestion script
├── requirements.txt    ← Python dependencies
├── README.md           ← You are here
├── static/             ← Symlinks to MP3 directories
│   ├── raw_audio       → /Volumes/Myfiles/raw_audio
│   └── older_shows     → /Volumes/Myfiles/Older_Shows
├── streamlit.log       ← Service stdout log
└── streamlit_error.log ← Service stderr log

~/radio_rag_db/         ← ChromaDB vector database (auto-created, ~2.8GB)
```

---

## License

MIT

---

## Author

Chris Bazan — [bazancast.com](https://bazancast.com)
