#!/usr/bin/env python3
"""
United States of Analog — Bulk Post Generator (v2 — SEO pass)
Analyzes VTT transcripts using Claude API and creates draft WordPress posts
on chrisbazan.com. Each VTT file becomes one post.

v2 changes (SEO improvements, NEW POSTS ONLY — does not touch existing drafts):
    1. Categories: posts now get a real WordPress category (was: none / Uncategorized)
       Picked from a fixed list by Claude during the final-section analysis call.
    2. SEO title: a dedicated 4th Claude API call generates a topics-first,
       date-last SEO title, separate from the raw YouTube title (which is kept
       in the post body for reference but no longer used as the WP post title).
    3. VideoObject schema: a JSON-LD block is added to the post content so
       Google can treat the page as video content (key moments / video rich
       results). Built from title, upload date, YouTube video ID (looked up
       from usofanalog_urls.json), and duration (read from the source MP3
       via ffprobe).

VTT folder structure (flat):
    ~/usofanalog_vtt/
        20230606_2023 Audio-Technica SOUND BURGER - Where's the Beef?.vtt
        20230610_DIY - I Built a Jazz Kissa Vinyl Bar at Home.vtt
        ...

Usage:
    python usofanalog_bulk_post_generator_v2.py --count 10
    python usofanalog_bulk_post_generator_v2.py --count 5 --dry-run
    python usofanalog_bulk_post_generator_v2.py --file "20230606_2023 Audio-Technica SOUND BURGER - Where's the Beef?.vtt"
    python usofanalog_bulk_post_generator_v2.py --test-wp
"""

import os
import re
import sys
import json
import time
import argparse
import subprocess
import requests
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

# ── Load credentials ──────────────────────────────────────────────────────────
load_dotenv(os.path.expanduser("~/podcast-automation/.env"))

ANTHROPIC_API_KEY  = os.getenv("ANTHROPIC_API_KEY")
WORDPRESS_URL      = os.getenv("WORDPRESS_URL", "https://chrisbazan.com")
WORDPRESS_USER     = os.getenv("WORDPRESS_USER")
WORDPRESS_APP_PASS = os.getenv("WORDPRESS_APP_PASSWORD")
MODEL              = "claude-sonnet-4-20250514"

# ── Paths ─────────────────────────────────────────────────────────────────────
VTT_DIR   = Path(os.path.expanduser("~/usofanalog_vtt"))
MP3_DIR   = Path(os.path.expanduser("~/usofanalog"))
URLS_JSON = Path(os.path.expanduser("~/usofanalog_urls.json"))

# ── Fixed category taxonomy ───────────────────────────────────────────────────
# Claude picks exactly one of these per video. Keeping this list fixed (rather
# than free-form) avoids near-duplicate categories piling up across 200+ posts,
# which would dilute the category-archive-page SEO value.
CATEGORIES = [
    "Turntables",
    "Amps & Receivers",
    "Speakers",
    "Headphones",
    "DACs & Streaming",
    "Vinyl & Records",
    "Audiophile Culture & Opinion",
    "Other Gear",
]


# ── Filename parser ───────────────────────────────────────────────────────────
def parse_filename(filename: str) -> tuple[str, str]:
    """
    Extract date and title from filename like:
    '20230606_2023 Audio-Technica SOUND BURGER - Where's the Beef?.vtt'
    Returns (date_str 'YYYY-MM-DD', title)
    """
    stem = Path(filename).stem
    m = re.match(r'^(\d{8})_(.+)$', stem)
    if not m:
        return "", stem
    raw_date = m.group(1)
    title = m.group(2).strip()
    try:
        dt = datetime.strptime(raw_date, "%Y%m%d")
        date_str = dt.strftime("%Y-%m-%d")
    except ValueError:
        date_str = ""
    return date_str, title


