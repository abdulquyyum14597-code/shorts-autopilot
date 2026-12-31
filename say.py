"""Real voices from Google's free Gemini text-to-speech. Each recording is kept in out/voice, so it is asked for once.

  python say.py      self-check (no internet)
A character can name its voice with "tts": "Kore" in the script's cast. If no voice can be had, the video is not
made: the hourly render task tries it again later.
"""
import base64
import hashlib
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

import numpy as np

CACHE = Path(__file__).parent / "out" / "voice"
ACTING = ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"]  # take an acting note for each line, never read aloud
MODELS = ACTING + ["gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts"]  # the older two get the words only
# how a line is acted, by its mood
STYLES = {"calm": "natural and relaxed, a cartoon actor talking to someone, not reading",
          "angry": "furious, shouting, anime fight energy", "shock": "stunned and high-pitched, disbelief",
          "smug": "slow, smug and teasing, half laughing", "happy": "bright, excited and warm",
          "evil": "low, menacing, enjoying it", "sleep": "sleepy, mumbling and yawning"}
RATE = 44100
spent = {}  # model: when to try it again


def key():
    env = Path.home() / ".config/watch/.env"
    found = os.environ.get("GEMINI_API_KEY") or re.search(r'^GEMINI_API_KEY="?([^"\r\n]*)', env.read_text("utf-8"), re.M)[1]
    if not found:
        raise SystemExit("no voice: GEMINI_API_KEY is missing")
    return found


