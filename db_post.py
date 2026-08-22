#!/usr/bin/env python3
"""
Dudley & Bob WordPress post generator.

Consumes shows.json (from db_parse.py) + analysis JSON (from db_analyze.py)
and creates one backdated WordPress draft per show day, with one audio player
per part.

Two modes:

  # On CHAPPIE — build the flat, web-safe audio directory (hardlinks, no copy)
  python3 db_post.py --link-audio /mnt/podcasts/dudley_bob /mnt/podcasts/dudley_bob_web

  # On MAC MINI — generate posts
  python3 db_post.py --shows ~/shows.json --date 2015-05-04
  python3 db_post.py --shows ~/shows.json --year 2015 --limit 5
"""

import os
import re
import json
import argparse
from pathlib import Path
from datetime import datetime
from urllib.parse import quote

import requests

# ── Config ───────────────────────────────────────────────────────────────────
ANALYSIS_DIR = Path(os.path.expanduser("~/podcast-automation/outputs/dudley_bob"))
AUDIO_BASE_URL = "https://bazancast.com/wp-content/uploads/dudley_bob"
CATEGORY = "Dudley and Bob"
STATUS = "draft"          # never "publish" for a 364-post backfill
POST_TIME = "06:00:00"    # the show aired 6-10am

# Generic titles that shouldn't be used as SEO topics
GENERIC_TITLE = re.compile(
    r'^(pt\.?\s*\d+|part\s*\d+|monday|tuesday|wednesday|thursday|friday|'
    r'show|the show|untitled|)$', re.I
)


def sanitize(filename: str) -> str:
    """Match the existing pipeline's upload sanitization."""
    return re.sub(r'[^\w\-.]', '_', filename)


# ── Mode 1: build the web audio directory ────────────────────────────────────

def link_audio(src_root: Path, dst_root: Path):
    """
    Hardlink every MP3 from the nested source tree into a flat directory with
    sanitized filenames. Hardlinks cost no extra disk space on the same
    filesystem, and the originals stay untouched and readable.
    """
    dst_root.mkdir(parents=True, exist_ok=True)
    mapping = {}
    collisions = []

    for src in sorted(src_root.rglob("*.mp3")):
        safe = sanitize(src.name)
        dst = dst_root / safe

        if dst.exists():
            if dst.stat().st_ino == src.stat().st_ino:
                mapping[src.name] = safe
                continue
            collisions.append((src.name, safe))
            continue

        try:
            os.link(src, dst)
        except OSError:
            # Different filesystem — fall back to a symlink
            dst.symlink_to(src)
        mapping[src.name] = safe

    map_path = dst_root.parent / "db_audio_map.json"
    map_path.write_text(json.dumps(mapping, indent=2, sort_keys=True))

    print(f"Linked {len(mapping)} files into {dst_root}")
    print(f"Wrote name map to {map_path}")
    if collisions:
        print(f"\n{len(collisions)} COLLISIONS — different files sanitizing "
              f"to the same name:")
        for orig, safe in collisions:
            print(f"  {orig}  ->  {safe}")
        print("These need manual renaming before they'll all be reachable.")


# ── SEO title from the station's own segment titles ──────────────────────────

def build_title(date: str, parts: list, max_len: int = 70) -> str:
    """
    The station wrote these segment titles. They beat anything generated,
    and they cost nothing.
    """
    dt = datetime.strptime(date, "%Y-%m-%d")
    formatted = f"{dt.strftime('%B')} {dt.day}, {dt.year}"
    suffix = f" | Dudley and Bob {formatted}"

    topics = [p['title'].strip() for p in parts
              if p.get('title') and not GENERIC_TITLE.match(p['title'].strip())]

    # Deduplicate while preserving order ("The Worst of..." repeats across parts)
    seen, unique = set(), []
    for t in topics:
        key = t.lower()
        if key not in seen:
            seen.add(key)
            unique.append(t)

    if not unique:
        return f"Dudley and Bob — {formatted}"

    while unique and len(", ".join(unique) + suffix) > max_len:
        unique.pop()

    if not unique:
        first = topics[0]
        if len(first) + len(suffix) > max_len:
            first = first[:max_len - len(suffix) - 1] + "…"
        return first + suffix

    return ", ".join(unique) + suffix


def build_excerpt(parts: list, max_len: int = 155) -> str:
    """Meta description from the segment titles."""
    titles = [p['title'].strip() for p in parts if p.get('title')]
    text = " · ".join(titles)
    if len(text) > max_len:
        text = text[:max_len - 1].rsplit(' ', 1)[0] + "…"
    return text


# ── Post body ────────────────────────────────────────────────────────────────

