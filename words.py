"""Simple writing and reading jobs, sent to free models online. No Claude tokens, nothing runs on this laptop.

  python words.py "Give me 3 titles for ..."      ask something small
  python words.py "Summarise this" notes.txt      ask about a file (it is sent online, so nothing private)

OpenRouter's free router picks an available free model for each request: 50 requests a day, 20 a minute.
The key goes in secrets/openrouter.txt (never committed).
"""
import json
import sys
import urllib.request
from pathlib import Path

KEY = Path(__file__).parent / "secrets/openrouter.txt"


def ask(prompt):
    body = {"model": "openrouter/free", "messages": [{"role": "user", "content": prompt}]}
    req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions", json.dumps(body).encode(), {
        "Authorization": f"Bearer {KEY.read_text('utf-8').strip()}", "Content-Type": "application/json",
        "User-Agent": "python-script"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)["choices"][0]["message"]["content"] or ""


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) in (2, 3):
        print(ask("\n\n".join([sys.argv[1]] + [Path(f).read_text("utf-8") for f in sys.argv[2:]])))
    else:
        print(__doc__)
