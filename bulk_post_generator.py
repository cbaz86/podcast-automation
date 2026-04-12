#!/usr/bin/env python3
"""
Bulk Radio Show Post Generator
Analyzes VTT transcripts using Claude API and creates draft WordPress posts.
Posts are backdated to the actual show date and saved as drafts for review.

Usage:
    python bulk_post_generator.py --count 50
    python bulk_post_generator.py --count 10 --dry-run
    python bulk_post_generator.py --file specific_show.vtt
"""

import os
import re
import sys
import json
import time
import base64
import argparse
import subprocess
import requests
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

# ── Load credentials ──────────────────────────────────────────────────────────
load_dotenv(os.path.expanduser("~/podcast-automation/.env"))

ANTHROPIC_API_KEY   = os.getenv("ANTHROPIC_API_KEY")
WORDPRESS_URL       = os.getenv("WORDPRESS_URL", "https://bazancast.com")
WORDPRESS_USER      = os.getenv("WORDPRESS_USER")
WORDPRESS_APP_PASS  = os.getenv("WORDPRESS_APP_PASSWORD")
MODEL               = "claude-sonnet-4-20250514"

# ── Audio locations ───────────────────────────────────────────────────────────
AUDIO_DIRS = [
    "/Volumes/Myfiles/raw_audio",
    "/Volumes/Myfiles/Older_Shows/Mornings with Matt and Bob",
    "/Volumes/Myfiles/Older_Shows/Dudley and Bob",
    "/Volumes/Myfiles/Older_Shows/NA",
]

# ── Already posted dates (from WordPress) ─────────────────────────────────────
def get_posted_dates() -> set:
    """Fetch all published and draft post dates from WordPress."""
    try:
        dates = set()
        for status in ['publish', 'draft']:
            r = requests.get(
                f"{WORDPRESS_URL}/wp-json/wp/v2/posts",
                auth=(WORDPRESS_USER, WORDPRESS_APP_PASS),
                params={'status': status, 'per_page': 100},
                timeout=30
            )
            for p in r.json():
                dates.add(p['date'][:10])
        print(f"  Found {len(dates)} already posted/drafted dates")
        return dates
    except Exception as e:
        print(f"  Warning: Could not fetch posted dates: {e}")
        return set()

# ── VTT directories ───────────────────────────────────────────────────────────
VTT_DIRS = [
    "/Volumes/Myfiles/transcripts",
    "/Volumes/Myfiles/older show transcripts",
]


# ── Date extraction ───────────────────────────────────────────────────────────
def extract_date(filename: str) -> str | None:
    # YYYY-MM-DD
    m = re.search(r'(\d{4})-(\d{2})-(\d{2})', filename)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    # M-D-YY or MM-DD-YY
    m = re.search(r'(\d{1,2})-(\d{1,2})-(\d{2})(?!\d)', filename)
    if m:
        month, day, year = m.group(1), m.group(2), m.group(3)
        return f"20{year}-{month.zfill(2)}-{day.zfill(2)}"
    return None


def format_title(filename: str, date: str) -> str:
    """Generate a clean post title from filename."""
    stem = Path(filename).stem
    # Remove date patterns
    stem = re.sub(r'\d{4}-\d{2}-\d{2}_?', '', stem)
    stem = re.sub(r'\d{1,2}-\d{1,2}-\d{2,4}_?', '', stem)
    stem = stem.replace('Matt_and_Bob_', '').replace('Matt and Bob ', '')
    stem = stem.replace('_', ' ').strip(' -_')
    # Format date for title
    try:
        dt = datetime.strptime(date, "%Y-%m-%d")
        date_str = dt.strftime("%m-%d-%Y")
    except Exception:
        date_str = date
    if stem:
        return f"Matt & Bob {date_str} – {stem}"
    return f"Matt & Bob {date_str}"


