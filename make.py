"""Turn scripts into animated shorts (1080x1920, with sound). No AI calls.
Scripts with "style": "fight" are 2D anime fights, about 5 minutes each: their format is in the header of fight.py.
The rest of this text is about the 3D comedies.

  python make.py                    render every script in skits/ that has no video yet
  python make.py skits/x.json       render one script again
  python make.py --test             fast self-check of every script

Blender (tools/blender) draws the pictures through scene3d.py, so a video takes
about 20 minutes. A stopped render carries on where it left off.
A script has a hook, a cast and a list of beats played in order. See skits/reaper1.json. Beats:
  {"who", "say"}                 speak, with captions. {"wait": seconds}. {"cam": [x, y, zoom], "t"}
  {"who", "do", "to", "t"}       lean, size, fall, drop, walk, shake
"scene" is home, office, clinic or street. A person has color, x, voice (0.6 deep to 1.4 high), look, z (0.45 is further
back) and maybe "extra": tie, horns or reaper. People stand at x 330 (left) and 780 to 1050 (right); close-ups are
[x, 1000, 1.7], both people [600, 960, 1.05]. A thing has "kind": drill, cake or parcel, and "show": false until it drops.
Short form of a beat, with the camera chosen for you: "bob shock: You did WHAT? +thud" speaks, "bob smug 0.7" only reacts.
Mood and +sfx may be left out. Mix both forms freely.
Any beat can also set "mood" (calm happy shock angry smug evil sleep), "look" (-1 0 1) and "sfx".
Other kinds of videos: one person alone (x 540, "look": 0 talks to the viewer), a narrator nobody sees ("show": false),
three people (x 210, 600, 990, each "s": 1.05). {"card": "1. They say NO", "wait": 1} shows big text at the top for 3
seconds, for lists, adverts and signs. See reaper23 (list), reaper24 (meeting of three) and reaper25 (hardly any talking).
"""
import json
import math
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

import cairo
import numpy as np

import post
import say

W, H, FPS, GROUND = 1080, 1920, 30, 1400
# standard video colours: phones and upload sites can show Blender's full-range pictures too dark or too bright
TV = "scale=out_range=tv:out_color_matrix=bt709,format=yuv420p"
TV_TAGS = ["-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
STEP = 2  # one new 3D picture every two video frames, like stop motion: half the render time
ROOT = Path(__file__).parent
OUT = ROOT / "out"
TAU = 2 * math.pi
MOODS = {"calm", "happy", "shock", "angry", "smug", "evil", "sleep"}
MOVES = {"lean", "size", "fall", "drop", "walk", "shake"}
ROOMS = {"home", "office", "clinic", "street"}
PROPS = {"drill", "cake", "parcel"}
SOUNDS = {"click", "knock", "whistle", "thud", "buzz", "boom", "sting"}
YELLOW, WHITE = (1, .88, .16), (1, 1, 1)


def rgb(h):
    return tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))


def lighten(c, k):
    return tuple(v + (1 - v) * k if k > 0 else v * (1 + k) for v in c)


def read(path):
    """A script with its short-form beats written out: close-ups on the speaker, everyone on each fourth turn."""
    skit = json.loads(path.read_text("utf-8"))
    if skit.get("style") == "fight":
        return skit
    beats, last, turn, x = [], None, 0, {k: a.get("x", 540) for k, a in skit["cast"].items()}
    seen = [k for k, a in skit["cast"].items() if "kind" not in a and a.get("show", True)]
    wide = {1: [540, 960, 1.05], 3: [600, 900, .95]}.get(len(seen), [600, 960, 1.05])
    shot = 0  # beats since the camera last moved: someone alone needs a new view now and then
    for b in skit["beats"]:
        if isinstance(b, str):
            m = re.fullmatch(r"(\w+)(?: ([a-z]+))?(?:: (.+?)| ([\d.]+))(?: \+([a-z]+))?", b)
            assert m and m[1] in x, f"{path.name}: cannot read {b!r}"
            shot += 1
            if m[1] != last or len(seen) == 1 and shot > 3:
                turn, shot = turn + 1, 0
                if not (beats and "cam" in beats[-1]):
                    beats.append({"cam": wide if m[1] not in seen or turn % (2 if len(seen) == 1 else 4) == 0 else [x[m[1]], 1000, 1.65], "t": 0.01})
            last = m[1]
            b = {k: v for k, v in {"who": m[1], "mood": m[2], "say": m[3], "wait": m[4] and float(m[4]), "sfx": m[5]}.items() if v}
        elif b.get("do") == "walk":
            x[b["who"]] = b["to"]
        beats.append(b)
    return {**skit, "beats": beats}


