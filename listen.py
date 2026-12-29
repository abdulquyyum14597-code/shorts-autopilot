"""Listen to finished videos with Google's free Gemini and judge the sound. post.py approve needs a pass.

  python listen.py NAME [NAME...]     writes "heard" into out/NAME.json

Claude cannot hear, so Gemini does. It compares our audio with real viral videos kept in out/ref/viral*.mp3.
"""
import base64
import json
import subprocess
import sys
import time
import urllib.error

import make
import say

MODELS = ["gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]


def sound(path):
    mp3 = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-b:a", "64k", "-f", "mp3", "-"],
                         capture_output=True, check=True).stdout
    return {"inlineData": {"mimeType": "audio/mp3", "data": base64.b64encode(mp3).decode()}}


def lines(name):
    skit = make.read(make.ROOT / "skits" / f"{name}.json")
    return [b.partition(": ")[2] if isinstance(b, str) else b.get("say") for b in skit["beats"]
            if (": " in b if isinstance(b, str) else "say" in b)]


def passed(v):
    return not (v["wrong_or_missing_lines"] or v["directions_read_aloud"] or v["robotic"] or v["hard_to_hear"]) and v["realism"] >= 5


def judge(name):
    refs = sorted((make.OUT / "ref").glob("viral*.mp3"))
    parts = []
    for r in refs:
        parts += [{"text": "REFERENCE, a viral video:"}, sound(r)]
    parts += [{"text": "OURS:"}, sound(make.OUT / f"{name}.mp4"), {"text": f"""Judge the sound of OURS, a cartoon short, strictly.
Its spoken lines must be exactly these, in this order: {json.dumps(lines(name))}
Reply in JSON: {{"wrong_or_missing_lines": [lines not heard as written, cut off or in the wrong order],
"directions_read_aloud": true if a voice says something like "say angrily" or "long pause",
"robotic": true if the voices are beeps or obviously machine-like,
"hard_to_hear": [moments where speech is drowned by music or effects, or distorted],
"realism": 1-10 how much the voices sound like real people acting,
"reference_realism": the same score for the REFERENCE voices, or null,
"improve": "the one change that would bring OURS closest to the REFERENCE, under 25 words"}}"""}]
    body = {"contents": [{"parts": parts}], "generationConfig": {"responseMimeType": "application/json", "temperature": 0}}
    for attempt in range(3):
        for model in MODELS:
            try:
                reply = say.post(f"models/{model}:generateContent", body)
                v = json.loads(reply["candidates"][0]["content"]["parts"][0]["text"])
                return {**v, "ok": passed(v), "by": model}
            except (urllib.error.HTTPError, OSError, ValueError, KeyError, IndexError) as e:
                print(f"{model}: {e}", flush=True)
        time.sleep(40)
    raise SystemExit(f"{name}: nobody could listen now, try again later")


if __name__ == "__main__":
    good = {"wrong_or_missing_lines": [], "directions_read_aloud": False, "robotic": False, "hard_to_hear": [], "realism": 7}
    assert passed(good) and not passed({**good, "robotic": True}) and not passed({**good, "realism": 3})
    for name in sys.argv[1:]:
        verdict = judge(name)
        info = make.OUT / f"{name}.json"
        data = json.loads(info.read_text("utf-8"))
        info.write_text(json.dumps({**data, "heard": verdict}, indent=1), "utf-8")
        print(name, json.dumps(verdict), flush=True)
