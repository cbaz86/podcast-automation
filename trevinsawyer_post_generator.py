#!/usr/bin/env python3
"""
Trevin & Sawyer Post Generator
Reads pre-analyzed JSON files and creates WordPress draft posts.
Usage:
    python trevinsawyer_post_generator.py
    python trevinsawyer_post_generator.py --dry-run
"""
import os
import re
import json
import argparse
import requests
from pathlib import Path
from dotenv import load_dotenv

# ── Load credentials ──────────────────────────────────────────────────────────
load_dotenv(os.path.expanduser("~/podcast-automation/.env"))
WORDPRESS_URL      = os.getenv("WORDPRESS_URL", "https://chrisbazan.com")
WORDPRESS_USER     = os.getenv("WORDPRESS_USER")
WORDPRESS_APP_PASS = os.getenv("WORDPRESS_APP_PASSWORD")

ANALYSIS_DIR = Path.home() / "Desktop/TrevinandSawyer/analysis"

# ── Markdown to HTML ──────────────────────────────────────────────────────────
def markdown_to_html(text: str) -> str:
    html_lines = []
    in_ul = False
    in_ol = False

    for line in text.split("\n"):
        # Close open lists if needed
        if not line.strip().startswith("- ") and not line.strip().startswith("* "):
            if in_ul:
                html_lines.append("</ul>")
                in_ul = False
        if not re.match(r"^\d+\. ", line.strip()):
            if in_ol:
                html_lines.append("</ol>")
                in_ol = False

        # H1/H2/H3
        if line.startswith("### "):
            content = line[4:].strip()
            content = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', content)
            html_lines.append(f"<h3>{content}</h3>")
        elif line.startswith("## "):
            content = line[3:].strip()
            html_lines.append(f"<h2>{content}</h2>")
        elif line.startswith("# "):
            content = line[2:].strip()
            html_lines.append(f"<h2>{content}</h2>")
        # Bullet lists
        elif line.strip().startswith("- ") or line.strip().startswith("* "):
            if not in_ul:
                html_lines.append("<ul>")
                in_ul = True
            content = line.strip()[2:]
            content = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', content)
            html_lines.append(f"<li>{content}</li>")
        # Ordered lists
        elif re.match(r"^\d+\. ", line.strip()):
            if not in_ol:
                html_lines.append("<ol>")
                in_ol = True
            content = re.sub(r"^\d+\. ", "", line.strip())
            content = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', content)
            html_lines.append(f"<li>{content}</li>")
        # Horizontal rule
        elif line.strip() == "---":
            html_lines.append("<hr>")
        # Empty line
        elif line.strip() == "":
            html_lines.append("")
        # Normal paragraph
        else:
            content = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', line)
            content = re.sub(r'\*(.+?)\*', r'<em>\1</em>', content)
            html_lines.append(f"<p>{content}</p>")

    # Close any open lists
    if in_ul:
        html_lines.append("</ul>")
    if in_ol:
        html_lines.append("</ol>")

    return "\n".join(html_lines)

# ── Format full post HTML ─────────────────────────────────────────────────────
def format_post_html(part1: str, part2: str) -> str:
    html = ""
    html += "<h2>First Half</h2>\n"
    html += markdown_to_html(part1)
    html += "\n<hr>\n"
    html += "<h2>Second Half</h2>\n"
    html += markdown_to_html(part2)
    return html

# ── Parse date from filename ──────────────────────────────────────────────────
def parse_date(date_str: str) -> str:
    """Convert M/D/YYYY or similar to YYYY-MM-DD."""
    try:
        from datetime import datetime
        for fmt in ["%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d"]:
            try:
                return datetime.strptime(date_str, fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
    except Exception:
        pass
    return "2026-01-01"

# ── Post to WordPress ─────────────────────────────────────────────────────────
def create_draft_post(title: str, content: str, date: str) -> dict | None:
    post_date = f"{date}T06:00:00"
    payload = {
        "title":    title,
        "content":  content,
        "status":   "draft",
        "date":     post_date,
        "date_gmt": post_date,
    }
    r = requests.post(
        f"{WORDPRESS_URL}/wp-json/wp/v2/posts",
        auth=(WORDPRESS_USER, WORDPRESS_APP_PASS),
        json=payload,
        timeout=30,
    )
    if r.status_code in (200, 201):
        return r.json()
    else:
        print(f"  ❌ WordPress error {r.status_code}: {r.text[:200]}")
        return None

# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="Parse only, no posting")
    args = parser.parse_args()

    json_files = sorted(ANALYSIS_DIR.glob("*_analysis.json"))
    print(f"Found {len(json_files)} analysis files\n")

    ok = skip = err = 0

    for jf in json_files:
        try:
            data = json.loads(jf.read_text(encoding="utf-8"))
            date_raw  = data.get("date", "")
            date      = parse_date(date_raw)
            part1     = data["analysis"].get("part_1", "")
            part2     = data["analysis"].get("part_2", "")
            title     = f"Trevin & Sawyer In The Morning — {date_raw}"
            content   = format_post_html(part1, part2)

            print(f"{'[DRY RUN] ' if args.dry_run else ''}Processing: {title}")

            if args.dry_run:
                print(f"  Date: {date} | Content length: {len(content)} chars\n")
                ok += 1
                continue

            post = create_draft_post(title, content, date)
            if post:
                edit_url = f"{WORDPRESS_URL}/wp-admin/post.php?post={post['id']}&action=edit"
                print(f"  ✅ Draft created: {edit_url}")
                ok += 1
            else:
                err += 1

        except Exception as e:
            print(f"  ❌ Error on {jf.name}: {e}")
            err += 1

    print(f"\n{'='*50}")
    print(f"✅ {ok} posted | ⏭️  {skip} skipped | ❌ {err} errors")
    print(f"Review drafts: {WORDPRESS_URL}/wp-admin/edit.php?post_status=draft&post_type=post")

if __name__ == "__main__":
    main()
