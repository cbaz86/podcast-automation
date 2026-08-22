#!/usr/bin/env python3
"""
Dudley & Bob archive filename parser + triage report.

Usage:
    python3 db_parse.py /mnt/podcasts/dudley_bob
    python3 db_parse.py /mnt/podcasts/dudley_bob --json shows.json
"""

import re
import sys
import json
import hashlib
import argparse
from pathlib import Path
from collections import defaultdict

# ── Files that are not Dudley & Bob 2014-2017 ────────────────────────────────
# Matched against the filename; these get routed out, not parsed.
EXCLUDE_PATTERNS = [
    (re.compile(r'^Matt_and_Bob_', re.I),  'matt_and_bob'),   # different show
    (re.compile(r'^DBM\s',          re.I), 'dbm_2021_22'),    # 2021-22 era
    (re.compile(r'^DBandM',         re.I), 'dbm_2021_22'),
    (re.compile(r'^ChewCast',       re.I), 'unknown'),
]

# ── Hand-corrections for genuinely broken filenames ──────────────────────────
# Keyed by exact filename. Value is the corrected date (YYYY-MM-DD) or None
# if the file has no recoverable date.
MANUAL_DATE_FIXES = {
    '2017-31-01 pt 1 Childhood Nightmare.mp3':      '2017-01-31',
    '216-10-04 pt 3 Reckless kelly.mp3':            '2016-10-04',
    '3-27-21017 pt 3 Alex\u2019s Apology.mp3':      '2017-03-27',
    "3-27-21017 pt 3 Alex's Apology.mp3":           '2017-03-27',
    '2016_-08-26 pt 2 80s Songs.mp3':               '2016-08-26',
    '2015 07-31 pt 3  J.R. Brow.mp3':               '2015-07-31',
    '2015-07-24-2015 pt 2 Weather Radio.mp3':       '2015-07-24',
    # Suspected typo: a 2017-04-04 Pt. 3 Towers.mp3 also exists.
    # Verify by listening before trusting this one.
    '2014-04-04 Pt. 3 Towers.mp3':                  '2017-04-04',
}

# ── Date patterns, tried in order ────────────────────────────────────────────
DATE_PATTERNS = [
    # YYYY-MM-DD / YYYY_MM_DD, allowing 1-2 digit month and day
    (re.compile(r'^(\d{4})[-_ ](\d{1,2})[-_](\d{1,2})'), 'ymd'),
    # MM-DD-YYYY / MM_DD_YYYY
    (re.compile(r'^(\d{1,2})[-_](\d{1,2})[-_](\d{4})'),  'mdy'),
]

# ── Part number ──────────────────────────────────────────────────────────────
# Handles: "pt 1", "pt1", "pt.1", "pt. 1", "Pt .3", "PT 1"
PART_RE = re.compile(r'\bp\s*t\s*\.?\s*(\d+)\b', re.I)


def classify(filename: str):
    """Return (bucket, reason) if the file should be excluded, else None."""
    for pattern, bucket in EXCLUDE_PATTERNS:
        if pattern.search(filename):
            return bucket
    return None


def parse_date(filename: str):
    """Extract YYYY-MM-DD. Returns (date, confidence) or (None, 'none')."""
    if filename in MANUAL_DATE_FIXES:
        return MANUAL_DATE_FIXES[filename], 'manual'

    for pattern, kind in DATE_PATTERNS:
        m = pattern.match(filename)
        if not m:
            continue
        if kind == 'ymd':
            year, month, day = m.group(1), m.group(2), m.group(3)
        else:
            month, day, year = m.group(1), m.group(2), m.group(3)

        y, mo, d = int(year), int(month), int(day)

        # Sanity: swap if month is out of range but day isn't
        if mo > 12 and d <= 12:
            mo, d = d, mo
            conf = 'swapped'
        else:
            conf = 'high'

        if not (1 <= mo <= 12 and 1 <= d <= 31 and 2000 <= y <= 2030):
            return None, 'invalid'

        return f"{y:04d}-{mo:02d}-{d:02d}", conf

    return None, 'none'


def parse_part(filename: str):
    """Extract part number, or None if the file has no part marker."""
    m = PART_RE.search(filename)
    return int(m.group(1)) if m else None


