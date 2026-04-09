#!/usr/bin/env python3
"""
Radio Transcript Ingestion Script
Supports: .vtt (diarized), .json (analysis), .txt, .md files
"""

import os
import re
import sys
import json
import argparse
from pathlib import Path

import chromadb
from chromadb.utils import embedding_functions
from tqdm import tqdm

CHROMA_PATH = os.path.expanduser("~/radio_rag_db")
COLLECTION  = "radio_transcripts"
EMBED_MODEL = "all-MiniLM-L6-v2"
CHUNK_TURNS = 6

def parse_vtt(filepath):
    text = filepath.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r'^WEBVTT.*?\n\n', '', text, flags=re.DOTALL)
    turns = []
    pattern = re.compile(
        r'(?:^[^\n]+\n)?(\d{2}:\d{2}:\d{2}[.,]\d{3})\s-->\s(\d{2}:\d{2}:\d{2}[.,]\d{3})[^\n]*\n([\s\S]*?)(?=\n\n|\Z)',
        re.MULTILINE
    )
    for m in pattern.finditer(text):
        start_raw, end_raw, cue_text = m.group(1), m.group(2), m.group(3).strip()
        if not cue_text:
            continue
        speaker = "UNKNOWN"
        sp_match = re.match(r'(?:<v\s+([^>]+)>|\[([^\]]+)\]|^([A-Z][^:]{0,30}):\s)', cue_text)
        if sp_match:
            speaker = next(g for g in sp_match.groups() if g is not None).strip()
            cue_text = re.sub(r'^(?:<v\s+[^>]+>|\[[^\]]+\]|[A-Z][^:]{0,30}:\s*)', '', cue_text).strip()
            cue_text = re.sub(r'</v>', '', cue_text).strip()
        turns.append({"speaker": speaker, "start": start_raw.replace(',', '.'), "end": end_raw.replace(',', '.'), "text": cue_text})
    return turns

def chunk_turns(turns, filename):
    chunks = []
    for i in range(0, len(turns), max(1, CHUNK_TURNS // 2)):
        window = turns[i : i + CHUNK_TURNS]
        if not window:
            break
        combined_text = " | ".join(f"[{t['speaker']}]: {t['text']}" for t in window)
        speakers = list(dict.fromkeys(t["speaker"] for t in window))
        chunks.append({"text": combined_text, "start": window[0]["start"], "end": window[-1]["end"],
                       "speakers": ", ".join(speakers), "filename": filename, "chunk_idx": i,
                       "file_type": "vtt", "audio_path": "", "title": "", "date": _extract_date(filename)})
    return chunks

def parse_json(filepath):
    try:
        data = json.loads(filepath.read_text(encoding="utf-8", errors="replace"))
    except Exception as e:
        print(f"  Could not parse {filepath.name}: {e}")
        return []
    chunks = []
    episode = data.get("episode", {})
    analysis = data.get("analysis", {})
    title = episode.get("title") or analysis.get("title", filepath.stem)
    date = analysis.get("date", _extract_date(filepath.name))
    audio_url = episode.get("audio_url", "")
    audio_path = data.get("audio_path", "")
    analysis_body = analysis.get("analysis", {})
    if isinstance(analysis_body, dict):
        sections = list(analysis_body.values())
    elif isinstance(analysis_body, str):
        sections = [analysis_body]
    else:
        sections = []
    for i, section_text in enumerate(sections):
        if not section_text or not section_text.strip():
            continue
        for j, chunk_text in enumerate(_split_text(section_text)):
            chunks.append({"text": f"[SHOW ANALYSIS] {title}\n\n{chunk_text}", "start": "", "end": "",
                           "speakers": "Matt, Bob", "filename": filepath.name, "chunk_idx": i * 100 + j,
                           "file_type": "json", "audio_path": audio_path or audio_url, "title": title, "date": date})
    return chunks

def parse_text(filepath):
    try:
        text = filepath.read_text(encoding="utf-8", errors="replace").strip()
    except Exception as e:
        print(f"  Could not read {filepath.name}: {e}")
        return []
    if not text:
        return []
    chunks = []
    for i, chunk_text in enumerate(_split_text(text)):
        chunks.append({"text": chunk_text, "start": "", "end": "", "speakers": "", "filename": filepath.name,
                       "chunk_idx": i, "file_type": filepath.suffix.lstrip('.'), "audio_path": "",
                       "title": filepath.stem.replace('_', ' ').replace('-', ' '), "date": _extract_date(filepath.name)})
    return chunks

def _split_text(text, chunk_size=1500, overlap=200):
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        if end < len(text):
            break_at = text.rfind('. ', start, end)
            if break_at > start + chunk_size // 2:
                end = break_at + 1
        chunks.append(text[start:end].strip())
        start = end - overlap
    return [c for c in chunks if c]

def get_collection():
    ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name=EMBED_MODEL, device="cpu")
    client = chromadb.PersistentClient(path=CHROMA_PATH)
    return client.get_or_create_collection(name=COLLECTION, embedding_function=ef, metadata={"hnsw:space": "cosine"})

def already_ingested(collection, filename):
    results = collection.get(where={"filename": filename}, limit=1, include=[])
    return len(results["ids"]) > 0

def _extract_date(filename):
    m = re.search(r'(\d{4}[-_]\d{2}[-_]\d{2})', filename)
    return m.group(1).replace('_', '-') if m else ""

def ingest_directory(directory, force=False, extensions=None):
    if extensions is None:
        extensions = [".vtt", ".json", ".txt", ".md"]
    all_files = []
    for ext in extensions:
        all_files.extend(sorted(Path(directory).rglob(f"*{ext}")))
    if not all_files:
        print(f"No supported files found in {directory}")
        sys.exit(1)
    print(f"Found {len(all_files)} files")
    collection = get_collection()
    skipped = ingested = errors = 0
    for filepath in tqdm(all_files, desc="Ingesting"):
        fname = filepath.name
        if not force and already_ingested(collection, fname):
            skipped += 1
            continue
        if force:
            try:
                collection.delete(where={"filename": fname})
            except Exception:
                pass
        ext = filepath.suffix.lower()
        if ext == ".vtt":
            chunks = chunk_turns(parse_vtt(filepath), fname)
        elif ext == ".json":
            chunks = parse_json(filepath)
        elif ext in (".txt", ".md"):
            chunks = parse_text(filepath)
        else:
            continue
        if not chunks:
            errors += 1
            continue
        ids = [f"{fname}::chunk{c['chunk_idx']}" for c in chunks]
        documents = [c["text"] for c in chunks]
        metadatas = [{"filename": c["filename"], "start": c.get("start", ""), "end": c.get("end", ""),
                      "speakers": c.get("speakers", ""), "date": c.get("date", _extract_date(fname)),
                      "date_int": int(c.get("date", _extract_date(fname)).replace("-", "")) if c.get("date", _extract_date(fname)) else 0,
                      "file_type": c.get("file_type", ext.lstrip(".")), "audio_path": c.get("audio_path", ""),
                      "title": c.get("title", "")} for c in chunks]
        for b in range(0, len(ids), 500):
            collection.upsert(ids=ids[b:b+500], documents=documents[b:b+500], metadatas=metadatas[b:b+500])
        ingested += 1
    print(f"\nDone -- {ingested} ingested, {skipped} skipped, {errors} errors")
    print(f"Total chunks: {collection.count():,}")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("directory")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--ext", nargs="+", default=[".vtt", ".json", ".txt", ".md"])
    args = ap.parse_args()
    ingest_directory(args.directory, force=args.force, extensions=args.ext)