def ease(p):
    return p * p * (3 - 2 * p)


# ---------- timing ----------
def plan(skit):
    """Give every beat a start and an end. Returns (beats, total seconds)."""
    t, beats = 0, []
    for b in skit["beats"]:
        if "say" in b:
            d = len(b["wav"]) / say.RATE + .25 if "wav" in b else max(.75, len(b["say"]) * .066) + .22
        else:
            d = b.get("wait", b.get("t", .3 if "do" in b or "cam" in b else 0))
        beats.append({**b, "at": t, "end": t + d})
        t += d
    return beats, t


def state(skit, beats, t):
    """Everything on screen at time t, worked out from scratch, so any frame can be drawn on its own."""
    cast = {k: {"x": 540, "y": GROUND, "s": 1 if "kind" in v else 1.22, "show": True, "mood": "calm", "look": 0, "lean": 0, "squash": 0,
                "dx": 0, "dy": 0, "rot": 0, "talk": False, **v} for k, v in skit["cast"].items()}
    for k, a in cast.items():
        a["x0"] = skit["cast"][k].get("x", 540)
    cam, line = [540, 960, 1], None
    for b in beats:
        if b["at"] > t:
            break
        p = min((t - b["at"]) / max(b["end"] - b["at"], 1e-6), 1)
        a = cast.get(b.get("who"))
        if a:
            a.update({k: b[k] for k in ("mood", "look") if k in b})
        if "cam" in b:
            q = ease(min((t - b["at"]) / b.get("t", .16), 1))
            cam = [c + (n - c) * q for c, n in zip(cam, b["cam"])]
        if "say" in b and p < 1:
            a["talk"], line = True, (b["say"], p, a)
        do, to = b.get("do"), b.get("to")
        if do == "lean":
            a["lean"] += (to - a["lean"]) * ease(p)
        elif do == "size":
            a["s"] += (to - a["s"]) * ease(p)
        elif do == "walk":
            a["x"] += (to - a["x"]) * p
            a["dy"] = -abs(math.sin(p * math.pi * 3)) * 45
        elif do == "fall":
            a.update(dy=1100 * p * p, rot=.5 * p, show=p < 1)
        elif do == "drop":
            fall = min(p / .6, 1)
            a.update(show=True, dy=-1500 * (1 - fall * fall), squash=.35 * math.sin(math.pi * (p - .6) / .4) if p > .6 else 0)
        elif do == "shake":
            a["dx"] = math.sin(t * 95) * 13 if p < 1 else 0
    return cast, cam, line


# ---------- lettering ----------
def sizes(c, words, px):
    c.set_font_size(px)
    return [c.text_extents(w).x_advance for w in words], c.text_extents(" ").x_advance


