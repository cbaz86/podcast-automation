#!/usr/bin/env python3
"""
Dudley & Bob transcript analysis.

Analyzes ONE PART per API call (not character-split thirds) and returns
structured JSON. Run on the Mac Mini where the VTTs and .env live.

    # Discovery pass - find what bits actually recur (run on ~25 episodes first)
    python3 db_analyze.py --shows shows.json --date 2015-05-04 --discover

    # Production pass - locked bit vocabulary
    python3 db_analyze.py --shows shows.json --date 2015-05-04
    python3 db_analyze.py --shows shows.json --year 2015 --limit 10
"""

import os
import re
import json
import time
import argparse
import urllib.request
from pathlib import Path
from collections import Counter

# ── Config ───────────────────────────────────────────────────────────────────
VTT_DIR = Path(os.path.expanduser("~/db_vtt"))
OUT_DIR = Path(os.path.expanduser("~/podcast-automation/outputs/dudley_bob"))
MODEL = "claude-sonnet-4-5-20250929"
MAX_TOKENS = 8000

# ── Cast, 2014-2017 ──────────────────────────────────────────────────────────
# Closed set. Passing this beats asking the model to infer from scratch.
ROSTER = """- Dale Dudley — lead host. Speaks the most by a wide margin. Prone to
  rants, yelling, and long personal stories. Also called "Dudley."
- Bob Fonseca — co-host, Dale's partner of decades. Also called "The BobFather"
  or "Bobby." Often plays the calming counterweight to Dale.
- Matt Bearden — third chair, stand-up comedian. Also called "Fat Bearden."
- Daniel Gallo — producer. Also called "Literal Man." Left the show in 2020,
  so he is present throughout this era.
- Carissa Jade — associate producer. NOTE: transcription frequently
  mis-hears her name as "Chris", "Clarissa", or "Carrisa" — treat all of
  these as Carissa unless context clearly indicates otherwise.

Also present, increasingly so from 2016 onward: Chuy (Eric Alderete) and
CJ Morgan — both station staff who appear on-air regularly by late 2016.
Treat them as cast, not guests, when they speak."""

# ── Recurring bits observed in the archive's own filenames ───────────────────
KNOWN_BITS = """- Head to Head
- The Worst of Dudley and Bob (also "The Worst of DB and M")
- Pop Cop
- Animal Cavalcade
- Fast Food Fanatic
- Journalistic Integrity Bracket / Tournament
- Who Will Know It, Man
- People of the Neighborhood
- Friday Morning House Party
- Drone Corner
- Song of the Summer
- Trump Dump
- Click Bait
- God Squad (religion/faith segment, sometimes a shorter "mini God Squad")
- The Sideshow (the after-show podcast; hosts reference it constantly)
- Audience of One (listeners who paid to sit in studio)"""

# ── ASR name corrections, applied before the transcript is sent ──────────────
# Scoped to speaker-label positions and standalone name tokens so we don't
# rewrite unrelated text.
NAME_FIXES = [
    (re.compile(r'\bClarissa\b'),  'Carissa'),
    (re.compile(r'\bCarrisa\b'),   'Carissa'),
    (re.compile(r'\bCarisa\b'),    'Carissa'),
    (re.compile(r'\bGallow\b'),    'Gallo'),
    (re.compile(r'\bChewy\b'),     'Chuy'),
    (re.compile(r'\bBeardon\b'),   'Bearden'),
    (re.compile(r'\bBarden\b'),    'Bearden'),
    (re.compile(r'\bFonseka\b'),   'Fonseca'),
]

SYSTEM_PROMPT = """You are analyzing transcripts from "Dudley and Bob with Matt",
a morning radio show on 93.7 KLBJ-FM in Austin, Texas, during its 2014-2017 era.

The show is built on the hosts' daily lives, comedy, local Austin news, personal
stories, callers, in-studio comedians and musicians, and recurring bits. It is
not a news show — the appeal is the personalities and their dynamic.

CAST:
{roster}

NAMES: when the segment title or transcript names a person, use that spelling.
Austin guests are often local figures whose names resemble more famous people
(Louis Black co-founded the Austin Chronicle; Lewis Black is a stand-up
comedian - they are different people). Never "correct" a name toward the
better-known person. If you are unsure a name is right, put it in the
uncertain_names array instead of asserting it.

You return ONLY valid JSON. No preamble, no markdown fences, no commentary
before or after.

CRITICAL: inside JSON string values, never use double quotes. When quoting
something from the transcript, use single quotes instead. Unescaped double
quotes break the response. If a field has no content, use an empty array or null. Never
invent content that is not in the transcript."""