# ── VTT reader ────────────────────────────────────────────────────────────────
def read_vtt(filepath: Path) -> str:
    """Read VTT file and return plain text with timestamps."""
    text = filepath.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r'^WEBVTT.*?\n\n', '', text, flags=re.DOTALL)
    lines = []
    pattern = re.compile(
        r'(\d{2}:\d{2}:\d{2}[.,]\d{3})\s-->\s\d{2}:\d{2}:\d{2}[.,]\d{3}[^\n]*\n([\s\S]*?)(?=\n\n|\Z)',
        re.MULTILINE
    )
    for m in pattern.finditer(text):
        ts = m.group(1)[:8]  # HH:MM:SS
        cue = m.group(2).strip()
        # Clean speaker tags
        cue = re.sub(r'<v\s+[^>]+>', '', cue)
        cue = re.sub(r'</v>', '', cue)
        cue = re.sub(r'\[SPEAKER_\d+\]', '', cue)
        cue = cue.strip()
        if cue:
            lines.append(f"[{ts}] {cue}")
    return "\n".join(lines)


# ── Claude API ────────────────────────────────────────────────────────────────
def analyze_section(section_text: str, section_num: int, show_title: str) -> str:
    """Send a section of transcript to Claude for analysis."""

    if section_num == 1:
        prompt = f"""I'm going to provide you with the first third of a radio show transcript from Austin Texas.
The three main hosts are Matt Bearden, Bob Fonseca, and Chuy.
Show: {show_title}

Please analyze this and answer the following. Use list format, not tables. Include timestamps where available.

-Is it a Hot Dog Friday Show?
-What food items/restaurants were talked about?
-Were there any news stories talked about during this portion?
-What was the "Click Click Boom" segment about? Please list any clickbait news the hosts mention.
-Were there any funny moments or memorable quotes during this portion?
-Were there any phone callers this portion? Who and what was the call about?
-Provide a 5 paragraph summary on Bob's Rock and Roll News segment.
-Did anyone get a rock and roll shoutout/salute?
-Provide a list of bands talked about during Bob's rock and roll news segment.
-Provide a 3 paragraph summary of this portion of the show - excluding any of Bob's Rock and Roll news.

Here is the transcript:

{section_text}"""

    elif section_num == 2:
        prompt = f"""I'm going to provide you with the second third of a radio show transcript from Austin Texas.
The three main hosts are Matt Bearden, Bob Fonseca, and Chuy.
Show: {show_title}

Please analyze this and answer the following. Use list format, not tables. Include timestamps where available.

-What food items/restaurants were talked about?
-Were there any news stories talked about during this portion?
-Were there any predictions made during this portion?
-Were there any interesting facts shared during this portion?
-Was there a Toxic Tuesday segment? If so, what was the topic and what was the hosts' take?
-Were there any phone callers this portion?
-Did the show have any hot dogs being eaten in the studio? If so, who made them and what was the recipe?
-Were there any funny or memorable quotes this portion?
-Were there any guests in the studio or special visitors?
-Were there any recurring jokes or gags?
-Was there an "ABC's of Me" segment? If so, what were the questions and answers?
-Was there a "This or That" segment? Who was being asked? What were the questions and answers?
-Please provide a 5 paragraph summary of this portion of the show.

Here is the transcript:

{section_text}"""

    else:
        prompt = f"""I'm going to provide you with the last third of a radio show transcript from Austin Texas.
The three main hosts are Matt Bearden, Bob Fonseca, and Chuy.
Show: {show_title}

Please analyze this and answer the following. Use list format, not tables. Include timestamps where available.

-Did the show have any hot dogs being eaten in the studio? If so, who made them and what was the recipe?
-Food or restaurants talked about during this portion?
-Any news stories talked about during this portion?
-Any interesting facts shared during this portion?
-Any memorable moments during this portion?
-Any guests on the show?
-Any callers this portion?
-Was there an "ABC's of Me" segment? If so, what were the questions and answers?
-Was there a "This or That" segment? Who was being asked? What were the questions and answers?
-Were there any predictions made during this portion?
-What were the "Facts of the Day" from their segment?
-What was the "Kick Out the Jams" segment about?
-Please provide a 5 paragraph summary of this portion of the show.

Here is the transcript:

{section_text}"""

    headers = {
        "x-api-key": ANTHROPIC_API_KEY,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    data = {
        "model": MODEL,
        "max_tokens": 8000,
        "messages": [{"role": "user", "content": prompt}],
    }

    for attempt in range(3):
        try:
            r = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers=headers,
                json=data,
                timeout=120
            )
            r.raise_for_status()
            result = r.json()
            return result["content"][0]["text"]
        except Exception as e:
            print(f"  API error (attempt {attempt+1}/3): {e}")
            if attempt < 2:
                time.sleep(10)
    return f"[Analysis failed for section {section_num}]"