def parse_title(filename: str, date_raw_len: int):
    """Strip date and part marker, return the human-written segment title."""
    stem = Path(filename).stem

    # Remove leading date
    stem = re.sub(r'^\d{4}[-_ ]\d{1,2}[-_]\d{1,2}(-\d{4})?', '', stem)
    stem = re.sub(r'^\d{1,2}[-_]\d{1,2}[-_]\d{4}', '', stem)
    stem = re.sub(r'^\d{3,4}[-_]\d{1,2}[-_]\d{1,2}', '', stem)

    # Remove part marker (including an accidental duplicate)
    stem = PART_RE.sub('', stem, count=2)

    # Collapse whitespace and strip leading punctuation
    stem = re.sub(r'\s+', ' ', stem).strip(' -_.')
    return stem


def md5(path: Path, chunk=1 << 20):
    h = hashlib.md5()
    with path.open('rb') as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('root', help='directory containing the MP3s')
    ap.add_argument('--json', help='write parsed shows to this JSON file')
    ap.add_argument('--hash', action='store_true',
                    help='md5 files to confirm duplicates (slow)')
    args = ap.parse_args()

    root = Path(args.root)
    files = sorted(root.rglob('*.mp3'))
    print(f"Scanning {len(files)} files under {root}\n")

    shows = defaultdict(list)
    excluded = defaultdict(list)
    unparsed = []

    for path in files:
        name = path.name

        bucket = classify(name)
        if bucket:
            excluded[bucket].append(name)
            continue

        date, conf = parse_date(name)
        if not date:
            unparsed.append(name)
            continue

        part = parse_part(name)
        title = parse_title(name, 0)

        shows[date].append({
            'file': name,
            'path': str(path),
            'part': part,
            'title': title,
            'date_confidence': conf,
        })

    # Sort each day's parts; partless files go last
    for date in shows:
        shows[date].sort(key=lambda s: (s['part'] is None, s['part'] or 0))

    # ── Report ───────────────────────────────────────────────────────────────
    print(f"Parsed shows:      {len(shows)} days, "
          f"{sum(len(v) for v in shows.values())} files")
    if shows:
        print(f"Date range:        {min(shows)} to {max(shows)}")

    print("\nParts per day:")
    dist = defaultdict(int)
    for parts in shows.values():
        dist[len(parts)] += 1
    for n in sorted(dist):
        print(f"  {n} part(s): {dist[n]:4d} days")

    print("\nShows per year:")
    per_year = defaultdict(int)
    for date in shows:
        per_year[date[:4]] += 1
    for year in sorted(per_year):
        print(f"  {year}: {per_year[year]:4d} days")

    print("\nExcluded (not D&B 2014-2017):")
    for bucket, names in sorted(excluded.items()):
        print(f"  {bucket}: {len(names)}")
        for n in sorted(names)[:5]:
            print(f"      {n}")
        if len(names) > 5:
            print(f"      ... and {len(names) - 5} more")

    if unparsed:
        print(f"\nNo date found ({len(unparsed)}) - needs manual handling:")
        for n in unparsed:
            print(f"  {n}")

    fixed = [s for parts in shows.values() for s in parts
             if s['date_confidence'] in ('manual', 'swapped')]
    if fixed:
        print(f"\nDate corrected ({len(fixed)}) - verify these:")
        for s in fixed:
            print(f"  {s['file']}")

    # Missing-part gaps
    gaps = []
    for date, parts in sorted(shows.items()):
        nums = [p['part'] for p in parts if p['part']]
        if nums and set(nums) != set(range(1, max(nums) + 1)):
            missing = sorted(set(range(1, max(nums) + 1)) - set(nums))
            gaps.append((date, missing))
    if gaps:
        print(f"\nDays with missing parts ({len(gaps)}):")
        for date, missing in gaps[:20]:
            print(f"  {date}: missing pt {missing}")
        if len(gaps) > 20:
            print(f"  ... and {len(gaps) - 20} more")

    # Duplicate detection
    print("\nPossible duplicates (same date+part):")
    dupes = []
    for date, parts in sorted(shows.items()):
        seen = defaultdict(list)
        for s in parts:
            if s['part']:
                seen[s['part']].append(s)
        for part, group in seen.items():
            if len(group) > 1:
                dupes.append((date, part, group))
    for date, part, group in dupes:
        print(f"  {date} pt {part}:")
        for s in group:
            extra = ''
            if args.hash:
                extra = f"  [{md5(Path(s['path']))[:12]}]"
            print(f"      {s['file']}{extra}")
    if not dupes:
        print("  none")

    if args.json:
        out = {date: parts for date, parts in sorted(shows.items())}
        Path(args.json).write_text(json.dumps(out, indent=2))
        print(f"\nWrote {args.json}")


if __name__ == '__main__':
    main()