def lettering(c, text, y, most, color, highlight, rows, k=1.0):
    """Outlined capitals, as large as fits, centred on y. Words typed in CAPITALS get the highlight colour."""
    words = text.split()
    c.select_font_face("Impact", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
    for px in range(most, 50, -4):
        ws, gap = sizes(c, [w.upper() for w in words], px)
        cuts = [(n, len(words)) for n in range(1, len(words))] if rows == 2 else []
        fits = [cut for cut in [(len(words),)] + cuts
                if max(sum(ws[a:b]) + gap * (b - a - 1) for a, b in zip((0,) + cut, cut)) <= 940]
        if fits:
            break
    # the most even split reads best
    cut = min(fits, key=lambda f: max(sum(ws[a:b]) for a, b in zip((0,) + f, f)))
    if (len(words),) in fits:
        cut = (len(words),)
    c.save(); c.translate(W / 2, y); c.scale(k, k); c.set_line_join(cairo.LINE_JOIN_ROUND)
    for j, (a, b) in enumerate(zip((0,) + cut, cut)):
        x, base = -(sum(ws[a:b]) + gap * (b - a - 1)) / 2, (j - (len(cut) - 1) / 2) * px * 1.12 + px * .38
        for ink in (False, True):
            at = x
            for w, wide in zip(words[a:b], ws[a:b]):
                c.move_to(at, base); c.text_path(w.upper())
                if ink:
                    loud = w.isupper() and len(w.strip(".,?!'")) > 1
                    c.set_source_rgb(*(highlight if loud else color)); c.fill()
                else:
                    c.set_source_rgb(0, 0, 0); c.set_line_width(px * .2); c.stroke()
                at += wide + gap
    c.restore()


def spoken(text, p):
    """The few words being said now, so viewers read along."""
    words, parts, part = text.split(), [], []
    for w in words:
        if part and len(" ".join(part + [w])) > 15:
            parts.append(part); part = []
        part.append(w)
    parts.append(part)
    full, done = len(text), 0
    for q in parts:
        done += len(" ".join(q)) + 1
        if p * (full + 1) <= done:
            break
    return " ".join(q)


def overlay(c, skit, beats, t):
    """The title and captions, on a see-through picture."""
    c.set_operator(cairo.OPERATOR_CLEAR); c.paint(); c.set_operator(cairo.OPERATOR_OVER)
    card = [b["card"] for b in beats if "card" in b and b["at"] <= t < b["at"] + 3]
    if card:
        lettering(c, card[-1], 290, 150, WHITE, YELLOW, 2)
    elif t < 6 or t % 20 < 3:  # after the opening, the title only comes back now and then
        lettering(c, skit["hook"], 290, 150, WHITE, YELLOW, 2, 1 + .2 * max(0, 1 - t / .2) ** 2)
    line = state(skit, beats, t)[2]
    if line:
        text, p, a = line
        col = rgb(a["color"])
        # dark characters need a much lighter caption to stay readable
        lettering(c, spoken(text, p), 1500, 112, lighten(col, .45 if max(col) > .6 else .78), YELLOW, 1)


def pictures(skit, beats, secs, folder):
    """Let Blender draw one picture for every STEP video frames."""
    frames = []
    for i in range(0, int(secs * FPS), STEP):
        t = i / FPS
        cast, cam, _ = state(skit, beats, t)
        shake = sum(max(0, .35 - (t - b["at"])) * 60 for b in beats if b.get("sfx") in ("thud", "boom") and b["at"] <= t)
        frames.append({"t": t, "cast": cast, "cam": cam, "shake": shake})
    plan_text = json.dumps({"scene": skit["scene"], "samples": 4, "size": [720, 1280], "frames": frames})
    look = (ROOT / "scene3d.py").read_text("utf-8")
    old = folder / "plan.json", folder / "look.txt"
    if folder.exists() and [f.read_text("utf-8") if f.exists() else "" for f in old] != [plan_text, look]:
        shutil.rmtree(folder)  # pictures from an older script or look
    folder.mkdir(parents=True, exist_ok=True)
    old[0].write_text(plan_text, "utf-8"); old[1].write_text(look, "utf-8")
    log = subprocess.run([ROOT / "tools/blender/blender.exe", "-b", "--python-exit-code", "1", "-P", ROOT / "scene3d.py", "--", folder],
                         capture_output=True, text=True, errors="replace",
                         creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS)  # keeps the laptop usable
    done = len(list(folder.glob("[0-9]*.jpg")))
    if log.returncode or done != len(frames):
        raise SystemExit(f"Blender stopped at picture {done} of {len(frames)}\n{log.stdout[-1500:]}{log.stderr[-1500:]}")


# ---------- sound ----------
def tone(freqs, secs, wavef=np.sin):
    n = int(secs * 44100)
    f = np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(freqs)), freqs)
    return wavef(TAU * np.cumsum(f) / 44100)