# ── VTT reader ────────────────────────────────────────────────────────────────
def read_vtt(filepath: Path) -> str:
    """Read a VTT file and return plain timestamped text."""
    text = filepath.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r'^WEBVTT.*?\n\n', '', text, flags=re.DOTALL)
    lines = []
    pattern = re.compile(
        r'(\d{2}:\d{2}:\d{2}[.,]\d{3})\s-->\s\d{2}:\d{2}:\d{2}[.,]\d{3}[^\n]*\n([\s\S]*?)(?=\n\n|\Z)',
        re.MULTILINE
    )
    for m in pattern.finditer(text):
        ts = m.group(1)[:8]
        cue = m.group(2).strip()
        cue = re.sub(r'<v\s+[^>]+>', '', cue)
        cue = re.sub(r'</v>', '', cue)
        cue = re.sub(r'\[SPEAKER_\d+\]', '', cue)
        cue = cue.strip()
        if cue:
            lines.append(f"[{ts}] {cue}")
    return "\n".join(lines)


# ── Claude API ────────────────────────────────────────────────────────────────
def analyze_section(section_text: str, section_num: int, video_title: str) -> str:
    """Send a section of transcript to Claude for analysis."""

    if section_num == 1:
        prompt = f"""I'm going to give you the first portion of a transcript from a YouTube video by United States of Analog, an audiophile and hi-fi gear channel. The host reviews turntables, amplifiers, DACs, speakers, headphones, phono preamps, and discusses vinyl records, analog audio, and audiophile culture.

Video title: {video_title}

Please analyze this portion and answer the following. Use list format, not tables. Include timestamps where relevant.
IMPORTANT: Only include a heading and its content if there is actually something to report. Skip items entirely if nothing relevant occurred — do not write "No X" or "None".

- What is this video about? Summarize the topic and what the host is covering.
- What gear, products, or brands are discussed? List each with any key details mentioned (price, specs, verdict).
- What are the host's main opinions or takes so far?
- Were there any strong recommendations or warnings to viewers?
- Were there any notable comparisons between products?
- Any interesting vinyl records, albums, or music discussed?
- Were there any funny moments, strong opinions, or memorable quotes?
- Provide a 3-paragraph summary of this portion.

Here is the transcript:

{section_text}"""

    elif section_num == 2:
        prompt = f"""I'm going to give you the middle portion of a transcript from a YouTube video by United States of Analog, an audiophile and hi-fi gear channel.

Video title: {video_title}

Please analyze this portion and answer the following. Use list format, not tables. Include timestamps where relevant.
IMPORTANT: Only include a heading and its content if there is actually something to report. Skip items entirely if nothing relevant occurred — do not write "No X" or "None".

- What gear, products, or brands are discussed in this portion?
- What are the host's key findings, verdicts, or opinions?
- Were there any listening tests or sound quality observations described?
- Were there any price/value assessments?
- Any comparisons to other gear mentioned?
- Any vinyl records, albums, or music discussed?
- Any audiophile tips, advice, or how-to content?
- Any memorable quotes or strong takes?
- Provide a 3-paragraph summary of this portion.

Here is the transcript:

{section_text}"""

    else:
        category_list = ", ".join(CATEGORIES)
        prompt = f"""I'm going to give you the final portion of a transcript from a YouTube video by United States of Analog, an audiophile and hi-fi gear channel.

Video title: {video_title}

Please analyze this portion and answer the following. Use list format, not tables. Include timestamps where relevant.
IMPORTANT: Only include a heading and its content if there is actually something to report. Skip items entirely if nothing relevant occurred — do not write "No X" or "None".

- What gear, products, or brands are discussed in this final portion?
- What is the host's final verdict or conclusion?
- Were there any final recommendations — buy, skip, or consider?
- Any final tips, caveats, or advice for viewers?
- How did the video wrap up?
- Any memorable closing quotes or strong final opinions?
- Provide a 3-paragraph summary of this final portion.

Finally, on its own last line, output exactly one line in this format (no extra text):
CATEGORY: <one of: {category_list}>
Pick whichever single category best matches the main subject of this video overall.

Here is the transcript:

{section_text}"""

    headers = {
        "x-api-key": ANTHROPIC_API_KEY,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    data = {
        "model": MODEL,
        "max_tokens": 4000,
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
            return r.json()["content"][0]["text"]
        except Exception as e:
            print(f"  API error (attempt {attempt+1}/3): {e}")
            if attempt < 2:
                time.sleep(10)
    return f"[Analysis failed for section {section_num}]"


# ── Category extraction ───────────────────────────────────────────────────────
def extract_category(analysis3_text: str) -> tuple[str, str]:
    """
    Pull the 'CATEGORY: X' line out of the section-3 analysis and return
    (category, cleaned_analysis_text_with_line_removed).
    Falls back to 'Other Gear' if parsing fails for any reason.
    """
    match = re.search(r'^CATEGORY:\s*(.+?)\s*$', analysis3_text, re.MULTILINE)
    category = "Other Gear"
    if match:
        candidate = match.group(1).strip()
        # Only accept exact matches against our fixed list (case-insensitive)
        for c in CATEGORIES:
            if c.lower() == candidate.lower():
                category = c
                break
        cleaned = re.sub(r'^CATEGORY:.*$', '', analysis3_text, flags=re.MULTILINE).strip()
    else:
        cleaned = analysis3_text
    return category, cleaned


# ── SEO title generation ──────────────────────────────────────────────────────
def generate_seo_title(analysis1: str, analysis2: str, analysis3: str,
                        raw_title: str, date_str: str) -> str:
    """
    Dedicated Claude call to produce a topics-first, date-last SEO title.
    Falls back to the raw YouTube title if anything goes wrong.
    """
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        display_date = dt.strftime("%B %Y")
    except Exception:
        display_date = ""

    prompt = f"""You are writing an SEO-optimized blog post title for a hi-fi/audiophile gear review site.

Original YouTube video title (clickbait style, NOT to be reused as-is): "{raw_title}"

Here is a summary of what the video actually covers (early, mid, and final sections):

EARLY: {analysis1[:800]}

MID: {analysis2[:800]}

FINAL: {analysis3[:800]}

Write ONE SEO-optimized title for the blog post version of this video. Requirements:
- Lead with the concrete subject: specific gear name/brand/model, or the specific topic, NOT a vague teaser
- Put any date reference LAST in the title, not first (only include a date/month if it's genuinely relevant, e.g. "2026 buyer's guide")
- No clickbait phrasing, no excessive punctuation or ALL CAPS, no question-bait
- Should read naturally as a real article title a person would search for or click on from Google
- Keep it under 65 characters if at all possible (for search result display), but prioritize clarity and accuracy over hitting that limit exactly
- Output ONLY the title text, nothing else — no quotes, no preamble, no explanation

Context: this post was published around {display_date}."""

    headers = {
        "x-api-key": ANTHROPIC_API_KEY,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    data = {
        "model": MODEL,
        "max_tokens": 200,
        "messages": [{"role": "user", "content": prompt}],
    }

    for attempt in range(3):
        try:
            r = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers=headers,
                json=data,
                timeout=60
            )
            r.raise_for_status()
            title = r.json()["content"][0]["text"].strip()
            # Strip stray quotes Claude sometimes wraps titles in
            title = title.strip('"\'')
            if title:
                return title
        except Exception as e:
            print(f"  SEO title API error (attempt {attempt+1}/3): {e}")
            if attempt < 2:
                time.sleep(10)

    print("  ⚠️  SEO title generation failed, falling back to raw YouTube title")
    return raw_title


# ── Video metadata (for schema) ───────────────────────────────────────────────
_URL_LOOKUP_CACHE = None

def _load_url_lookup() -> dict:
    global _URL_LOOKUP_CACHE
    if _URL_LOOKUP_CACHE is None:
        if URLS_JSON.exists():
            with open(URLS_JSON, "r", encoding="utf-8") as f:
                _URL_LOOKUP_CACHE = json.load(f)
        else:
            print(f"  ⚠️  {URLS_JSON} not found — schema will omit embedUrl")
            _URL_LOOKUP_CACHE = {}
    return _URL_LOOKUP_CACHE


def get_youtube_id(raw_title: str) -> str | None:
    """Look up the YouTube video ID for this episode by exact raw title match."""
    lookup = _load_url_lookup()
    url = lookup.get(raw_title)
    if not url:
        return None
    m = re.search(r'(?:v=|youtu\.be/)([A-Za-z0-9_-]{6,})', url)
    return m.group(1) if m else None


def get_audio_duration_iso8601(mp3_filename_stem: str) -> str | None:
    """
    Use ffprobe to get the duration of the matching MP3 and return it as an
    ISO 8601 duration string (e.g. 'PT23M41S') for schema.org's duration field.
    """
    mp3_path = MP3_DIR / f"{mp3_filename_stem}.mp3"
    if not mp3_path.exists():
        return None
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(mp3_path)],
            capture_output=True, text=True, timeout=30
        )
        seconds = float(result.stdout.strip())
        minutes = int(seconds // 60)
        secs = int(seconds % 60)
        return f"PT{minutes}M{secs}S"
    except Exception:
        return None


def build_video_schema(seo_title: str, raw_title: str, date_str: str,
                        mp3_filename_stem: str) -> str:
    """
    Build a JSON-LD VideoObject schema block as an HTML <script> tag string.
    Falls back to omitting fields that can't be resolved rather than failing.
    """
    video_id = get_youtube_id(raw_title)
    duration = get_audio_duration_iso8601(mp3_filename_stem)

    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        upload_date = dt.strftime("%Y-%m-%dT09:00:00-05:00")
    except Exception:
        upload_date = None

    schema = {
        "@context": "https://schema.org",
        "@type": "VideoObject",
        "name": seo_title,
        "description": f"United States of Analog — {raw_title}",
    }
    if upload_date:
        schema["uploadDate"] = upload_date
    if video_id:
        schema["embedUrl"] = f"https://www.youtube.com/embed/{video_id}"
        schema["thumbnailUrl"] = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
        schema["contentUrl"] = f"https://www.youtube.com/watch?v={video_id}"
    if duration:
        schema["duration"] = duration

    json_ld = json.dumps(schema, indent=2)
    return f'<script type="application/ld+json">\n{json_ld}\n</script>'


# ── Cleanup ───────────────────────────────────────────────────────────────────
def clean_analysis(text: str) -> str:
    """Strip 'No X' lines that slip through despite prompt instructions."""
    lines = text.split('\n')
    cleaned = []
    skip_patterns = re.compile(
        r'^\s*[-*]\s*(no |none |there were no |there was no |nothing |n/a)',
        re.IGNORECASE
    )
    for line in lines:
        if skip_patterns.match(line):
            continue
        cleaned.append(line)
    # Remove headings left empty after stripping
    result = []
    for i, line in enumerate(cleaned):
        stripped = line.strip()
        if stripped.startswith('#'):
            next_content = ''
            for j in range(i + 1, len(cleaned)):
                if cleaned[j].strip():
                    next_content = cleaned[j].strip()
                    break
            if not next_content or next_content.startswith('#'):
                continue
        result.append(line)
    return '\n'.join(result)


# ── HTML formatter ────────────────────────────────────────────────────────────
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
        if line.startswith('### '):
            if in_list: html_lines.append('</ul>'); in_list = False
            html_lines.append(f'<h4>{line[4:]}</h4>')
        elif line.startswith('## '):
            if in_list: html_lines.append('</ul>'); in_list = False
            html_lines.append(f'<h3>{line[3:]}</h3>')
        elif line.startswith('# '):
            if in_list: html_lines.append('</ul>'); in_list = False
            html_lines.append(f'<h3>{line[2:]}</h3>')
        elif line.startswith('- ') or line.startswith('* '):
            if not in_list:
                html_lines.append('<ul>')
                in_list = True
            content = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', line[2:])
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


def format_post_html(analysis1: str, analysis2: str, analysis3: str, date: str,
                      raw_title: str, schema_block: str) -> str:
    """Build the full WordPress post HTML, including JSON-LD schema."""
    try:
        dt = datetime.strptime(date, "%Y-%m-%d")
        display_date = dt.strftime("%B %-d, %Y")
    except Exception:
        display_date = date

    return f"""<!-- raw_title: {raw_title} -->
{schema_block}

<p><em>United States of Analog | {display_date}</em></p>
<p><em>Original video title: {raw_title}</em></p>

<hr/>

<h2>🎙️ Early Video Analysis</h2>
{md_to_html(clean_analysis(analysis1))}

<hr/>

<h2>⏱️ Mid-Video Analysis</h2>
{md_to_html(clean_analysis(analysis2))}

<hr/>

<h2>🏁 Final Thoughts & Verdict</h2>
{md_to_html(clean_analysis(analysis3))}

<hr/>
<p><em>Analysis generated from archived transcripts. Channel: United States of Analog — hi-fi gear reviews, vinyl, and audiophile culture.</em></p>"""


# ── WordPress API ─────────────────────────────────────────────────────────────
def wp_auth():
    return (WORDPRESS_USER, WORDPRESS_APP_PASS)


_CATEGORY_ID_CACHE = {}

def get_or_create_category(name: str) -> int | None:
    """
    Look up a WordPress category by name; create it if it doesn't exist yet.
    Caches results in-process since the same handful of categories repeat
    across every post in a run.
    """
    if name in _CATEGORY_ID_CACHE:
        return _CATEGORY_ID_CACHE[name]

    try:
        r = requests.get(
            f"{WORDPRESS_URL}/wp-json/wp/v2/categories",
            auth=wp_auth(),
            params={"search": name, "per_page": 100},
            timeout=30
        )
        r.raise_for_status()
        for cat in r.json():
            if cat.get("name", "").strip().lower() == name.strip().lower():
                _CATEGORY_ID_CACHE[name] = cat["id"]
                return cat["id"]

        # Not found — create it
        r = requests.post(
            f"{WORDPRESS_URL}/wp-json/wp/v2/categories",
            auth=wp_auth(),
            json={"name": name},
            timeout=30
        )
        r.raise_for_status()
        cat_id = r.json()["id"]
        _CATEGORY_ID_CACHE[name] = cat_id
        print(f"  Created new category: '{name}' (id={cat_id})")
        return cat_id
    except Exception as e:
        print(f"  ⚠️  Category lookup/create failed for '{name}': {e}")
        return None


def get_posted_titles_from_wp() -> set[str]:
    """
    Query WordPress for the *raw YouTube titles* of already-posted episodes.

    IMPORTANT (v2): the WP post title is now an SEO-generated title, which is
    NOT the same string as the raw YouTube title parsed from the filename.
    So we can no longer dedupe by comparing the WP post title against the
    filename title — they'll never match, and every file would look
    "unposted" forever, causing duplicate posts on every run.

    Instead, every post's content embeds an HTML comment:
        <!-- raw_title: <exact raw youtube title> -->
    and we extract + match against that instead. Older (pre-v2) posts won't
    have this comment, since they were never touched by this run — that's
    fine, this only affects what get_unposted_files() considers "new."
    """
    posted_raw_titles = set()
    page = 1
    while True:
        try:
            r = requests.get(
                f"{WORDPRESS_URL}/wp-json/wp/v2/posts",
                auth=wp_auth(),
                params={
                    "status": "draft,publish",
                    "per_page": 100,
                    "page": page,
                    "_fields": "content",
                },
                timeout=30
            )
            if r.status_code == 400:
                break
            r.raise_for_status()
            posts = r.json()
            if not posts:
                break
            for p in posts:
                raw_html = p.get("content", {}).get("rendered", "")
                m = re.search(r'<!--\s*raw_title:\s*(.*?)\s*-->', raw_html, re.DOTALL)
                if m:
                    posted_raw_titles.add(m.group(1).strip())
            if len(posts) < 100:
                break
            page += 1
        except Exception as e:
            print(f"  ⚠️ Could not fetch existing posts: {e}")
            break
    return posted_raw_titles


def create_draft_post(title: str, content: str, date: str, category_name: str) -> dict | None:
    """Create a WordPress draft post backdated to video date, with category set."""
    try:
        post_date = f"{date}T09:00:00"
        payload = {
            "title":    title,
            "content":  content,
            "status":   "draft",
            "date":     post_date,
            "date_gmt": post_date,
        }
        category_id = get_or_create_category(category_name)
        if category_id:
            payload["categories"] = [category_id]
        else:
            print(f"  ⚠️  Posting without category (lookup/create failed)")

        r = requests.post(
            f"{WORDPRESS_URL}/wp-json/wp/v2/posts",
            auth=wp_auth(),
            json=payload,
            timeout=60
        )
        r.raise_for_status()
        return r.json()
    except Exception as e:
        print(f"  ❌ Failed to create post: {e}")
        if hasattr(e, 'response') and e.response is not None:
            print(f"  Response: {e.response.text[:500]}")
        return None


def test_wp_connection() -> bool:
    try:
        r = requests.get(
            f"{WORDPRESS_URL}/wp-json/wp/v2/users/me",
            auth=wp_auth(),
            timeout=15
        )
        if r.status_code == 200:
            user = r.json()
            print(f"  ✅ WordPress connected as: {user.get('name', '?')} ({user.get('slug', '?')})")
            return True
        else:
            print(f"  ❌ WordPress auth failed: HTTP {r.status_code}")
            return False
    except Exception as e:
        print(f"  ❌ WordPress connection error: {e}")
        return False


# ── Discovery ─────────────────────────────────────────────────────────────────
def get_unposted_files(count: int) -> list[Path]:
    """
    Scan ~/usofanalog_vtt/ for VTT files not yet posted to WordPress.
    Returns sorted list (oldest first) capped at count.
    """
    if not VTT_DIR.exists():
        print(f"❌ VTT dir not found: {VTT_DIR}")
        return []

    print("  Checking WordPress for already-posted episodes...")
    wp_raw_titles = get_posted_titles_from_wp()  # raw YouTube titles, see note above
    print(f"  Found {len(wp_raw_titles)} existing v2 posts in WordPress")

    files = []
    for vtt_file in VTT_DIR.glob("*.vtt"):
        _, title = parse_filename(vtt_file.name)
        if title in wp_raw_titles:
            continue
        files.append(vtt_file)

    files.sort(key=lambda f: f.name)  # oldest first (YYYYMMDD prefix sorts correctly)
    return files[:count]


# ── Core processor ────────────────────────────────────────────────────────────
def process_file(vtt_file: Path, dry_run: bool = False) -> bool:
    """Process a single VTT file into one WordPress draft post."""
    date_str, title = parse_filename(vtt_file.name)

    if not date_str:
        print(f"  ❌ Could not parse date from filename: {vtt_file.name}")
        return False

    print(f"\n{'='*60}")
    print(f"File:  {vtt_file.name}")
    print(f"Title: {title}")
    print(f"Date:  {date_str}")

    transcript = read_vtt(vtt_file)
    if not transcript:
        print("  ❌ No transcript content found, skipping")
        return False

    lines = transcript.split('\n')
    total_lines = len(lines)
    print(f"  Transcript lines: {total_lines}")

    if dry_run:
        print(f"  [DRY RUN] Would analyze {total_lines} lines in 3 sections + generate SEO title")
        print(f"  [DRY RUN] Raw title: '{title}'")
        print(f"  [DRY RUN] Would create draft with generated SEO title, category, and VideoObject schema")
        return True

    # Split into thirds
    third = max(1, total_lines // 3)
    section1 = '\n'.join(lines[:third])
    section2 = '\n'.join(lines[third:third*2])
    section3 = '\n'.join(lines[third*2:])

    print("  Analyzing section 1/3...")
    analysis1 = analyze_section(section1, 1, title)
    time.sleep(2)

    print("  Analyzing section 2/3...")
    analysis2 = analyze_section(section2, 2, title)
    time.sleep(2)

    print("  Analyzing section 3/3...")
    analysis3_raw = analyze_section(section3, 3, title)
    time.sleep(2)

    category, analysis3 = extract_category(analysis3_raw)
    print(f"  Category: {category}")

    print("  Generating SEO title...")
    seo_title = generate_seo_title(analysis1, analysis2, analysis3, title, date_str)
    print(f"  SEO title: {seo_title}")
    time.sleep(2)

    mp3_stem = vtt_file.stem  # matches the MP3 filename (minus extension)
    schema_block = build_video_schema(seo_title, title, date_str, mp3_stem)

    content = format_post_html(analysis1, analysis2, analysis3, date_str, title, schema_block)

    print("  Creating WordPress draft post...")
    post = create_draft_post(seo_title, content, date_str, category)
    if post:
        post_id = post.get('id')
        edit_url = f"{WORDPRESS_URL}/wp-admin/post.php?post={post_id}&action=edit"
        print(f"  ✅ Draft created! Edit at: {edit_url}")
        return True

    return False


# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    ap = argparse.ArgumentParser(description="United States of Analog — Bulk Post Generator")
    ap.add_argument("--count",   type=int, default=10,
                    help="Number of videos to process (default: 10)")
    ap.add_argument("--dry-run", action="store_true",
                    help="Preview without making API calls or WordPress posts")
    ap.add_argument("--file",    type=str, default=None,
                    help="Process a specific VTT file by name")
    ap.add_argument("--test-wp", action="store_true",
                    help="Test WordPress connection only, then exit")
    args = ap.parse_args()

    print("🎵 United States of Analog — Bulk Post Generator (v2: SEO titles + categories + schema)")
    print(f"WordPress: {WORDPRESS_URL}")
    print(f"VTT dir:   {VTT_DIR}")
    print(f"Model:     {MODEL}")

    if args.dry_run:
        print("⚠️  DRY RUN MODE — no API calls or posts will be created")

    if args.test_wp:
        print("\nTesting WordPress connection...")
        test_wp_connection()
        return

    if not args.dry_run:
        print("\nChecking WordPress connection...")
        if not test_wp_connection():
            print("Fix WordPress credentials in .env before continuing.")
            sys.exit(1)

    # Single file mode
    if args.file:
        vtt_file = VTT_DIR / args.file
        if not vtt_file.exists():
            print(f"❌ File not found: {vtt_file}")
            sys.exit(1)
        process_file(vtt_file, dry_run=args.dry_run)
        return

    # Bulk mode
    files = get_unposted_files(args.count)
    print(f"\nFound {len(files)} unposted video(s) to process")

    if not files:
        print("Nothing to do. All videos already posted, or VTT folder is empty.")
        return

    success = 0
    for i, vtt_file in enumerate(files, 1):
        print(f"\n[{i}/{len(files)}]", end="")
        ok = process_file(vtt_file, dry_run=args.dry_run)
        if ok:
            success += 1
        if not args.dry_run and i < len(files):
            time.sleep(5)

    print(f"\n{'='*60}")
    print(f"✅ Done! {success}/{len(files)} posts created as drafts")
    print(f"Review drafts at: {WORDPRESS_URL}/wp-admin/edit.php?post_status=draft&post_type=post")


if __name__ == "__main__":
    main()

