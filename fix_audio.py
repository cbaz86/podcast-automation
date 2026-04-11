#!/usr/bin/env python3
"""
Audio Fix Script
Finds matching MP3s for draft WordPress posts, SCPs them to chappie,
and updates each post with the audio shortcode.

Usage:
    python fix_audio.py              # Fix all drafts
    python fix_audio.py --dry-run    # Preview without changes
    python fix_audio.py --id 673     # Fix a specific post ID
"""

import os
import re
import sys
import time
import argparse
import subprocess
import requests
from pathlib import Path
from dotenv import load_dotenv
from html import unescape

load_dotenv(os.path.expanduser('~/podcast-automation/.env'))

WORDPRESS_URL       = os.getenv('WORDPRESS_URL', 'https://bazancast.com')
WORDPRESS_USER      = os.getenv('WORDPRESS_USER')
WORDPRESS_APP_PASS  = os.getenv('WORDPRESS_APP_PASSWORD')
CHAPPIE_HOST        = 'chris@192.168.1.128'
CHAPPIE_PODCAST_DIR = '/mnt/podcasts'
PODCAST_BASE_URL    = 'https://bazancast.com/podcasts'

AUDIO_DIRS = [
    '/Volumes/Myfiles/raw_audio',
    '/Volumes/Myfiles/Older_Shows/Mornings with Matt and Bob',
    '/Volumes/Myfiles/Older_Shows/Dudley and Bob',
]

def wp_auth():
    return (WORDPRESS_USER, WORDPRESS_APP_PASS)


def normalize(s: str) -> str:
    s = Path(s).stem.lower()
    s = s.replace('&', 'and')
    s = re.sub(r'[_\s\-]+', '', s)
    s = re.sub(r'[^a-z0-9]', '', s)
    # Normalize year: 2025 -> 25
    s = s.replace('2025', '25').replace('2024', '24').replace('2023', '23')
    return s


def find_mp3(post_title: str, post_date: str) -> str | None:
    """Find matching MP3 using date-first matching."""
    year      = post_date[2:4]
    month     = post_date[5:7]
    day       = post_date[8:10]
    month_int = str(int(month))
    day_int   = str(int(day))

    date_patterns = [
        f"{month}-{day}-{year}",
        f"{month_int}-{day_int}-{year}",
        f"{month}-{day_int}-{year}",
        f"{month_int}-{day}-{year}",
        post_date,
        f"{month}-{day_int}-20{year}",
    ]

    candidates = []
    for d in AUDIO_DIRS:
        if not os.path.exists(d):
            continue
        for f in os.listdir(d):
            if not f.lower().endswith('.mp3'):
                continue
            for pat in date_patterns:
                if pat in f:
                    candidates.append((os.path.join(d, f), f))
                    break

    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0][0]

    clean_title = unescape(post_title)
    norm_title = normalize(clean_title)
    best_path = None
    best_score = 0
    for path, fname in candidates:
        score = len(os.path.commonprefix([norm_title[:40], normalize(fname)[:40]]))
        if score > best_score:
            best_score = score
            best_path = path
    return best_path


def scp_to_chappie(mp3_path: str) -> str | None:
    """SCP MP3 to chappie. Returns public URL."""
    filename = Path(mp3_path).name
    safe_filename = re.sub(r'[^\w\-.]', '_', filename)
    safe_filename = safe_filename.replace('__', '_')
    dest = f"{CHAPPIE_HOST}:{CHAPPIE_PODCAST_DIR}/{safe_filename}"

    print(f"    SCPing: {safe_filename}")
    result = subprocess.run(
        ["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=30",
         mp3_path, dest],
        capture_output=True, text=True, timeout=300
    )
    if result.returncode == 0:
        url = f"{PODCAST_BASE_URL}/{safe_filename}"
        print(f"    ✅ Audio ready: {url}")
        return url
    else:
        print(f"    ⚠️ SCP failed: {result.stderr.strip()}")
        return None


def already_has_audio(content: str) -> bool:
    """Check if post already has an audio shortcode."""
    return '[audio' in content or '<audio' in content


def update_post_audio(post_id: int, audio_url: str, existing_content: str) -> bool:
    """Prepend audio shortcode to post content."""
    shortcode = f'[audio mp3="{audio_url}"][/audio]'
    new_content = shortcode + '\n\n' + existing_content

    r = requests.post(
        f"{WORDPRESS_URL}/wp-json/wp/v2/posts/{post_id}",
        auth=wp_auth(),
        json={'content': new_content},
        timeout=30
    )
    return r.status_code == 200


def get_draft_posts(post_id: int = None) -> list:
    """Get all draft posts or a specific one."""
    if post_id:
        r = requests.get(f"{WORDPRESS_URL}/wp-json/wp/v2/posts/{post_id}", auth=wp_auth())
        return [r.json()]

    posts = []
    page = 1
    while True:
        r = requests.get(
            f"{WORDPRESS_URL}/wp-json/wp/v2/posts",
            auth=wp_auth(),
            params={'status': 'draft', 'per_page': 100, 'page': page, 'orderby': 'date', 'order': 'desc'}
        )
        batch = r.json()
        if not batch:
            break
        posts.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return posts


def main():
    ap = argparse.ArgumentParser(description="Fix audio on draft WordPress posts")
    ap.add_argument('--dry-run', action='store_true', help='Preview without making changes')
    ap.add_argument('--id', type=int, default=None, help='Fix a specific post ID')
    args = ap.parse_args()

    print("🎵 Audio Fix Script")
    print(f"WordPress: {WORDPRESS_URL}")
    if args.dry_run:
        print("⚠️  DRY RUN - no changes will be made\n")

    posts = get_draft_posts(args.id)
    print(f"Found {len(posts)} draft posts to process\n")

    fixed = skipped = no_mp3 = already = 0

    for post in posts:
        post_id    = post['id']
        post_date  = post['date'][:10]
        post_title = unescape(post['title']['rendered'])
        content    = post['content']['rendered']

        print(f"[{post_id}] {post_date} | {post_title[:55]}")

        # Skip if already has audio
        if already_has_audio(content):
            print(f"  ⏭️  Already has audio, skipping")
            already += 1
            continue

        # Find matching MP3
        mp3_path = find_mp3(post_title, post_date)
        if not mp3_path:
            print(f"  ❌ No matching MP3 found")
            no_mp3 += 1
            continue

        print(f"  🎵 Found: {Path(mp3_path).name[:60]}")

        if args.dry_run:
            print(f"  [DRY RUN] Would SCP and update post")
            skipped += 1
            continue

        # SCP to chappie
        audio_url = scp_to_chappie(mp3_path)
        if not audio_url:
            skipped += 1
            continue

        # Update post
        if update_post_audio(post_id, audio_url, content):
            print(f"  ✅ Post updated with audio!")
            fixed += 1
        else:
            print(f"  ⚠️ Failed to update post")
            skipped += 1

        time.sleep(1)

    print(f"\n{'='*60}")
    print(f"✅ Fixed: {fixed} | ⏭️ Already had audio: {already} | ❌ No MP3: {no_mp3} | ⚠️ Errors: {skipped}")
    print(f"Review drafts at: {WORDPRESS_URL}/wp-admin/edit.php?post_status=draft&post_type=post")


if __name__ == "__main__":
    main()