def effect(name, rng):
    noise = lambda s: rng.uniform(-1, 1, int(s * 44100))
    fade = lambda x, k: x * np.exp(-np.arange(len(x)) / 44100 * k)
    if name == "click":
        return fade(tone([900, 300], .09), 40) * .8
    if name == "knock":
        hit = np.concatenate([fade(tone([210, 90], .09), 45), np.zeros(4400)])
        return np.tile(hit, 3) * 1.1
    if name == "whistle":
        return tone([1500, 280], .6) * .28
    if name == "thud":
        return fade(tone([150, 45], .35), 12) + fade(noise(.35), 40) * .3
    if name == "buzz":
        return np.sign(tone([95, 120, 90], .6)) * .13
    if name == "boom":
        return fade(tone([110, 30], 1), 4) + fade(np.convolve(noise(1), np.ones(24) / 8, "same"), 5) * .7
    return sum(fade(tone([f, f * .97], 1.1), 2.6) for f in (110, 116.5, 233)) * .3  # sting


def soundtrack(skit, beats, secs, path):
    rng = np.random.default_rng(1)
    mix = np.zeros(int(secs * 44100))

    def put(w, t):
        a = int(t * 44100)
        w = w[:max(len(mix) - a, 0)]
        mix[a:a + len(w)] += w

    minor = skit["scene"] == "street"
    tune = [0, 7, 3 if minor else 4, 7, -4 if minor else 5, 3 if minor else 9, -2 if minor else 7, 2 if minor else 11]
    for i in range(int(secs / .28)):  # quiet plucked background
        x = np.arange(int(.22 * 44100)) / 44100
        f = (98 if minor else 131) * 2 ** (tune[i % 8] / 12)
        put((np.sin(TAU * f * x) + .4 * np.sin(TAU * 2 * f * x)) * np.exp(-x * 17) * .13, i * .28)
    for b in beats:
        if "say" in b:
            put(b["wav"], b["at"])
        if "sfx" in b:
            put(effect(b["sfx"], rng) * .8, b["at"])
    assert np.isfinite(mix).all(), "broken sound"
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(44100)
        f.writeframes((np.tanh(mix * 1.5) * 28000).astype("<i2").tobytes())


# ---------- output ----------
def render(skit, path):
    if skit.get("style") == "fight":
        return fight.render(skit, path)
    said = [b for b in skit["beats"] if "say" in b]  # voices first: they decide the timing and can fail
    for b, wav in zip(said, say.cast_lines(skit["cast"], [(b["who"], b["say"], b.get("mood", "calm")) for b in said])):
        b["wav"] = wav
    beats, secs = plan(skit)
    folder = OUT / "frames" / path.stem
    pictures(skit, beats, secs, folder)
    with tempfile.TemporaryDirectory() as tmp:
        sound = Path(tmp) / "a.wav"
        soundtrack(skit, beats, secs, sound)
        enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-framerate", str(FPS / STEP), "-i", str(folder / "%05d.jpg"),
                                "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(sound),
                                "-filter_complex", f"[0:v]fps={FPS},scale={W}:{H}:flags=lanczos,format=gbrp[a];[a][1:v]overlay=format=gbrp:alpha=premultiplied,{TV}[v]",
                                "-map", "[v]", "-map", "2:a", *TV_TAGS, "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
                                "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(path)], stdin=subprocess.PIPE)
        img = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
        c = cairo.Context(img)
        for i in range(int(secs * FPS)):
            overlay(c, skit, beats, i / FPS)
            img.flush()
            enc.stdin.write(img.get_data())
        enc.stdin.close()
        if enc.wait():
            raise SystemExit("ffmpeg failed")
    review(path, secs)
    shutil.rmtree(folder)