# ── Format HTML post ──────────────────────────────────────────────────────────
def format_post_html(analysis1: str, analysis2: str, analysis3: str, audio_url: str = "") -> str:
    """Convert Claude's analysis into WordPress HTML matching your post style."""

    def md_to_html(text: str) -> str:
        """Convert basic markdown to HTML."""
        lines = text.split('\n')
        html_lines = []
        in_list = False
        for line in lines:
            line = line.strip()
            if not line:
                if in_list:
                    html_lines.append('</ul>')
                    in_list = False
                html_lines.append('')
                continue
            # Headers
            if line.startswith('### '):
                if in_list: html_lines.append('</ul>'); in_list = False
                html_lines.append(f'<h4>{line[4:]}</h4>')
            elif line.startswith('## '):
                if in_list: html_lines.append('</ul>'); in_list = False
                html_lines.append(f'<h3>{line[3:]}</h3>')
            elif line.startswith('# '):
                if in_list: html_lines.append('</ul>'); in_list = False
                html_lines.append(f'<h3>{line[2:]}</h3>')
            # List items
            elif line.startswith('- ') or line.startswith('* '):
                if not in_list:
                    html_lines.append('<ul>')
                    in_list = True
                content = line[2:]
                # Bold
                content = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', content)
                html_lines.append(f'<li>{content}</li>')
            elif re.match(r'^\d+\. ', line):
                if not in_list:
                    html_lines.append('<ul>')
                    in_list = True
                content = re.sub(r'^\d+\. ', '', line)
                content = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', content)
                html_lines.append(f'<li>{content}</li>')
            else:
                if in_list:
                    html_lines.append('</ul>')
                    in_list = False
                line = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', line)
                html_lines.append(f'<p>{line}</p>')

        if in_list:
            html_lines.append('</ul>')
        return '\n'.join(html_lines)

    audio_html = ""
    if audio_url:
        audio_html = f'[audio mp3="{audio_url}"][/audio] '

    html = f"""{audio_html}<h2>🎙️ First Hour Analysis 🎙️</h2>
{md_to_html(analysis1)}

<h2>⏰ Second Hour Analysis ⏰</h2>
{md_to_html(analysis2)}

<h2>🕐 Third Hour Analysis 🕐</h2>
{md_to_html(analysis3)}

<p><em>Audio is available when a matching MP3 file is found with high confidence. If no player appears, the episode audio hasn't been archived yet or the filename couldn't be reliably matched.</em></p>"""

    return html


# ── Audio matching ────────────────────────────────────────────────────────────
def normalize(s: str) -> str:
    return re.sub(r'[_\s]+', '', Path(s).stem.lower())


def find_mp3(vtt_filename: str) -> str | None:
    """Find matching MP3 file for a VTT filename."""
    norm_vtt = normalize(vtt_filename)
    best_path = None
    best_score = 0

    for d in AUDIO_DIRS:
        if not os.path.exists(d):
            continue
        for f in os.listdir(d):
            if not f.lower().endswith('.mp3'):
                continue
            norm_mp3 = normalize(f)
            score = len(os.path.commonprefix([norm_vtt[:40], norm_mp3[:40]]))
            if score > best_score and score >= 25:
                best_score = score
                best_path = os.path.join(d, f)

    return best_path


# ── WordPress API ─────────────────────────────────────────────────────────────
def wp_auth() -> tuple:
    return (WORDPRESS_USER, WORDPRESS_APP_PASS)


