"""
Radio Transcript Search — Streamlit UI
Run with:  streamlit run app.py
"""

import os
import re
from pathlib import Path
from datetime import date

import chromadb
from chromadb.utils import embedding_functions
import streamlit as st

# ── Config ────────────────────────────────────────────────────────────────────
CHROMA_PATH = os.path.expanduser("~/radio_rag_db")
COLLECTION  = "radio_transcripts"
EMBED_MODEL = "all-MiniLM-L6-v2"

# ── Page setup ─────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Radio Archive Search",
    page_icon="📻",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Custom CSS ─────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600&family=IBM+Plex+Sans:wght@300;400;600&display=swap');

html, body, [class*="css"] {
    font-family: 'IBM Plex Sans', sans-serif;
    background-color: #0e0e0e;
    color: #e8e3d9;
}

/* Header */
.rag-header {
    border-bottom: 2px solid #ff6b35;
    padding-bottom: 0.6rem;
    margin-bottom: 1.5rem;
}
.rag-header h1 {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 2rem;
    color: #ff6b35;
    letter-spacing: -1px;
    margin: 0;
}
.rag-header p {
    color: #888;
    font-size: 0.85rem;
    margin: 0.2rem 0 0;
}

/* Result cards */
.result-card {
    background: #161616;
    border: 1px solid #2a2a2a;
    border-left: 4px solid #ff6b35;
    border-radius: 4px;
    padding: 1rem 1.2rem;
    margin-bottom: 1rem;
    transition: border-color 0.2s;
}
.result-card:hover { border-left-color: #ffaa00; }

.result-meta {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.72rem;
    color: #888;
    margin-bottom: 0.5rem;
    display: flex;
    gap: 1.2rem;
    flex-wrap: wrap;
}
.result-meta span { white-space: nowrap; }
.result-meta .file  { color: #ffaa00; }
.result-meta .score { color: #4ecdc4; }
.result-meta .time  { color: #a8a8a8; }

.result-text {
    max-height: 300px;
    overflow-y: auto;
    font-size: 0.92rem;
    line-height: 1.65;
    color: #d4cfc5;
}
.result-text mark {
    background: #ff6b3533;
    color: #ffcc88;
    border-radius: 2px;
    padding: 0 2px;
}

/* Speaker tag */
.speaker-tag {
    display: inline-block;
    background: #222;
    border: 1px solid #333;
    border-radius: 3px;
    padding: 1px 6px;
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.7rem;
    color: #4ecdc4;
    margin-right: 4px;
    white-space: nowrap;
}

/* Stats bar */
.stats-bar {
    background: #111;
    border: 1px solid #222;
    border-radius: 4px;
    padding: 0.5rem 1rem;
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.78rem;
    color: #666;
    margin-bottom: 1.2rem;
}
.stats-bar b { color: #ff6b35; }

/* Streamlit overrides */
.stTextInput > div > div > input {
    background: #161616 !important;
    border: 1px solid #333 !important;
    border-radius: 4px !important;
    color: #e8e3d9 !important;
    font-family: 'IBM Plex Mono', monospace !important;
    font-size: 1rem !important;
    padding: 0.6rem 0.8rem !important;
}
.stTextInput > div > div > input:focus {
    border-color: #ff6b35 !important;
    box-shadow: 0 0 0 2px #ff6b3520 !important;
}
.stSlider > div { color: #888 !important; }
section[data-testid="stSidebar"] {
    background: #0a0a0a !important;
    border-right: 1px solid #1e1e1e;
}
.stSelectbox label, .stSlider label, .stCheckbox label,
.stDateInput label, .stMultiSelect label {
    color: #888 !important;
    font-size: 0.8rem !important;
    text-transform: uppercase;
    letter-spacing: 0.05em;
}
button[kind="primary"] {
    background: #ff6b35 !important;
    border: none !important;
    font-family: 'IBM Plex Mono', monospace !important;
}
div[data-testid="stExpander"] {
    background: #0f0f0f;
    border: 1px solid #1e1e1e;
    border-radius: 4px;
}
</style>
""", unsafe_allow_html=True)


# ── ChromaDB connection (cached) ───────────────────────────────────────────────
@st.cache_resource(show_spinner="Loading search index…")
def load_collection():
    ef = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name=EMBED_MODEL,
        device="cpu",
    )
    client = chromadb.PersistentClient(path=CHROMA_PATH)
    try:
        col = client.get_collection(name=COLLECTION, embedding_function=ef)
        return col
    except Exception:
        return None


# ── Helpers ───────────────────────────────────────────────────────────────────
def highlight(text: str, query: str) -> str:
    """Bold-highlight query keywords in result text."""
    words = re.findall(r'\w+', query)
    for w in words:
        text = re.sub(rf'\b({re.escape(w)})\b', r'<mark>\1</mark>', text, flags=re.IGNORECASE)
    return text


def format_turn(raw_text: str, query: str) -> str:
    """Render [SPEAKER]: text segments nicely."""
    out = []
    for part in raw_text.split(" | "):
        m = re.match(r'^\[(.+?)\]:\s*(.*)', part, re.DOTALL)
        if m:
            speaker, utterance = m.group(1), m.group(2)
            utterance = highlight(utterance, query)
            out.append(f'<span class="speaker-tag">{speaker}</span> {utterance}')
        else:
            out.append(highlight(part, query))
    return "<br>".join(out)


def vtt_timestamp_to_seconds(ts: str) -> int:
    """Convert HH:MM:SS.mmm to seconds."""
    try:
        parts = ts.replace(',', '.').split(':')
        h, m, s = int(parts[0]), int(parts[1]), float(parts[2])
        return int(h * 3600 + m * 60 + s)
    except Exception:
        return 0

@st.cache_data
def build_audio_index():
    """Build a mapping of base names to MP3 URLs."""
    import os
    audio_dirs = [
        "/Volumes/Myfiles/raw_audio",
        "/Volumes/Myfiles/Older_Shows/Mornings with Matt and Bob",
        "/Volumes/Myfiles/Older_Shows/Dudley and Bob",
    ]
    index = {}
    for d in audio_dirs:
        if not os.path.exists(d):
            continue
        folder = os.path.basename(d)
        parent = "raw_audio" if "raw_audio" in d else "older_shows/" + folder
        for f in os.listdir(d):
            if f.lower().endswith(".mp3"):
                base = os.path.splitext(f)[0].lower()
                index[base] = f"/app/static/raw_audio/{f}" if "raw_audio" in d else f"/app/static/older_shows/{folder}/{f}"
    return index

def normalize(s: str) -> str:
    """Normalize filename for matching — lowercase, replace spaces/underscores with nothing."""
    return re.sub(r'[_\s]+', '', os.path.splitext(s)[0].lower())

def find_audio_url(filename: str, audio_index: dict) -> str:
    """Match a VTT/JSON filename to an MP3 URL."""
    base = os.path.splitext(filename)[0].lower()
    norm_base = normalize(filename)

    # Direct match
    if base in audio_index:
        return audio_index[base]

    # Normalized match - handles spaces vs underscores
    for key, url in audio_index.items():
        if normalize(key) == norm_base:
            return url

    # Partial match on normalized strings - high threshold to avoid wrong matches
    best = ""
    best_len = 0
    for key, url in audio_index.items():
        norm_key = normalize(key)
        common = len(os.path.commonprefix([norm_base[:40], norm_key[:40]]))
        if common > best_len and common >= 25:
            best_len = common
            best = url
    return best


# ── UI ────────────────────────────────────────────────────────────────────────
st.markdown("""
<div class="rag-header">
  <h1>📻 RADIO ARCHIVE</h1>
  <p>Semantic search across your diarized transcripts</p>
</div>
""", unsafe_allow_html=True)

collection = load_collection()

if collection is None:
    st.error("⚠️ No database found. Run `python ingest.py /path/to/your/vtts` first.")
    st.stop()

total_chunks = collection.count()

# ── Sidebar ────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### 🔧 Search Options")

    n_results = st.slider("Results to show", 3, 100, 10)

    search_mode = st.selectbox(
        "Search mode",
        ["Semantic (meaning)", "Keyword (exact match)", "Both"],
        index=0,
    )

    st.markdown("---")
    st.markdown("### 📅 Filter by Date")
    use_date_filter = st.checkbox("Filter by date range")
    date_from, date_to = None, None
    if use_date_filter:
        date_from = st.date_input("From", value=date(2020, 1, 1))
        date_to   = st.date_input("To",   value=date.today())

    st.markdown("---")
    st.markdown("### 🎙️ Filter by Speaker")
    speaker_filter = st.text_input("Speaker name contains…", placeholder="e.g. SPEAKER_00")

    st.markdown("---")
    st.markdown(f"<div style='color:#444;font-size:0.75rem;font-family:monospace'>"
                f"DB: {CHROMA_PATH}<br>"
                f"Chunks: <b style='color:#ff6b35'>{total_chunks:,}</b><br>"
                f"Model: {EMBED_MODEL}</div>", unsafe_allow_html=True)

# ── Search bar ─────────────────────────────────────────────────────────────────
query = st.text_input(
    "",
    placeholder="Search transcripts… e.g. 'federal reserve interest rates' or 'climate policy'",
    label_visibility="collapsed",
)

# ── Run search ─────────────────────────────────────────────────────────────────
if query.strip():
    where_clause = {}

    if use_date_filter and date_from and date_to:
        # Convert to YYYYMMDD integer for ChromaDB comparison
        date_from_int = int(str(date_from).replace("-", ""))
        date_to_int   = int(str(date_to).replace("-", ""))
        where_clause["$and"] = [
            {"date_int": {"$gte": date_from_int}},
            {"date_int": {"$lte": date_to_int}},
        ]

    if speaker_filter.strip():
        where_clause["speakers"] = {"$contains": speaker_filter.strip()}

    # Remove empty where clause
    wc = where_clause if where_clause else None

    fetch = min(n_results * 3, 100) if search_mode != "Semantic (meaning)" else n_results

    try:
        results = collection.query(
            query_texts=[query],
            n_results=min(fetch, total_chunks),
            where=wc,
            include=["documents", "metadatas", "distances"],
        )
    except Exception as e:
        st.error(f"Search error: {e}")
        st.stop()

    docs      = results["documents"][0]
    metas     = results["metadatas"][0]
    distances = results["distances"][0]

    # Keyword post-filter if needed
    if search_mode in ("Keyword (exact match)", "Both"):
        keywords = re.findall(r'\w+', query.lower())
        filtered = [
            (d, m, dist) for d, m, dist in zip(docs, metas, distances)
            if all(kw in d.lower() for kw in keywords)
        ]
        if search_mode == "Keyword (exact match)":
            docs, metas, distances = zip(*filtered) if filtered else ([], [], [])
        else:
            # Boost keyword matches by re-sorting
            semantic = list(zip(docs, metas, distances))
            kw_set   = set(id(x[0]) for x in filtered)
            reranked = sorted(semantic, key=lambda x: (0 if id(x[0]) in kw_set else 1, x[2]))
            docs, metas, distances = zip(*reranked) if reranked else ([], [], [])

    docs      = list(docs)[:n_results]
    metas     = list(metas)[:n_results]
    distances = list(distances)[:n_results]

    audio_index = build_audio_index()
    if not docs:
        st.info("No results found. Try different keywords or broaden your date range.")
    else:
        # Stats bar
        st.markdown(
            f'<div class="stats-bar">'
            f'<b>{len(docs)}</b> results for <b>"{query}"</b> '
            f'— mode: {search_mode}'
            f'</div>',
            unsafe_allow_html=True
        )

        for doc, meta, dist in zip(docs, metas, distances):
            similarity = round((1 - dist) * 100, 1)
            fname      = meta.get("filename", "unknown")
            start_ts   = meta.get("start", "")
            end_ts     = meta.get("end", "")
            speakers   = meta.get("speakers", "")
            file_date  = meta.get("date", "")

            body = format_turn(doc, query)
            audio_url = find_audio_url(fname, audio_index)
            audio_path = meta.get("audio_path", "")
            if not audio_url and audio_path:
                import os as _os
                mp3_name = _os.path.basename(audio_path)
                audio_url = f"/app/static/raw_audio/{mp3_name}"
            start_secs = vtt_timestamp_to_seconds(start_ts) if start_ts else 0
            audio_src = f"{audio_url}#t={start_secs}" if audio_url and start_secs else audio_url

            meta_parts = [f'<span class="file">📄 {fname}</span>']
            if file_date:
                meta_parts.append(f'<span>📅 {file_date}</span>')
            if start_ts:
                meta_parts.append(f'<span class="time">⏱ {start_ts} → {end_ts}</span>')
            if speakers:
                meta_parts.append(f'<span>🎙 {speakers}</span>')
            meta_parts.append(f'<span class="score">▲ {similarity}% match</span>')
            meta_html = ' '.join(meta_parts)

            audio_html = ""
            if audio_url:
                audio_html = f'<audio controls preload="none" style="width:100%;margin-top:8px;" src="{audio_src}">Your browser does not support audio.</audio>'

            card_html = (
                '<div class="result-card">'
                '<div class="result-meta">' + meta_html + '</div>'
                '<div class="result-text" style="max-height:250px;overflow-y:auto;">' + body + '</div>'
                + audio_html +
                '</div>'
            )
            st.markdown(card_html, unsafe_allow_html=True)

else:
    # Empty state
    st.markdown("""
    <div style="text-align:center;padding:4rem 0;color:#333;">
      <div style="font-size:3rem">📻</div>
      <div style="font-family:'IBM Plex Mono',monospace;font-size:1rem;margin-top:1rem;">
        Enter a search query above
      </div>
      <div style="font-size:0.8rem;margin-top:0.5rem;color:#2a2a2a;">
        Semantic · Keyword · Speaker-filtered · Date-ranged
      </div>
    </div>
    """, unsafe_allow_html=True)