PROMPT_PRODUCTION = """This is ONE PART of the {date} show (part {part} of {total}).

The station titled this segment: "{segment_title}"
Use that as a strong hint about the main topic, but analyze what is actually
in the transcript.

{speaker_hint}

RECURRING BITS to watch for (only tag ones that actually appear):
{known_bits}

LISTENER INTERACTION matters on this show. Capture both phone callers and
people who text in. Texts are usually read aloud by a host and often kick off
a rant, an argument, or a whole segment - note what the text SET OFF, not just
what it said. Hosts may refer to texts as "the text line", "the texts", or
read them without saying where they came from; infer from context when a host
is reading listener input aloud. Repeat callers the hosts greet by name are
worth flagging as recurring.

Timestamps in the transcript are relative to THIS PART, not the whole show.
Report them exactly as they appear.

Return JSON with this exact shape:

{{
  "summary": "3-4 sentences on what happened in this part",
  "topics": ["short topic labels, 3-8 of them"],
  "speaker_map": {{"SPEAKER_00": "Dale Dudley", "SPEAKER_01": "Guest"}},
  "segments": [
    {{"timestamp": "00:12:34", "title": "short label", "description": "1-2 sentences"}}
  ],
  "recurring_bits": [
    {{"bit": "name from the list above", "timestamp": "00:12:34", "note": "what happened"}}
  ],
  "guests": [
    {{"name": "...", "type": "comedian|musician|expert|caller|other",
      "timestamp": "00:12:34", "note": "why they were on"}}
  ],
  "callers": [
    {{"name": "caller name, or 'unnamed'",
      "location": "city or area if given, else null",
      "timestamp": "00:12:34",
      "topic": "what they called about",
      "outcome": "what came of it - did it start an argument, launch a bit, get them hung up on, become a running joke?",
      "recurring": true/false - is this a known repeat caller the hosts recognize?}}
  ],
  "texters": [
    {{"timestamp": "00:12:34",
      "gist": "what the text said, in your own words",
      "read_by": "which host read it aloud",
      "outcome": "what the text set off - a rant, a segment, an argument, a correction"}}
  ],
  "music": [
    {{"artist": "...", "timestamp": "00:12:34", "note": "performed live / discussed"}}
  ],
  "austin_local": ["local places, events, news specific to Austin"],
  "notable_quotes": [
    {{"timestamp": "00:12:34", "speaker": "Dale Dudley", "text": "under 20 words"}}
  ],
  "promos_and_remotes": [
    {{"name": "...", "timestamp": "00:12:34",
      "kind": "sponsor_read|ticket_giveaway|remote_broadcast|station_promo"}}
  ],
  "uncertain_names": ["names you are not confident you transcribed correctly"],
  "content_flags": ["sensitive topics a human should review before publishing"]
}}

TRANSCRIPT:
{transcript}"""

PROMPT_DISCOVERY = """This is ONE PART of the {date} show (part {part} of {total}).
The station titled this segment: "{segment_title}"

{speaker_hint}

I am building a catalog of this show's RECURRING SEGMENTS AND BITS. Ignore
one-off conversation. I want the things that sound like they happen regularly:
named games, contests, running gags, scheduled features, catchphrase-driven bits.

Return JSON only:

{{
  "candidate_bits": [
    {{"name": "what they call it on air",
      "timestamp": "00:12:34",
      "description": "what the bit is",
      "confidence": "high|medium|low",
      "why": "what makes this seem recurring rather than one-off"}}
  ],
  "promos_and_remotes": [
    {{"name": "...", "timestamp": "00:12:34",
      "kind": "sponsor_read|ticket_giveaway|remote_broadcast|station_promo",
      "note": "..."}}
  ],
  "catchphrases": ["see the rule below - be strict"],
  "uncertain_names": ["names you are not confident you transcribed correctly"],
  "summary": "2 sentences on this part"
}}

CATCHPHRASE RULE - be strict. Include only phrases that function as show
shorthand: a name for something, a recurring tag, a call-and-response, a
station ID. Do NOT include common exclamations ("Christ Almighty", "for the
love of"), ordinary conversational filler ("hold on a minute"), or verbatim
transcript fragments. If you are unsure, leave it out. An empty array is a
better answer than a noisy one.

PROMOS ARE NOT BITS. Ticket giveaways, sponsor reads, remote broadcasts, and
one-off appearances belong in promos_and_remotes, not candidate_bits.
candidate_bits is for recurring editorial segments only.

TRANSCRIPT:
{transcript}"""