def esc(s: str) -> str:
    return (str(s).replace('&', '&amp;').replace('<', '&lt;')
            .replace('>', '&gt;').replace('"', '&quot;'))


def render_part(part: dict, analysis: dict | None) -> str:
    """One part: heading, player, then its analysis."""
    out = []
    num = part.get('part')
    title = part.get('title') or f"Part {num}"
    label = f"Part {num}: {title}" if num else title

    out.append(f'<h2 id="part-{num or 0}">{esc(label)}</h2>')

    audio_url = f"{AUDIO_BASE_URL}/{quote(sanitize(part['file']))}"
    out.append(
        f'<div class="db-player">\n'
        f'<audio controls preload="none" style="width:100%" '
        f'id="db-audio-{num or 0}">\n'
        f'  <source src="{audio_url}" type="audio/mpeg">\n'
        f'  Your browser does not support the audio element.\n'
        f'</audio>\n</div>'
    )

    if not analysis:
        out.append('<p><em>Transcript analysis pending.</em></p>')
        return "\n".join(out)

    if analysis.get('summary'):
        out.append(f'<p>{esc(analysis["summary"])}</p>')

    if analysis.get('segments'):
        out.append('<h3>Segments</h3>\n<ul>')
        for s in analysis['segments']:
            ts = esc(s.get('timestamp', ''))
            out.append(
                f'  <li><strong>{esc(s.get("title", ""))}</strong> '
                f'<span class="db-ts">[{ts}]</span> — '
                f'{esc(s.get("description", ""))}</li>'
            )
        out.append('</ul>')

    if analysis.get('recurring_bits'):
        out.append('<h3>Recurring Bits</h3>\n<ul>')
        for b in analysis['recurring_bits']:
            out.append(
                f'  <li><strong>{esc(b.get("bit", ""))}</strong> '
                f'<span class="db-ts">[{esc(b.get("timestamp", ""))}]</span>'
                + (f' — {esc(b["note"])}' if b.get('note') else '')
                + '</li>'
            )
        out.append('</ul>')

    if analysis.get('guests'):
        out.append('<h3>Guests</h3>\n<ul>')
        for g in analysis['guests']:
            bits = [f'<strong>{esc(g.get("name", ""))}</strong>']
            if g.get('type'):
                bits.append(f'({esc(g["type"])})')
            if g.get('timestamp'):
                bits.append(f'<span class="db-ts">[{esc(g["timestamp"])}]</span>')
            if g.get('note'):
                bits.append(f'— {esc(g["note"])}')
            out.append(f'  <li>{" ".join(bits)}</li>')
        out.append('</ul>')

    if analysis.get('callers'):
        out.append('<h3>Callers</h3>\n<ul>')
        for c in analysis['callers']:
            name = esc(c.get('name', 'unnamed'))
            if c.get('location'):
                name += f' ({esc(c["location"])})'
            if c.get('recurring'):
                name += ' <em>(regular)</em>'
            line = (f'  <li><strong>{name}</strong> '
                    f'<span class="db-ts">[{esc(c.get("timestamp", ""))}]</span>'
                    f' — {esc(c.get("topic", ""))}')
            if c.get('outcome'):
                line += f' <em>{esc(c["outcome"])}</em>'
            out.append(line + '</li>')
        out.append('</ul>')

    if analysis.get('texters'):
        out.append('<h3>Text Line</h3>\n<ul>')
        for t in analysis['texters']:
            line = (f'  <li><span class="db-ts">'
                    f'[{esc(t.get("timestamp", ""))}]</span> '
                    f'{esc(t.get("gist", ""))}')
            if t.get('read_by'):
                line += f' — read by {esc(t["read_by"])}'
            if t.get('outcome'):
                line += f' <em>{esc(t["outcome"])}</em>'
            out.append(line + '</li>')
        out.append('</ul>')

    if analysis.get('music'):
        out.append('<h3>Music</h3>\n<ul>')
        for m in analysis['music']:
            out.append(
                f'  <li><strong>{esc(m.get("artist", ""))}</strong>'
                + (f' — {esc(m["note"])}' if m.get('note') else '')
                + '</li>'
            )
        out.append('</ul>')

    if analysis.get('notable_quotes'):
        out.append('<h3>Quotes</h3>')
        for q in analysis['notable_quotes']:
            out.append(
                f'<blockquote><p>{esc(q.get("text", ""))}</p>'
                f'<cite>{esc(q.get("speaker", ""))} '
                f'<span class="db-ts">[{esc(q.get("timestamp", ""))}]</span>'
                f'</cite></blockquote>'
            )

    return "\n".join(out)


