#!/usr/bin/env python3
"""
Batch WhisperX Transcription Script
- Recursively finds MP3s in nested subfolders
- Transcribes with WhisperX large-v2
- Speaker diarization via pyannote (auto-detect speaker count)
- Outputs .txt, .srt, and .vtt per file
- Skips already-processed files (resume-safe)
"""

import os
import sys
import argparse
import time
import traceback
from pathlib import Path

import torch
import whisperx

MODEL_SIZE    = "large-v2"
LANGUAGE      = None
BATCH_SIZE    = 16
COMPUTE_TYPE  = "float16"
DEVICE        = "cuda" if torch.cuda.is_available() else "cpu"
MIN_SPEAKERS  = None
MAX_SPEAKERS  = None


def format_timestamp(seconds, fmt="srt"):
    assert seconds >= 0
    ms = int(round((seconds % 1) * 1000))
    s  = int(seconds) % 60
    m  = (int(seconds) // 60) % 60
    h  = int(seconds) // 3600
    sep = "," if fmt == "srt" else "."
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def segments_to_txt(segments):
    lines = []
    for seg in segments:
        speaker = seg.get("speaker", "SPEAKER_??")
        text    = seg.get("text", "").strip()
        start   = format_timestamp(seg["start"], "vtt")
        lines.append(f"[{start}] {speaker}: {text}")
    return "\n".join(lines)


def segments_to_srt(segments):
    lines = []
    for i, seg in enumerate(segments, 1):
        speaker = seg.get("speaker", "SPEAKER_??")
        text    = seg.get("text", "").strip()
        start   = format_timestamp(seg["start"], "srt")
        end     = format_timestamp(seg["end"],   "srt")
        lines.append(f"{i}\n{start} --> {end}\n{speaker}: {text}\n")
    return "\n".join(lines)


def segments_to_vtt(segments):
    lines = ["WEBVTT", ""]
    for seg in segments:
        speaker = seg.get("speaker", "SPEAKER_??")
        text    = seg.get("text", "").strip()
        start   = format_timestamp(seg["start"], "vtt")
        end     = format_timestamp(seg["end"],   "vtt")
        lines.append(f"{start} --> {end}")
        lines.append(f"{speaker}: {text}")
        lines.append("")
    return "\n".join(lines)


def find_mp3s(root):
    return sorted(root.rglob("*.mp3")) + sorted(root.rglob("*.MP3"))


def output_paths(mp3, input_root, output_root):
    relative = mp3.relative_to(input_root)
    # NOTE: do not use with_suffix() here. Many filenames contain periods
    # inside the title ("Pt. 3  Tequila!.mp3"), and with_suffix() strips
    # everything after the LAST period, truncating the name and causing
    # parts 1/2/3 of the same day to overwrite each other.
    stem     = relative.name[:-len(mp3.suffix)] if mp3.suffix else relative.name
    base     = output_root / relative.parent / stem
    base.parent.mkdir(parents=True, exist_ok=True)
    return (Path(str(base) + ".txt"),
            Path(str(base) + ".srt"),
            Path(str(base) + ".vtt"))




def already_done(txt, srt, vtt):
    return txt.exists() and srt.exists() and vtt.exists()


def transcribe_file(mp3, models, hf_token):
    audio = whisperx.load_audio(str(mp3))

    # Transcribe — handle both dict and Segment object return types
    raw = models["asr"].transcribe(audio, batch_size=BATCH_SIZE)

    # Normalize to list of dicts regardless of version
    if isinstance(raw, list):
        segments = []
        for s in raw:
            if hasattr(s, '__dict__'):
                seg = dict(s.__dict__)
            elif hasattr(s, 'start'):
                seg = {"start": s.start, "end": s.end, "text": s.text}
            else:
                seg = s
            segments.append(seg)
        language = LANGUAGE or "en"
    else:
        segments = raw.get("segments", [])
        language = raw.get("language", LANGUAGE or "en")

    print(f"    Detected language: {language}")

    # Align
    align_model, align_meta = whisperx.load_align_model(
        language_code=language, device=DEVICE
    )
    result = whisperx.align(
        segments, align_model, align_meta, audio, DEVICE,
        return_char_alignments=False
    )

    # Diarize
    diarize_model = whisperx.DiarizationPipeline(
        use_auth_token=hf_token, device=DEVICE
    )
    diarize_segments = diarize_model(
        audio, min_speakers=MIN_SPEAKERS, max_speakers=MAX_SPEAKERS
    )
    result = whisperx.assign_word_speakers(diarize_segments, result)
    del diarize_model, align_model
    import gc; gc.collect(); torch.cuda.empty_cache()
    return result["segments"]


def main():
    parser = argparse.ArgumentParser(description="Batch WhisperX transcription with diarization")
    parser.add_argument("input_dir",    type=Path, help="Root folder containing MP3s")
    parser.add_argument("--output-dir", type=Path, default=None,
                        help="Where to write transcripts (default: alongside MP3s)")
    args = parser.parse_args()

    input_root  = args.input_dir.resolve()
    output_root = (args.output_dir or input_root).resolve()

    if not input_root.is_dir():
        print(f"ERROR: {input_root} is not a directory.")
        sys.exit(1)

    hf_token = os.environ.get("HUGGINGFACE_TOKEN", "")
    if not hf_token:
        print("ERROR: Set your Hugging Face token first:")
        print("  export HUGGINGFACE_TOKEN=hf_yourtoken")
        sys.exit(1)

    if DEVICE == "cpu":
        print("WARNING: CUDA not available — running on CPU (very slow).")
    else:
        print(f"Using GPU: {torch.cuda.get_device_name(0)}")

    mp3s = find_mp3s(input_root)
    if not mp3s:
        print(f"No MP3 files found under {input_root}")
        sys.exit(0)
    print(f"\nFound {len(mp3s)} MP3 file(s) under {input_root}\n")

    print(f"Loading WhisperX model: {MODEL_SIZE} on {DEVICE} ...")
    asr_model = whisperx.load_model(MODEL_SIZE, DEVICE, compute_type=COMPUTE_TYPE, language=LANGUAGE)
    models = {"asr": asr_model}
    print("Model loaded.\n")

    done = skipped = failed = 0
    for i, mp3 in enumerate(mp3s, 1):
        txt, srt, vtt = output_paths(mp3, input_root, output_root)

        print(f"[{i}/{len(mp3s)}] {mp3.relative_to(input_root)}")

        if already_done(txt, srt, vtt):
            print("    Already transcribed — skipping.\n")
            skipped += 1
            continue

        t0 = time.time()
        try:
            segments = transcribe_file(mp3, models, hf_token)
            txt.write_text(segments_to_txt(segments), encoding="utf-8")
            srt.write_text(segments_to_srt(segments), encoding="utf-8")
            vtt.write_text(segments_to_vtt(segments), encoding="utf-8")
            elapsed = time.time() - t0
            print(f"    Done in {elapsed:.1f}s — {len(segments)} segments")
            print(f"    → {txt.name}, {srt.name}, {vtt.name}\n")
            done += 1
        except Exception as e:
            print(f"    ERROR: {e}")
            traceback.print_exc()
            txt.with_suffix(".error.txt").write_text(
                f"Failed: {mp3}\n\n{traceback.format_exc()}", encoding="utf-8"
            )
            failed += 1
            print()

    print("=" * 60)
    print(f"Complete: {done} transcribed, {skipped} skipped, {failed} failed")


if __name__ == "__main__":
    main()