def read_vtt(path: Path) -> tuple[str, Counter]:
    """Return (transcript_with_timestamps, speaker_line_counts)."""
    raw = path.read_text(encoding="utf-8", errors="replace")
    raw = re.sub(r'^WEBVTT.*?\n\n', '', raw, flags=re.DOTALL)

    cue_re = re.compile(
        r'(\d{2}:\d{2}:\d{2})[.,]\d{3}\s-->\s[\d:.,]+[^\n]*\n([\s\S]*?)(?=\n\n|\Z)'
    )
    speakers = Counter()
    lines = []

    for m in cue_re.finditer(raw):
        ts, cue = m.group(1), m.group(2).strip()

        spk = None
        vm = re.search(r'<v\s+([^>]+)>', cue)
        bm = re.search(r'\[?(SPEAKER_\d+)\]?', cue)
        if vm:
            spk = vm.group(1).strip()
        elif bm:
            spk = bm.group(1)
        if spk:
            speakers[spk] += 1

        cue = re.sub(r'<v\s+[^>]+>|</v>|\[SPEAKER_\d+\]', '', cue).strip()
        if not cue:
            continue

        for pattern, repl in NAME_FIXES:
            cue = pattern.sub(repl, cue)

        lines.append(f"[{ts}] {spk + ': ' if spk else ''}{cue}")

    return "\n".join(lines), speakers


def speaker_hint(speakers: Counter) -> str:
    if not speakers:
        return "No speaker labels are present in this transcript."
    total = sum(speakers.values())
    ranked = speakers.most_common()

    major = [(s, c) for s, c in ranked if c / total >= 0.02]
    minor = [s for s, c in ranked if c / total < 0.02]

    lines = [f"  {s}: {c} lines ({100*c/total:.0f}%)" for s, c in major]
    note = ""
    if minor:
        note = (f"\n\nThese labels have under 2% of lines each and are likely "
                f"diarization fragments, brief interjections, or callers — do "
                f"not assign them cast names unless the transcript clearly "
                f'identifies them: {", ".join(minor)}')

    return (
        "SPEAKER LABEL STATISTICS for this part:\n" + "\n".join(lines) + note +
        f"\n\nDale Dudley speaks far more than anyone else on this show, so "
        f"{ranked[0][0]} is most likely Dale. Map the rest from context. Use "
        f'"Guest", "Caller", or "Unknown" when you cannot identify someone.'
    )