def build_content(date: str, parts: list, analyses: dict) -> tuple[str, list]:
    """Returns (html, all_flags)."""
    dt = datetime.strptime(date, "%Y-%m-%d")
    out = [f'<p class="db-airdate"><em>Dudley and Bob with Matt — '
           f'93.7 KLBJ-FM, Austin — {dt.strftime("%A, %B")} {dt.day}, {dt.year}'
           f'</em></p>']

    if len(parts) > 1:
        out.append('<h3>This Show</h3>\n<ul>')
        for p in parts:
            num = p.get('part') or 0
            out.append(f'  <li><a href="#part-{num}">'
                       f'{esc(p.get("title") or f"Part {num}")}</a></li>')
        out.append('</ul>')

    out.append('<hr>')

    flags = []
    for p in parts:
        a = analyses.get(p['file'])
        out.append(render_part(p, a))
        out.append('<hr>')
        if a:
            flags.extend(a.get('content_flags') or [])

    return "\n".join(out), flags


# ── WordPress ────────────────────────────────────────────────────────────────

_cat_cache = {}


def get_or_create_category(name: str, cfg: dict) -> int:
    if name in _cat_cache:
        return _cat_cache[name]

    api = f"{cfg['url'].rstrip('/')}/wp-json/wp/v2/categories"
    auth = (cfg['user'], cfg['password'])

    r = requests.get(api, params={"search": name, "per_page": 100},
                     auth=auth, timeout=30)
    r.raise_for_status()
    for cat in r.json():
        if cat['name'].lower() == name.lower():
            _cat_cache[name] = cat['id']
            return cat['id']

    print(f"  creating category {name!r}")
    r = requests.post(api, json={"name": name}, auth=auth, timeout=30)
    r.raise_for_status()
    new_id = r.json()['id']
    _cat_cache[name] = new_id
    return new_id


def find_existing(date: str, cfg: dict) -> dict | None:
    """Idempotency: look for a post already using this date's slug."""
    api = f"{cfg['url'].rstrip('/')}/wp-json/wp/v2/posts"
    r = requests.get(api, params={"slug": f"dudley-bob-{date}", "status": "any"},
                     auth=(cfg['user'], cfg['password']), timeout=30)
    if r.status_code != 200:
        return None
    posts = r.json()
    return posts[0] if posts else None


def publish(date: str, parts: list, analyses: dict, cfg: dict,
            dry_run: bool) -> bool:
    title = build_title(date, parts)
    excerpt = build_excerpt(parts)
    content, flags = build_content(date, parts, analyses)

    n_analyzed = sum(1 for p in parts if p['file'] in analyses)
    print(f"\n{date} — {len(parts)} part(s), {n_analyzed} analyzed")
    print(f"  title:   {title}  ({len(title)} chars)")
    print(f"  excerpt: {excerpt[:80]}")
    if flags:
        print(f"  FLAGS:   {'; '.join(sorted(set(flags)))}")

    if dry_run:
        return True

    existing = find_existing(date, cfg)
    if existing:
        print(f"  already exists (id {existing['id']}) — skipping")
        return False

    payload = {
        "title": title,
        "slug": f"dudley-bob-{date}",
        "excerpt": excerpt,
        "content": content,
        "status": STATUS,
        "date": f"{date}T{POST_TIME}",
        "categories": [get_or_create_category(CATEGORY, cfg)],
    }

    r = requests.post(
        f"{cfg['url'].rstrip('/')}/wp-json/wp/v2/posts",
        auth=(cfg['user'], cfg['password']),
        json=payload, timeout=60,
    )
    r.raise_for_status()
    print(f"  created: {r.json().get('link')}")
    return True


def load_analyses(date: str) -> dict:
    """Map mp3 filename -> that part's analysis dict."""
    path = ANALYSIS_DIR / f"db_{date}.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    return {p['_file']: p for p in data.get('parts', []) if p.get('_file')}


def load_env() -> dict:
    env_path = Path(os.path.expanduser("~/podcast-automation/.env"))
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip())
    return {
        'url': os.environ.get('WORDPRESS_URL', ''),
        'user': os.environ.get('WORDPRESS_USER', ''),
        'password': os.environ.get('WORDPRESS_APP_PASSWORD', ''),
    }