def decode(data):
    """The answer (a wav file or bare 24 kHz samples) as loud-levelled 44.1 kHz sound without the quiet ends."""
    rate = 24000
    if data[:4] == b"RIFF":
        with wave.open(io.BytesIO(data)) as f:
            rate, data = f.getframerate(), f.readframes(f.getnframes())
    x = np.frombuffer(data[:len(data) // 2 * 2], "<i2") / 32768
    loud = np.nonzero(np.abs(x) > .02)[0]
    if not len(loud):
        raise ValueError("silent answer")
    x = x[max(loud[0] - rate // 50, 0):loud[-1] + rate // 10]
    x = np.interp(np.arange(0, len(x), rate / RATE), np.arange(len(x)), x)
    return np.clip(x * .14 / np.sqrt(np.mean(x ** 2)), -.9, .9)


def post(path, body):
    request = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/{path}", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "x-goog-api-key": key()})
    with urllib.request.urlopen(request, timeout=120) as answer:
        return json.load(answer)


def ask(model, voice, text):
    reply = post(f"models/{model}:generateContent", {"contents": [{"parts": [{"text": text}]}], "generationConfig": {
        "responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}})
    return base64.b64decode(reply["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])


def split(x, lines):
    """Cut one recording of several lines at its pauses, choosing the pauses that best fit how long each line is."""
    if len(lines) == 1:
        return [x]
    step = RATE // 50
    quiet = [np.abs(x[i:i + step]).max() < .03 for i in range(0, len(x), step)]
    gaps, start = [], None
    for i, q in enumerate(quiet + [False]):
        if q and start is None:
            start = i
        elif not q and start is not None:
            if i - start >= 6:  # 0.12 seconds
                gaps.append(((start + i) * step // 2, (i - start) / 50))
            start = None
    size = np.array([len(w) + 6 for w in lines], float)
    want = size / size.sum() * len(x)
    ends = [(0, 0)] + gaps + [(len(x), 0)]
    best = {0: (0.0, [0])}  # pause number: (cost, pauses used so far)
    for n, w in enumerate(want):
        found = {}
        for j in range(1, len(ends)):
            if (j == len(ends) - 1) != (n == len(want) - 1):
                continue
            options = [(c + ((ends[j][0] - ends[i][0] - w) / RATE) ** 2 - 2 * ends[j][1], used + [j]) for i, (c, used) in best.items() if i < j]
            if options:
                found[j] = min(options)
        best = found
    if not best:
        raise ValueError(f"{len(lines)} lines but only {len(gaps)} pauses")
    used = best[len(ends) - 1][1]
    parts = [x[ends[i][0]:ends[j][0]] for i, j in zip(used, used[1:])]
    pace = [len(p) / w for p, w in zip(parts, want)]
    if not .4 < min(pace) <= max(pace) < 2.5:
        raise ValueError("could not tell the lines apart")
    trimmed = []
    for p in parts:
        loud = np.nonzero(np.abs(p) > .03)[0]
        trimmed.append(p[max(loud[0] - RATE // 50, 0):loud[-1] + RATE // 12])
    return trimmed


def act(model, voices, said):
    """Lines with an acting note each, from one or two speakers, as one recording."""
    content = [{"type": "text", "text": f"{words} <long pause>", "annotations": [
        {"type": "speech_metadata", "style": STYLES.get(mood, STYLES["calm"]), **({"speaker": name} if len(voices) > 1 else {})}]}
        for name, words, mood in said]
    speech = {"speakers": [{"speaker": n, "voice": v} for n, v in voices.items()]} if len(voices) > 1 else [{"voice": next(iter(voices.values()))}]
    reply = post("interactions", {"model": model, "input": [{"type": "user_input", "content": content}],
                                  "response_format": {"type": "audio"}, "generation_config": {"speech_config": speech}})
    return base64.b64decode([c for step in reply["steps"] if step.get("type") == "model_output"
                             for c in step["content"] if c.get("type") == "audio"][-1]["data"])


def fetch(models, voices, said):
    """One recording for these lines, cut into one sound each; None if no model can give it now."""
    lines = [words for _, words, _ in said]
    path = CACHE / (hashlib.sha1(json.dumps([models[0], voices, said]).encode()).hexdigest()[:16] + ".raw")
    if path.exists():
        return split(decode(path.read_bytes()), lines)
    for model in models:
        for attempt in range(3):
            if time.time() < spent.get(model, 0):
                break
            try:
                # older models: one voice, the words only (with "Say angrily: ..." some read the direction out loud)
                data = act(model, voices, said) if model in ACTING else ask(model, next(iter(voices.values())), "\n\n\n".join(lines))
                parts = split(decode(data), lines)
                CACHE.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                return parts
            except urllib.error.HTTPError as e:
                reply = e.read().decode("utf-8", "replace")
                print(f"{model}: {e.code} {' '.join(reply.split())[:160]}", flush=True)
                wait = re.search(r'"retryDelay": "(\d+)', reply)
                if e.code == 429 and wait and int(wait[1]) <= 65 and attempt < 2:
                    time.sleep(int(wait[1]) + 2)  # the per-minute limit
                    continue
                if e.code == 429:
                    spent[model] = time.time() + 600
                break
            except (OSError, ValueError, KeyError, IndexError) as e:
                print(f"{model}: {e!r}", flush=True)
                if isinstance(e, OSError):
                    time.sleep(20)  # the internet may be down for a moment
    return None


def cast_lines(cast, said):
    """said is [(name, words, mood)] in script order. Returns one sound for each, in the same order."""
    out, names = [None] * len(said), list(dict.fromkeys(n for n, _, _ in said))
    voices = {}
    for n in names:
        pitch = cast[n].get("voice", 1)
        voices[n] = cast[n].get("tts") or ("Charon" if pitch < .75 else "Puck" if pitch < 1.15 else "Fenrir")
    if len(names) == 2:  # one request for the whole video: the free limit is counted in requests
        parts = fetch(ACTING, voices, said)
        if parts:
            return parts
    for name in names:
        mine = [i for i, line in enumerate(said) if line[0] == name]
        parts = fetch(ACTING, {name: voices[name]}, [said[i] for i in mine])
        if not parts:
            raise SystemExit("no voice yet: the free limit is used up or the internet is down")
        for i, sound in zip(mine, parts):
            out[i] = sound
    return out


if __name__ == "__main__":
    tone = (np.sin(np.arange(24000) / 10) * 8000).astype("<i2")
    quiet = np.zeros(24000, "<i2")
    got = decode(np.concatenate([quiet, tone, quiet]).tobytes())
    assert 1 < len(got) / RATE < 1.2 and abs(np.sqrt(np.mean(got ** 2)) - .13) < .03, "trim or level"
    pause = np.zeros(RATE)
    two = np.concatenate([got, pause, got, got])
    assert [round(len(p) / RATE) for p in split(two, ["abcd", "abcdefghij"])] == [1, 2], "split"
    print("ok")