def upload_mp3_to_chappie(mp3_path: str) -> str | None:
    """Copy MP3 to chappie via SCP. Returns public URL."""
    import re as _re
    filename = Path(mp3_path).name
    safe_filename = _re.sub(r'[^\w\-.]', '_', filename).replace('__', '_')
    dest = f"chris@192.168.1.128:/mnt/podcasts/{safe_filename}"
    print(f"  Copying audio to chappie: {safe_filename}")
    try:
        result = subprocess.run(
            ["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=30", mp3_path, dest],
            capture_output=True, text=True, timeout=300
        )
        if result.returncode == 0:
            url = f"https://bazancast.com/podcasts/{safe_filename}"
            print(f"  ✅ Audio ready: {url}")
            return url
        else:
            print(f"  ⚠️ SCP failed: {result.stderr.strip()}")
            return None
    except Exception as e:
        print(f"  ⚠️ Audio copy failed: {e}")
        return None


def create_draft_post(title: str, content: str, date: str) -> dict | None:
    """Create a draft WordPress post backdated to show date."""
    try:
        # Format date for WordPress (ISO 8601)
        post_date = f"{date}T06:00:00"

        payload = {
            "title":        title,
            "content":      content,
            "status":       "draft",
            "date":         post_date,
            "date_gmt":     post_date,
            "categories":   [],
        }

        r = requests.post(
            f"{WORDPRESS_URL}/wp-json/wp/v2/posts",
            auth=wp_auth(),
            json=payload,
            timeout=60
        )
        r.raise_for_status()
        result = r.json()
        return result
    except Exception as e:
        print(f"  ❌ Failed to create post: {e}")
        return None


# ── Main ──────────────────────────────────────────────────────────────────────
def get_unposted_vtts(count: int) -> list[tuple[str, Path]]:
    """Get the most recent unposted VTT files."""
    posted = get_posted_dates()
    candidates = []
    for d in VTT_DIRS:
        if not os.path.exists(d):
            continue
        for f in os.listdir(d):
            if not f.endswith('.vtt'):
                continue
            if 'Matt_and_Bob' not in f and 'Matt and Bob' not in f:
                continue
            date = extract_date(f)
            if date and date not in posted:
                candidates.append((date, Path(d) / f))

    candidates.sort(key=lambda x: x[0], reverse=False)
    return candidates[:count]