def review(path, secs):
    """Stop on faults a program can see, and put 12 moments in one small picture for the rest."""
    say = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-vf",
                          f"fps={12 / secs},scale=200:-1,tile=6x2", "-frames:v", "1", "-update", "1", "-y", str(path.with_suffix(".jpg")),
                          "-map", "0:a", "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True, errors="replace").stderr
    m, s = re.search(r"Duration: 00:(\d+):([\d.]+)", say).groups()
    length, loud = int(m) * 60 + float(s), float(re.search(r"mean_volume: ([-\d.]+)", say)[1])
    assert abs(length - secs) < .5 and length > 61, f"{path.name}: {length}s long, planned {secs:.1f}s"
    assert -24 < loud < -10, f"{path.name}: sound level {loud} dB"
    assert "yuv420p(tv, bt709" in say, f"{path.name}: wrong colours"


def save(source):
    skit = read(source)
    check(skit, source.name)
    OUT.mkdir(exist_ok=True)
    render(skit, OUT / f"{source.stem}.mp4")
    info = {"title": f"{skit['hook']} #shorts", "caption": f"{skit['caption']} {skit['tags']}", "approved": False, "posted": {}}
    # written last: a .json without its video would look ready to post
    (OUT / f"{source.stem}.json").write_text(json.dumps(info, indent=1), "utf-8")
    print(f"out/{source.stem}.mp4 passed the checks, now look at out/{source.stem}.jpg", flush=True)


def check(skit, name):
    """Scripts may come from a free model, so catch mistakes before spending a minute on rendering."""
    if skit.get("style") == "fight":
        return fight.check(skit, name)
    beats, secs = plan(skit)
    # TikTok only pays for videos over one minute; YouTube Shorts end at three
    assert 62 <= secs <= 170, f"{name}: {secs:.0f}s long, should be 62-170s"
    assert skit["scene"] in ROOMS and {a.get("kind", "drill") for a in skit["cast"].values()} <= PROPS, f"{name}: room or prop"
    assert len(skit["hook"]) <= 40, f"{name}: hook too long"
    for b in beats:
        assert len(b.get("card", "")) <= 40, f"{name}: card too long in {b}"
        assert "who" not in b or b["who"] in skit["cast"], f"{name}: unknown character in {b}"
        assert b.get("mood", "calm") in MOODS and b.get("do", "lean") in MOVES and b.get("sfx", "click") in SOUNDS, f"{name}: {b}"
    return secs


def test():
    c = cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H))
    for f in sorted((ROOT / "skits").glob("*.json")):
        skit = read(f)
        secs = check(skit, f.name)
        if skit.get("style") == "fight":
            for k in range(6):
                fight.draw(c, fight.Fight(skit), secs * k / 6)
            print("ok", f.stem, f"{secs:.0f}s")
            continue
        for k in range(12):
            overlay(c, skit, plan(skit)[0], secs * k / 12)
        print("ok", f.stem, f"{secs:.0f}s")


if __name__ == "__main__":
    sys.modules["make"] = sys.modules["__main__"]  # fight.py imports this file
    import fight
    if sys.argv[1:] == ["--test"]:
        test()
    elif len(sys.argv) == 2 and sys.argv[1].endswith(".json"):
        save(Path(sys.argv[1]))
    elif len(sys.argv) == 1:
        if (ROOT / "PAUSED").exists():
            raise SystemExit("paused: delete the PAUSED file to render again")
        lock = socket.socket()
        try:
            lock.bind(("127.0.0.1", 47613))  # held while this runs: two renders at once would mix up their pictures
        except OSError:
            raise SystemExit("already rendering")
        post.sweep()
        for f in sorted((ROOT / "skits").glob("*.json"), key=post.oldest_first):
            if not (OUT / f"{f.stem}.json").exists():
                try:  # one bad episode must not block the ones after it
                    save(f)
                except (SystemExit, Exception) as e:
                    print(f"{f.stem} FAILED: {e!r}", flush=True)
    else:
        print(__doc__)
