"""Find which Shorts are growing fastest. No AI calls; prints a short list.

  python research.py                    uses the searches in searches.txt
  python research.py "query" "query"    uses these searches instead
"""
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import yt_dlp

sys.stdout.reconfigure(encoding="utf-8")
OPTS = {"quiet": True, "no_warnings": True, "socket_timeout": 15}


def search(query):
    with yt_dlp.YoutubeDL({**OPTS, "extract_flat": True}) as y:
        found = y.extract_info(f"ytsearch40:{query}", download=False)["entries"]
    return [e for e in found if e.get("view_count") and (e.get("duration") or 999) <= 180]


def details(v):
    """Search results have no upload date, so read it from the video page."""
    try:
        with urllib.request.urlopen(f"https://www.youtube.com/watch?v={v['id']}", timeout=15) as r:
            day = re.search(r'"(?:uploadDate|publishDate)":"(\d{4}-\d\d-\d\d)', r.read().decode("utf-8", "replace"))
    except OSError:
        return None
    if not day:
        return None  # private, removed or age-restricted
    v["days"] = max((date.today() - date.fromisoformat(day[1])).days, 1)
    v["speed"] = v["view_count"] / v["days"]
    return v


def trends(geo):
    with urllib.request.urlopen(f"https://trends.google.com/trending/rss?geo={geo}", timeout=20) as r:
        return [i.findtext("title") for i in ET.parse(r).iter("item")][:10]


if __name__ == "__main__":
    queries = sys.argv[1:] or Path(__file__).with_name("searches.txt").read_text("utf-8").split("\n")
    with ThreadPoolExecutor(6) as pool:
        found = {e["id"]: e for r in pool.map(search, filter(None, queries)) for e in r}
        top = sorted(found.values(), key=lambda e: -e["view_count"])[:30]
        videos = [v for v in pool.map(details, top) if v]
    if not videos:
        raise SystemExit("YouTube returned nothing. Update with: pip install -U yt-dlp")
    print("  views/day   total views  age    len  title")
    for v in sorted(videos, key=lambda v: -v["speed"])[:15]:
        print(f"{v['speed']:>11,.0f} {v['view_count']:>13,} {v['days']:>4}d {v['duration']:>4.0f}s  {v['title'][:60]}"
              f"  [{v.get('channel')}] youtube.com/shorts/{v['id']}")
    print("Google Trends US:", "; ".join(trends("US")))