PREVIEW_CSS = """
body { max-width: 760px; margin: 2rem auto; padding: 0 1.25rem;
       font: 16px/1.65 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
       background: #14161a; color: #e6e6e6; }
h1 { font-size: 1.75rem; line-height: 1.25; color: #e8b64c; margin-bottom: .25rem; }
h2 { font-size: 1.3rem; margin-top: 2.25rem; color: #e8b64c;
     border-bottom: 1px solid #2c3038; padding-bottom: .3rem; }
h3 { font-size: 1.02rem; margin-top: 1.5rem; color: #b9c0cc;
     text-transform: uppercase; letter-spacing: .06em; }
a { color: #e8b64c; }
audio { margin: .75rem 0 1.25rem; }
.db-airdate { color: #8d94a2; font-size: .92rem; }
.db-ts { color: #8d94a2; font-family: ui-monospace, monospace; font-size: .85em; }
blockquote { margin: 1rem 0; padding: .6rem 0 .6rem 1rem;
             border-left: 3px solid #e8b64c; color: #cfd4dd; }
blockquote p { margin: 0 0 .35rem; }
cite { color: #8d94a2; font-size: .85rem; font-style: normal; }
hr { border: 0; border-top: 1px solid #2c3038; margin: 2rem 0; }
li { margin-bottom: .4rem; }
.meta { background: #1c1f26; border: 1px solid #2c3038; border-radius: 6px;
        padding: .9rem 1.1rem; margin-bottom: 2rem; font-size: .88rem;
        color: #9aa2b1; }
.meta code { color: #e8b64c; }
.flag { color: #ff9d6b; }
"""


def write_preview(days: list, out_path: Path):
    """days is a list of (title, slug, excerpt, content, flags, date)."""
    parts = ['<!DOCTYPE html><html><head><meta charset="utf-8">',
             '<title>Dudley &amp; Bob — post preview</title>',
             f'<style>{PREVIEW_CSS}</style></head><body>']

    for title, slug, excerpt, content, flags, date in days:
        parts.append('<div class="meta">')
        parts.append(f'<div><strong>Post date:</strong> {date} 06:00 '
                     f'(backdated)</div>')
        parts.append(f'<div><strong>Slug:</strong> <code>{slug}</code></div>')
        parts.append(f'<div><strong>Excerpt / meta description:</strong> '
                     f'{esc(excerpt)}</div>')
        if flags:
            parts.append(f'<div class="flag"><strong>Content flags:</strong> '
                         f'{esc("; ".join(sorted(set(flags))))}</div>')
        parts.append('</div>')
        parts.append(f'<h1>{esc(title)}</h1>')
        parts.append(content)
        parts.append('<hr><hr>')

    parts.append('</body></html>')
    out_path.write_text("\n".join(parts))
    print(f"\nWrote preview to {out_path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--link-audio', nargs=2, metavar=('SRC', 'DST'),
                    help='build the flat web audio dir (run on Chappie)')
    ap.add_argument('--shows')
    ap.add_argument('--date')
    ap.add_argument('--year')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--preview', metavar='FILE',
                    help='write a browsable HTML preview instead of posting')
    ap.add_argument('--require-analysis', action='store_true',
                    help='skip days with no analysis JSON yet')
    args = ap.parse_args()

    if args.link_audio:
        link_audio(Path(args.link_audio[0]), Path(args.link_audio[1]))
        return

    if not args.shows:
        ap.error("--shows is required unless using --link-audio")

    cfg = load_env()
    if not args.dry_run and not args.preview and not all(cfg.values()):
        print("WordPress credentials missing from .env")
        return

    shows = json.loads(Path(args.shows).read_text())

    if args.date:
        dates = [args.date] if args.date in shows else []
        if not dates:
            print(f"{args.date} not in shows.json")
            return
    elif args.year:
        dates = sorted(d for d in shows if d.startswith(args.year))
    else:
        dates = sorted(shows)

    if args.limit:
        dates = dates[:args.limit]

    print(f"{len(dates)} day(s){' [DRY RUN]' if args.dry_run else ''}")

    made = 0
    collected = []
    for date in dates:
        analyses = load_analyses(date)
        if args.require_analysis and not analyses:
            continue

        if args.preview:
            content, flags = build_content(date, shows[date], analyses)
            collected.append((
                build_title(date, shows[date]),
                f"dudley-bob-{date}",
                build_excerpt(shows[date]),
                content, flags, date,
            ))
            n = sum(1 for p in shows[date] if p['file'] in analyses)
            print(f"  {date}: {len(shows[date])} part(s), {n} analyzed")
            made += 1
            continue

        try:
            if publish(date, shows[date], analyses, cfg, args.dry_run):
                made += 1
        except Exception as e:
            print(f"  FAILED {date}: {e}")

    if args.preview and collected:
        write_preview(collected, Path(args.preview).expanduser())

    print(f"\n{made} post(s) {'previewed' if args.dry_run else 'created'}")


if __name__ == '__main__':
    main()