def call_claude(system: str, prompt: str, api_key: str) -> str:
    body = json.dumps({
        "model": MODEL,
        "max_tokens": MAX_TOKENS,
        "system": system,
        "messages": [{"role": "user", "content": prompt}],
    }).encode()

    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=body,
        headers={
            "content-type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=300) as r:
        result = json.loads(r.read().decode())
    return result["content"][0]["text"]


def extract_json(text: str) -> dict:
    """Strip fences and preamble, then parse."""
    text = text.strip()
    text = re.sub(r'^```(?:json)?\s*|\s*```$', '', text)
    start = text.find('{')
    end = text.rfind('}')
    if start == -1 or end == -1:
        raise ValueError(f"No JSON object found. Got: {text[:200]}")
    body = text[start:end + 1]

    try:
        return json.loads(body)
    except json.JSONDecodeError:
        # Known failure mode: speaker_map opens with { but closes with ].
        repaired = re.sub(r'("speaker_map"\s*:\s*\{[^}\]]*?)\n(\s*)\]',
                          r'\1\n\2}', body, flags=re.S)
        return json.loads(repaired)


def find_vtt(mp3_filename: str) -> Path | None:
    """Match a VTT by stem. Falls back to a normalized comparison."""
    stem = Path(mp3_filename).stem
    direct = VTT_DIR / f"{stem}.vtt"
    if direct.exists():
        return direct

    def norm(s):
        return re.sub(r'[^a-z0-9]', '', s.lower())

    target = norm(stem)
    for candidate in VTT_DIR.glob("*.vtt"):
        if norm(candidate.stem) == target:
            return candidate
    return None


def analyze_day(date: str, parts: list, api_key: str,
                discover: bool, dry_run: bool) -> dict | None:
    print(f"\n{'='*64}\n{date} — {len(parts)} part(s)")

    results = []
    for p in parts:
        vtt = find_vtt(p['file'])
        if not vtt:
            print(f"  pt {p['part']}: no VTT yet — skipping")
            continue

        transcript, speakers = read_vtt(vtt)
        if len(transcript) < 500:
            print(f"  pt {p['part']}: transcript too short — skipping")
            continue

        print(f"  pt {p['part']}: {p['title'][:45]!r} "
              f"({len(transcript):,} chars, {len(speakers)} speakers)")

        if dry_run:
            continue

        template = PROMPT_DISCOVERY if discover else PROMPT_PRODUCTION
        prompt = template.format(
            date=date,
            part=p['part'] or '?',
            total=len(parts),
            segment_title=p['title'] or '(untitled)',
            speaker_hint=speaker_hint(speakers),
            known_bits=KNOWN_BITS,
            transcript=transcript,
        )
        system = SYSTEM_PROMPT.format(roster=ROSTER)

        raw = None
        for attempt in (1, 2):
            try:
                raw = call_claude(system, prompt, api_key)
                data = extract_json(raw)
                data['_part'] = p['part']
                data['_file'] = p['file']
                data['_segment_title'] = p['title']
                results.append(data)
                n_bits = len(data.get('recurring_bits',
                                      data.get('candidate_bits', [])))
                print(f"      ok — {len(data.get('segments', []))} segments, "
                      f"{n_bits} bits")
                break
            except (json.JSONDecodeError, ValueError) as e:
                print(f"      attempt {attempt}: bad JSON ({e})")
                if attempt == 2 and raw:
                    OUT_DIR.mkdir(parents=True, exist_ok=True)
                    bad = OUT_DIR / f"failed_{Path(p['file']).stem}.txt"
                    bad.write_text(raw)
                    print(f"      saved raw response to {bad}")
                time.sleep(2)
            except Exception as e:
                print(f"      FAILED: {e}")
                break

        time.sleep(2)

    if not results:
        return None

    out = {"date": date, "parts": results,
           "mode": "discovery" if discover else "production"}

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    suffix = "_discovery" if discover else ""
    path = OUT_DIR / f"db_{date}{suffix}.json"
    path.write_text(json.dumps(out, indent=2))
    print(f"  wrote {path}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--shows', required=True, help='shows.json from db_parse.py')
    ap.add_argument('--date', help='single date, YYYY-MM-DD')
    ap.add_argument('--year', help='all days in a year')
    ap.add_argument('--month', help='all days in a month, YYYY-MM')
    ap.add_argument('--dates', help='comma-separated list of YYYY-MM-DD')
    ap.add_argument('--limit', type=int, help='cap number of days')
    ap.add_argument('--discover', action='store_true',
                    help='open-ended bit discovery instead of full analysis')
    ap.add_argument('--force', action='store_true',
                    help='re-analyze days that already have output')
    ap.add_argument('--dry-run', action='store_true',
                    help='show what would be analyzed, make no API calls')
    args = ap.parse_args()

    env = Path(os.path.expanduser("~/podcast-automation/.env"))
    if env.exists():
        for line in env.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip())

    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key and not args.dry_run:
        print("ANTHROPIC_API_KEY not set")
        return

    shows = json.loads(Path(args.shows).read_text())

    if args.date:
        dates = [args.date] if args.date in shows else []
        if not dates:
            print(f"{args.date} not found in {args.shows}")
            return
    elif args.month:
        dates = sorted(d for d in shows if d.startswith(args.month))
    elif args.dates:
        want = [d.strip() for d in args.dates.split(',') if d.strip()]
        dates = [d for d in want if d in shows]
        missing = [d for d in want if d not in shows]
        if missing:
            print(f"not in shows.json: {', '.join(missing)}")
    elif args.year:
        dates = sorted(d for d in shows if d.startswith(args.year))
    else:
        dates = sorted(shows)

    if args.limit:
        dates = dates[:args.limit]

    print(f"{len(dates)} day(s) to process"
          f"{' [DRY RUN]' if args.dry_run else ''}"
          f"{' [DISCOVERY]' if args.discover else ''}")

    done = skipped = 0
    for date in dates:
        suffix = "_discovery" if args.discover else ""
        existing = OUT_DIR / f"db_{date}{suffix}.json"
        if existing.exists() and not args.force:
            skipped += 1
            continue
        try:
            if analyze_day(date, shows[date], api_key,
                           args.discover, args.dry_run):
                done += 1
        except Exception as e:
            print(f"  DAY FAILED {date}: {e}")
    if skipped:
        print(f"\nskipped {skipped} day(s) already analyzed (--force to redo)")

    print(f"\n{done}/{len(dates)} days analyzed")


if __name__ == '__main__':
    main()