def process_vtt(vtt_path: Path, date: str, dry_run: bool = False) -> bool:
    """Process a single VTT file into a WordPress draft post."""
    filename = vtt_path.name
    title = format_title(filename, date)

    print(f"\n{'='*60}")
    print(f"Processing: {filename}")
    print(f"Date: {date} | Title: {title}")

    # Read and split VTT by timestamp (1hr and 2hr marks)
    print("  Reading transcript...")
    transcript = read_vtt(vtt_path)
    if not transcript:
        print("  ❌ Empty transcript, skipping")
        return False

    lines = transcript.split('\n')

    # Split by HH:MM:SS timestamps if available, otherwise by thirds
    split1 = split2 = None
    has_hhmmss = any(re.match(r'\[\d{2}:\d{2}:\d{2}\]', l) for l in lines[:50])

    if has_hhmmss:
        for i, line in enumerate(lines):
            if split1 is None and re.match(r'\[01:\d{2}:\d{2}\]', line):
                split1 = i
            if split2 is None and re.match(r'\[02:\d{2}:\d{2}\]', line):
                split2 = i
                break

    # Fall back to thirds - but put Bob's Rock News in section 1
    # by finding it and ensuring split1 is after it
    if not split1 or not split2:
        third = max(1, len(lines) // 3)
        # Find Bob's Rock and Roll News segment
        rock_news_line = None
        for i, line in enumerate(lines):
            if any(phrase in line.lower() for phrase in [
                "rock and roll news", "i report the news", "last great reporter",
                "bob fonseca", "rock news"
            ]):
                rock_news_line = i
                break
        if rock_news_line and rock_news_line > third:
            # News starts after third mark - adjust split1 to be after it
            # Find end of rock news (roughly 20 min of content = ~200 lines)
            split1 = min(rock_news_line + 200, len(lines) * 2 // 3)
        else:
            split1 = third
        split2 = split1 + (len(lines) - split1) // 2

    section1 = '\n'.join(lines[:split1])
    section2 = '\n'.join(lines[split1:split2])
    section3 = '\n'.join(lines[split2:])
    print(f"  Split at lines {split1}/{split2} of {len(lines)} (timestamp-based)")

    if dry_run:
        print(f"  [DRY RUN] Would analyze {len(lines)} lines in 3 sections")
        print(f"  [DRY RUN] Would create draft: '{title}'")
        return True

    # Analyze each section
    print("  Analyzing section 1/3...")
    analysis1 = analyze_section(section1, 1, title)
    time.sleep(2)

    print("  Analyzing section 2/3...")
    analysis2 = analyze_section(section2, 2, title)
    time.sleep(2)

    print("  Analyzing section 3/3...")
    analysis3 = analyze_section(section3, 3, title)
    time.sleep(2)

    # Find and upload audio
    audio_url = ""
    mp3_path = find_mp3(filename)
    if mp3_path:
        uploaded_url = upload_mp3_to_chappie(mp3_path)
        if uploaded_url:
            audio_url = uploaded_url
    else:
        print("  ℹ️ No matching MP3 found")

    # Save JSON analysis file (gets picked up by RAG ingest cron)
    json_filename = Path(vtt_path).stem + "_analysis.json"
    json_path = os.path.expanduser(f"~/podcast-automation/outputs/{json_filename}")
    analysis_data = {
        "episode": {
            "title": title,
            "date": date,
        },
        "analysis": {
            "title": title,
            "date": date,
            "analysis": {
                "section_1": analysis1,
                "section_2": analysis2,
                "section_3": analysis3,
            }
        },
        "audio_path": mp3_path or "",
    }
    with open(json_path, 'w') as jf:
        json.dump(analysis_data, jf, indent=2)
    print(f"  ✅ JSON saved: {json_filename}")

    # Format HTML
    content = format_post_html(analysis1, analysis2, analysis3, audio_url)

    # Create draft post
    print("  Creating draft WordPress post...")
    post = create_draft_post(title, content, date)
    if post:
        post_id = post.get('id')
        edit_url = f"{WORDPRESS_URL}/wp-admin/post.php?post={post_id}&action=edit"
        print(f"  ✅ Draft created! Edit at: {edit_url}")
        return True

    return False


def main():
    ap = argparse.ArgumentParser(description="Bulk radio show post generator")
    ap.add_argument("--count",   type=int, default=50, help="Number of shows to process")
    ap.add_argument("--dry-run", action="store_true",  help="Preview without API calls")
    ap.add_argument("--file",    type=str, default=None, help="Process a specific VTT file")
    args = ap.parse_args()

    print("🎙️ Radio Show Bulk Post Generator")
    print(f"WordPress: {WORDPRESS_URL}")
    print(f"Model: {MODEL}")
    if args.dry_run:
        print("⚠️  DRY RUN MODE - no API calls or posts will be created")

    if args.file:
        vtt_path = Path(args.file)
        date = extract_date(vtt_path.name)
        if not date:
            print(f"Could not extract date from filename: {vtt_path.name}")
            sys.exit(1)
        process_vtt(vtt_path, date, dry_run=args.dry_run)
    else:
        vtts = get_unposted_vtts(args.count)
        print(f"\nFound {len(vtts)} unposted shows to process")

        success = 0
        for i, (date, vtt_path) in enumerate(vtts, 1):
            print(f"\n[{i}/{len(vtts)}]", end="")
            ok = process_vtt(vtt_path, date, dry_run=args.dry_run)
            if ok:
                success += 1
            # Rate limiting - be nice to the API
            if not args.dry_run and i < len(vtts):
                print("  Waiting 5 seconds before next show...")
                time.sleep(5)

        print(f"\n{'='*60}")
        print(f"✅ Done! {success}/{len(vtts)} posts created as drafts")
        print(f"Review your drafts at: {WORDPRESS_URL}/wp-admin/edit.php?post_status=draft&post_type=post")


if __name__ == "__main__":
    main()
