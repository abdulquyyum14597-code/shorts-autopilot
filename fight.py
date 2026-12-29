"""Turn short fight scripts into 2D anime-style shorts: ink lines, two-tone shading, impact frames. No AI calls, no Blender.

  python fight.py skits/x.json 3 7.5 20     draw those seconds into out/still.jpg, to check a look quickly
make.py renders and checks these scripts like any other: they have "style": "fight". See skits/reaper26.json.

"scene": ridge, city, snow, desert, volcano, bridge, dojo or forest. Two people in "cast", the first starts on the left:
  hair spiky long tail bald bob hood, "hc" hair colour, skin, top, trim, pants, aura (energy and caption colour), voice,
  and maybe "weapon": sword or staff, "beard", "scar", "coat": true, "size": 1 (0.8 small, 1.3 giant).
Beats, NAME is a key of the cast:
  "NAME: words"  close-up, speaking. Add a face: "NAME angry: words" (calm angry smug shock happy)
  "NAME punch" kick upper slash heavy    a strike. End with "block" or "dodge" to make it fail: "NAME kick dodge"
  "NAME combo 6"      a fast exchange of 6 strikes      "NAME slam"    from the air into the ground
  "NAME beam" giant   energy ray, huge energy fist. May end with "block"
  "NAME charge"       aura and floating stones          "NAME warp"    vanish and appear behind the other
  "NAME stand 1.5"    or guard kneel down pray point laugh back, held for some seconds
  "clash" (weapons or fists locked), "final" (both run past each other, silence, the second one named falls: "NAME final" wins)
  {"card": "Round TWO", "wait": 1}   big text at the top
"""
import json
import math
import random
import subprocess
import sys
import tempfile
import wave
from functools import lru_cache
from pathlib import Path

import cairo
import numpy as np

import make
import say
from make import FPS, H, TAU, TV, TV_TAGS, W, WHITE, YELLOW, lighten, rgb

INK = (.06, .04, .09)
# lean, head, front arm (shoulder, elbow), back arm, front leg (hip, knee), back leg. Degrees, forward is positive.
POSES = {
    "stand": (3, 0, 12, 16, -12, 22, 10, 6, -12, 4), "guard": (14, -8, 52, 82, 28, 105, 38, 42, -30, 22),
    "run1": (42, -30, -58, 20, -78, 12, 70, 62, -42, 38), "run2": (42, -30, -72, 14, -60, 20, -40, 45, 66, 70),
    "wind": (-14, 6, 48, 60, -62, 95, 34, 40, -32, 14), "punch": (30, -20, -30, 95, 92, 0, 50, 52, -46, 4),
    "kick0": (-10, 0, 40, 80, -30, 80, 85, 110, -8, 16), "kick": (-38, 28, -28, 55, 45, 60, 98, 2, -12, 12),
    "upper0": (38, -20, 20, 60, -40, 80, 62, 84, -24, 62), "upper": (-12, -18, 172, 4, -36, 60, 28, 20, -22, 8),
    "slash0": (-16, 4, 150, 50, 165, 30, 36, 40, -34, 14), "slash": (36, -20, 38, 8, 48, 4, 56, 60, -48, 4),
    "block": (-6, 8, 78, 98, 92, 82, 34, 40, -36, 12), "hurt": (-34, -26, 62, 18, 76, 10, 24, 12, -4, 34),
    "fly": (-72, -20, 70, 14, 88, 8, 62, 26, 40, 40), "air": (18, -12, 60, 60, -50, 60, 84, 112, 8, 78),
    "slam": (58, -36, 160, 10, 148, 20, 20, 60, -30, 70), "power": (-8, -10, 38, 62, -44, -50, 32, 30, -34, 22),
    "cast": (18, -14, 90, 2, 84, 8, 46, 48, -42, 6), "dodge": (-46, 24, 20, 60, -20, 50, 44, 40, -20, 40),
    "kneel": (26, 18, 40, 40, 6, 20, 86, 92, 2, 88), "down": (-88, 0, -20, 10, 20, 10, 88, 6, 80, 12),
    "pray": (0, 6, 40, 112, 34, 120, 12, 6, -14, 4), "point": (6, -4, 92, 0, -22, 90, 22, 14, -20, 6),
    "laugh": (-18, -22, 34, 100, -30, 95, 16, 8, -16, 6), "back": (4, 4, 6, 10, -8, 16, 12, 6, -10, 4),
}
HOLDS = {"stand", "guard", "kneel", "down", "pray", "point", "laugh", "back"}
STRIKES = {"punch": "wind", "kick": "kick0", "upper": "upper0", "slash": "slash0", "heavy": "wind"}
MOVES = HOLDS | set(STRIKES) | {"combo", "slam", "beam", "giant", "charge", "warp", "clash", "final"}
FACES = {"calm", "angry", "smug", "shock", "happy"}
HAIR = {"spiky", "long", "tail", "bald", "bob", "hood"}
# sky top and bottom, far hills, near hills, ground, ground lines, what stands behind, weather
SCENES = {
    "ridge": ("#1f6fd6", "#a9dcf7", "#5f93b8", "#2f6b46", "#8d8272", "#5b5148", "temple", "leaf"),
    "city": ("#0d1036", "#6a3f8f", "#2a2a5c", "#1b1b40", "#4a4a68", "#2d2d48", "towers", "rain"),
    "snow": ("#6f93c4", "#e6f0fa", "#a9c0da", "#6b86a8", "#e9f1fa", "#b4c6dc", "pines", "snow"),
    "desert": ("#d9552e", "#ffd27a", "#b45a3c", "#8f4030", "#dca565", "#b07b45", "rocks", "dust"),
    "volcano": ("#1c0a14", "#a8281c", "#45141c", "#2a0d14", "#3b2a30", "#ff6a20", "rocks", "ember"),
    "bridge": ("#e58fae", "#ffe6d0", "#b58ab8", "#7a5a94", "#9b4a3e", "#6b2d2a", "gate", "petal"),
    "dojo": ("#3a2416", "#7a4e2b", "#54341f", "#2c1a10", "#b98a52", "#8a6236", "hall", "dust"),
    "forest": ("#0f3b33", "#9fd9a0", "#2f7a5a", "#174a38", "#4e6b3c", "#34502c", "bamboo", "leaf"),
}
EDGE = 780  # fighters stay within this distance of the middle


def noise(*seed):
    return random.Random(repr(seed))


def ink(c, color, a=1.0):
    c.set_source_rgba(*color, a)


def poly(c, pts):
    c.move_to(*pts[0])
    for p in pts[1:]:
        c.line_to(*p)
    c.close_path()


# ---------- script to timeline ----------
class Fight:
    """Every beat becomes keys (where a fighter is and in which pose), effects, camera shots and sounds."""

    def __init__(self, skit, wavs=()):
        """wavs are the spoken lines in order; without them, line lengths are estimated."""
        wavs = iter(wavs)
        self.skit, self.t = skit, 0.0
        self.a, self.b = skit["cast"]
        self.keys = {self.a: [(0, -260, 0, "stand", 1, "snap", 0)], self.b: [(0, 260, 0, "stand", -1, "snap", 0)]}
        self.fx, self.shots, self.sfx, self.says, self.cards, self.voices = [], [(0, "two", None)], [], [], [], []
        self.rng = noise(skit["hook"])
        for b in skit["beats"]:
            if isinstance(b, dict):
                self.cards.append((self.t, b["card"]))
                self.sfx.append((self.t, "drum"))
                self.t += b.get("wait", 1)
                continue
            head, _, words = b.partition(": ")
            p = head.split()
            if words:
                face = p[1] if len(p) > 1 else "calm"
                assert p[0] in self.keys and face in FACES, f"cannot read {b!r}"
                wav = next(wavs, None)
                d = len(wav) / 44100 + .35 if wav is not None else max(1.1, len(words) * .062) + .3
                self.says.append((self.t, self.t + d, p[0], words, face))
                self.voices.append((self.t + .08, wav))
                self.shot("face", p[0]); self.t += d; self.shot("two")
                continue
            if p[0] in ("clash", "final"):
                p = [self.a] + p
            assert p[0] in self.keys and len(p) > 1 and p[1] in MOVES, f"cannot read {b!r}"
            self.move(p[0], p[1], p[2] if len(p) > 2 else None)
        self.secs = self.t + .3

    def last(self, who):
        return self.keys[who][-1]

    def other(self, who):
        return self.b if who == self.a else self.a

    def key(self, who, dt, pose, x=None, h=None, how="snap", face=None, spin=None):
        """Reach this pose dt seconds after now."""
        o = self.last(who)
        x = o[1] if x is None else max(-EDGE, min(EDGE, x))
        self.keys[who].append((max(self.t + dt, o[0] + .001), x, o[2] if h is None else h, pose, face or o[4], how, o[6] if spin is None else spin))

    def hold(self, who):
        """Stay as you are until now, so the next key starts from here."""
        o = self.last(who)
        if o[0] < self.t:
            self.keys[who].append((self.t,) + o[1:])

    def shot(self, kind, who=None):
        self.shots.append((self.t, kind, who))

    def add(self, kind, dt, secs, **k):
        self.fx.append({"kind": kind, "at": self.t + dt, "secs": secs, "seed": len(self.fx), **k})

    def noise(self, name, dt=0.0):
        self.sfx.append((self.t + dt, name))

    def turn(self, who):
        """Face the other fighter."""
        for w in (who, self.other(who)):
            side = 1 if self.last(self.other(w))[1] >= self.last(w)[1] else -1
            o = self.last(w)
            if o[4] != side:
                self.keys[w].append((max(self.t, o[0] + .001),) + o[1:4] + (side,) + o[5:])

    def near(self, who, gap=350):
        """Run up to the other one first when too far away."""
        o = self.other(who); self.hold(who); self.hold(o); self.turn(who)
        x, y, side = self.last(who)[1], self.last(o)[1], self.last(who)[4]
        if self.last(who)[3] in ("down", "kneel"):
            self.key(who, .2, "guard", h=0, spin=0); self.t += .2
        if abs(x - y) > gap + 60 or abs(self.last(who)[2] - self.last(o)[2]) > 60:
            d = min(.16 + abs(x - y) / 4200, .4)
            self.key(who, .05, "run1", h=self.last(who)[2]); self.key(who, d, "run2", y - side * gap, self.last(o)[2], "lin")
            self.add("dust", 0, .5, x=x, h=0, n=6); self.add("lines", 0, d, side=side); self.add("ghost", 0, d + .1, who=who)
            self.noise("whoosh"); self.t += d
        return o, side

    def hit(self, who, o, side, power, dt=0.0):
        """What the eye reads as the blow: flash, ink frame, lines, shake, stones."""
        x, h = self.last(o)[1] - side * 40, self.last(o)[2] + 400
        self.add("spark", dt, .28 + power * .1, x=x, h=h, who=who, n=9 + power * 7)
        self.add("shake", dt, .2 + power * .15, n=10 + power * 16)
        if power > 1:
            self.add("ink", dt, .1, x=x, h=h, who=who); self.add("ring", dt, .45, x=x, h=h, who=who)
        self.noise(("tap", "hit", "boom")[power], dt)

    def crater(self, x, dt=0.0, n=16):
        self.add("crater", dt, 99, x=x); self.add("rocks", dt, 1.3, x=x, n=n); self.add("dust", dt, .9, x=x, h=0, n=12)
        self.add("shake", dt, .5, n=34); self.noise("boom", dt)

    def strike(self, who, kind, end, wind=.13, stop=.12):
        o, side = self.near(who)
        x, y = self.last(who)[1], self.last(o)[1]
        power = {"heavy": 2, "slash": 1}.get(kind, 1)
        self.key(who, wind, STRIKES[kind], x - side * 30)
        self.key(who, wind + .06, "punch" if kind == "heavy" else kind, y - side * (370 if kind == "slash" else 305), how="in")
        self.add("arc", wind + .01, .17, who=who, move=kind)
        self.noise("swing", wind - .04)
        self.t += wind + .06
        if end == "dodge":
            self.key(o, .1, "dodge", y + side * 130); self.add("ghost", 0, .25, who=o); self.t += .3
        elif end == "block":
            self.key(o, .02, "block"); self.hit(who, o, side, 0)
            self.key(o, stop + .02, "block"); self.key(o, stop + .22, "block", y + side * 90); self.add("dust", stop, .4, x=y, h=0, n=4)
            self.noise("clang" if "weapon" in self.skit["cast"][who] else "tap"); self.t += stop + .2
        else:
            self.hit(who, o, side, power)
            self.key(o, .02, "hurt"); self.key(o, stop + .02, "hurt")
            if kind == "upper":
                self.key(o, stop + .4, "fly", y + side * 120, 620, spin=-side * 40); self.key(o, stop + .5, "fly", h=640); self.t += stop + .5
            elif kind == "heavy":
                far = y + side * 760
                self.shot("two"); self.add("lines", stop, .4, side=side)
                self.key(o, stop + .32, "fly", far, 90, "lin"); self.key(o, stop + .5, "kneel", far + side * 60, 0)
                self.t += stop + .32; self.crater(max(-EDGE, min(EDGE, far)), n=9); self.t += .45
            else:
                self.key(o, stop + .2, "hurt", y + side * 120); self.t += stop + .22
        self.key(who, .1, "guard", h=self.last(who)[2])
        if self.last(o)[2] == 0:
            self.key(o, .16, "guard")

    def move(self, who, do, arg):
        r = self.rng
        if do in HOLDS:
            d = float(arg or 1)
            self.hold(who)
            if do not in ("down", "back"):
                self.turn(who)
            face = -self.last(who)[4] if do == "back" else None
            self.key(who, min(.3, d), do, h=0, how="ease", face=face, spin=0)
            if do in ("point", "laugh", "pray", "back"):
                self.shot("on", who)
            self.t += d
            self.shot("two")
        elif do in STRIKES:
            self.shot(r.choice(["two", "two", "close", "tilt"])); self.strike(who, do, arg); self.t += .16
        elif do == "combo":
            self.near(who); self.shot("close")
            now, n = who, int(arg or 6)
            for i in range(n):
                kind = r.choice(["punch", "kick", "slash"] if "weapon" in self.skit["cast"][now] else ["punch", "kick", "punch"])
                self.strike(now, kind, "block" if i < n - 1 and r.random() < .6 else "dodge" if i < n - 1 and r.random() < .4 else None, .07, .05)
                self.t -= .06
                if r.random() < .45:
                    now = self.other(now)
                if i == n // 2:
                    self.shot(r.choice(["tilt", "low"]))
            self.t += .1
        elif do == "slam":
            o = self.other(who); self.hold(who); self.hold(o); self.turn(who)
            y, side = self.last(o)[1], self.last(who)[4]
            self.shot("low"); self.add("dust", 0, .5, x=self.last(who)[1], h=0, n=7); self.noise("whoosh")
            up = max(self.last(o)[2] + 160, 760)
            self.key(who, .3, "air", y - side * 150, up); self.key(who, .45, "slam", h=up + 20); self.t += .45
            self.key(who, .1, "slam", y - side * 70, max(self.last(o)[2], 0) + 30, "in"); self.add("ghost", 0, .2, who=who); self.t += .1
            self.hit(who, o, side, 2)
            self.key(o, .1, "hurt"); self.key(o, .22, "down", y, 0, "in", spin=0); self.t += .22
            self.crater(y, n=22); self.shot("two"); self.key(who, .3, "guard", y - side * 330, 0); self.t += .75
            self.key(o, .3, "kneel", how="ease"); self.t += .35
        elif do in ("beam", "giant"):
            o = self.other(who); self.hold(who); self.hold(o); self.turn(who)
            y, side = self.last(o)[1], self.last(who)[4]
            if abs(self.last(who)[1] - y) < 620:
                self.key(who, .25, "air", y - side * 760, 120); self.key(who, .35, "guard", h=0); self.noise("whoosh"); self.t += .35
                self.key(o, .1, "guard", h=0)
            self.shot("on", who); self.key(who, .2, "wind" if do == "beam" else "pray"); self.add("aura", 0, 1.9, who=who, n=1.2); self.noise("charge"); self.t += .75
            self.shot("wide"); self.key(who, .08, "cast"); self.t += .08
            self.add(do, 0, 1.05, who=who, side=side, x=self.last(who)[1], to=y, block=arg == "block"); self.noise("beam")
            wait = .16 if do == "beam" else .34
            self.t += wait; self.add("shake", 0, .8, n=26); self.hit(who, o, side, 2)
            if arg == "block":
                self.key(o, .05, "block"); self.key(o, .7, "block", y + side * 260, how="ease"); self.t += .75
            else:
                self.key(o, .1, "hurt"); self.key(o, .55, "fly", y + side * 600, 140, "lin"); self.t += .55
                self.crater(self.last(o)[1]); self.key(o, .2, "down", h=0); self.t += .7; self.key(o, .3, "kneel", how="ease"); self.t += .3
            self.key(who, .2, "guard"); self.shot("two")
        elif do == "charge":
            self.hold(who); self.turn(who); self.shot("on", who)
            self.key(who, .15, "power"); self.add("aura", 0, 1.8, who=who, n=1.6); self.add("aura", 1.7, 8, who=who, n=.4);  # stays lit for a while
            self.add("float", .1, 1.5, x=self.last(who)[1])
            self.add("shake", .1, 1.4, n=9); self.noise("charge"); self.t += .9; self.shot("low"); self.t += .9; self.shot("two")
        elif do == "warp":
            o = self.other(who); self.hold(who); self.hold(o); self.turn(who)
            x, y, side = self.last(who)[1], self.last(o)[1], self.last(who)[4]
            self.add("streak", 0, .25, x=x, to=y + side * 200); self.add("gone", 0, .22, who=who); self.noise("warp")
            self.key(who, .2, "guard", y + side * 200, self.last(o)[2], "in"); self.t += .22
            self.key(who, .01, "guard", face=-side); self.t += .3
        elif do == "clash":
            a, b = self.a, self.b
            self.hold(a); self.hold(b); self.turn(a)
            mid, side = (self.last(a)[1] + self.last(b)[1]) / 2, self.last(a)[4]
            self.shot("two")
            for w, s in ((a, side), (b, -side)):
                self.key(w, .05, "run1"); self.key(w, .28, "slash" if "weapon" in self.skit["cast"][w] else "punch", mid - s * 235, 0, "in")
                self.add("ghost", 0, .35, who=w)
            self.add("lines", 0, .28, side=side); self.noise("whoosh"); self.t += .28; self.shot("close")
            self.add("shake", 0, 1, n=20); self.noise("clang"); self.add("ink", 0, .1, x=mid, h=400, who=a)
            for i in range(6):
                self.add("spark", i * .16, .25, x=mid, h=420, who=(a, b)[i % 2], n=12); self.noise("tap", i * .16)
            self.add("ring", .95, .5, x=mid, h=400, who=a); self.noise("boom", .95); self.t += .97; self.shot("two")
            for w, s in ((a, side), (b, -side)):
                self.key(w, .01, self.last(w)[3]); self.key(w, .3, "block", mid - s * 420, 0); self.key(w, .5, "guard")
            self.crater(mid, n=10); self.t += .6
        elif do == "final":
            o = self.other(who); self.hold(who); self.hold(o); self.turn(who)
            x, y, side = self.last(who)[1], self.last(o)[1], self.last(who)[4]
            mid = (x + y) / 2
            for w, s in ((who, side), (o, -side)):
                self.key(w, .3, "guard", mid - s * 420, 0); self.key(w, .9, "wind" if w == o else "slash0", mid - s * 420)
            self.shot("wide"); self.t += .9
            for w, s in ((who, side), (o, -side)):
                self.key(w, .05, "run1"); self.key(w, .22, "slash" if "weapon" in self.skit["cast"][w] else "punch", mid + s * 380, 0, "lin")
            self.add("lines", 0, .22, side=side); self.noise("whoosh"); self.t += .16
            self.add("cut", 0, .75, who=who); self.noise("cut"); self.t += .75
            self.t += .9; self.noise("boom")
            self.add("spark", 0, .5, x=mid - side * 380, h=420, who=who, n=26); self.add("ring", 0, .5, x=mid - side * 380, h=400, who=who)
            self.hold(o); self.key(o, .3, "kneel", how="ease"); self.key(o, .9, "kneel"); self.key(o, 1.1, "down", how="in"); self.t += 1.1
            self.add("dust", 0, .8, x=mid - side * 380, h=0, n=10); self.noise("hit")
            self.hold(who); self.key(who, .4, "stand", how="ease"); self.t += .6

    def at(self, who, t):
        """Place, height, pose angles, facing and spin of a fighter at time t, plus speed for hair and cloth."""
        ks = self.keys[who]
        i = max(next((i for i, k in enumerate(ks) if k[0] > t), len(ks)) - 1, 0)
        k, n = ks[i], ks[min(i + 1, len(ks) - 1)]
        p = min(max((t - k[0]) / max(n[0] - k[0], 1e-6), 0), 1) if n is not k else 0
        q = {"snap": 1 - (1 - p) ** 4, "in": p ** 2.5, "lin": p}.get(n[5], make.ease(p))
        mix = lambda u, v: u + (v - u) * q
        pose = [mix(u, v) for u, v in zip(POSES[k[3]], POSES[n[3]])]
        if q == 0 or q == 1 or k[3] == n[3]:  # breathing
            pose[0] += math.sin(t * 3.2 + len(who)) * 1.6
            pose[2] += math.sin(t * 3.2) * 2
        moving = p < 1 and n is not k
        return {"x": mix(k[1], n[1]), "h": mix(k[2], n[2]), "pose": pose, "side": k[4], "spin": mix(k[6], n[6]),
                "vx": (n[1] - k[1]) / max(n[0] - k[0], .05) if moving else 0, "name": n[3] if q > .5 else k[3]}

    def camera(self, t):
        start, kind, who = [s for s in self.shots if s[0] <= t][-1]
        back = [max(start, t + .08 - i * .05) for i in range(5)]
        spots = [(self.at(self.a, u), self.at(self.b, u)) for u in back]
        mean = lambda f: sum(f(a, b) for a, b in spots) / len(spots)
        mid, gap = mean(lambda a, b: (a["x"] + b["x"]) / 2), mean(lambda a, b: abs(a["x"] - b["x"]))
        high = mean(lambda a, b: (a["h"] + b["h"]) / 2)
        z, y, rot = min(1.3, 900 / (gap + 430)), high * .8 + 330, 0
        if kind == "on":
            i = 0 if who == self.a else 1
            mid, high = mean(lambda *s: s[i]["x"]), mean(lambda *s: s[i]["h"])
            z, y = 1.5 + (t - start) * .12, high + 400
        elif kind == "close":
            z, y = min(1.65, z * 1.3), y + 60
        elif kind == "tilt":
            z, rot = z * 1.12, .13 * (1 if int(start * 10) % 2 else -1)
        elif kind == "low":
            z, y, rot = z * 1.05, y + 130, -.07
        elif kind == "wide":
            z = min(z, .85)
        return mid, y, z * (1 + min(t - start, 2) * .015), rot


# ---------- fighters ----------
def limb(c, pts, widths, color, line=5.0):
    """A tapered arm or leg: ink outline, shade, then the lit side."""
    def shape(grow, dx=0.0, dy=0.0, k=1.0):
        for (x, y), w in zip(pts, widths):
            c.new_sub_path(); c.arc(x + dx, y + dy, max(w * k + grow, .5), 0, TAU); c.fill()
        for (p, w), (q, v) in zip(zip(pts, widths), zip(pts[1:], widths[1:])):
            d = math.hypot(q[0] - p[0], q[1] - p[1]) or 1
            nx, ny, w, v = -(q[1] - p[1]) / d, (q[0] - p[0]) / d, w * k + grow, v * k + grow
            poly(c, [(p[0] + nx * w + dx, p[1] + ny * w + dy), (q[0] + nx * v + dx, q[1] + ny * v + dy),
                     (q[0] - nx * v + dx, q[1] - ny * v + dy), (p[0] - nx * w + dx, p[1] - ny * w + dy)]); c.fill()
    ink(c, INK); shape(line)
    ink(c, lighten(color, -.34)); shape(0)
    m = max(widths) * .2
    ink(c, color); shape(0, m, -m, .74)


def body(c, pts, color, line=5.0, light=(10, -8)):
    """A flat shape with an outline and a lit part."""
    poly(c, pts); ink(c, INK); c.set_line_width(line * 2); c.set_line_join(cairo.LINE_JOIN_ROUND); c.stroke_preserve()
    ink(c, lighten(color, -.34)); c.fill()
    c.save(); poly(c, pts); c.clip(); c.translate(*light); poly(c, pts); ink(c, color); c.fill(); c.restore()


def head(c, p, face, t, wind, line, talk=0.0):
    """Three-quarter view looking right, chin at y 66, top at y -68. wind pushes the hair to the left."""
    skin, hair = rgb(p["skin"]), rgb(p.get("hc", "#222222"))
    dark, kind, sway = lighten(skin, -.3), p["hair"], math.sin(t * 7) * 5
    c.set_line_join(cairo.LINE_JOIN_ROUND); c.set_line_cap(cairo.LINE_CAP_ROUND)

    def shape(pts, color, lit=(6, -6)):
        body(c, pts, color, line, lit)

    blow = lambda x, y, k=1.0: (x - wind * 26 * k + sway * k, y - abs(wind) * 8 * k)
    if kind == "long":
        shape([(-30, -60), blow(-78, -10, .4), blow(-104, 80), blow(-84, 128, 1.4), blow(-70, 92), blow(-52, 138, 1.3), blow(-40, 90), (-8, 40)], lighten(hair, -.2))
    elif kind == "tail":
        shape([(-34, -46), blow(-86, -66, .5), blow(-140, -26), blow(-176, 46, 1.5), blow(-122, 22), blow(-104, 40, 1.2), (-40, -14)], hair)
    elif kind == "bob":
        shape([(-20, -70), (-62, -40), (-66, 20), blow(-60, 62, .4), (-14, 50)], lighten(hair, -.2))
    elif kind == "hood":
        shape([(30, -84), (-30, -88), (-74, -40), (-72, 40), (-50, 86), (20, 80)], hair)
    # face
    def outline():
        c.move_to(-38, -26); c.curve_to(-40, 10, -34, 30, -26, 40); c.curve_to(-12, 56, 2, 68, 14, 67)
        c.curve_to(26, 64, 38, 40, 42, 20); c.curve_to(48, 0, 46, -30, 40, -48); c.curve_to(20, -76, -30, -74, -38, -26); c.close_path()
    ink(c, dark); c.new_sub_path(); c.save(); c.translate(-38, 4); c.scale(9, 15); c.arc(0, 0, 1, 0, TAU); c.restore(); c.fill_preserve()
    ink(c, INK); c.set_line_width(line); c.stroke()
    outline(); ink(c, INK); c.set_line_width(line * 2); c.stroke_preserve(); ink(c, skin); c.fill()
    c.save(); outline(); c.clip(); ink(c, dark)
    poly(c, [(-60, -80), (-14, -80), (-20, -20), (-16, 20), (-2, 44), (30, 62), (30, 90), (-60, 90)]); c.fill()
    poly(c, [(-60, -80), (60, -80), (60, -34), (30, -28), (12, -34), (-6, -26), (-60, -30)]); c.fill()
    c.restore()
    # eyes: far one first. Each is drawn around its own middle, with the nose on the inner side
    wide, slant = {"shock": (13, -1), "angry": (7.5, 6), "smug": (5.5, 3), "happy": (6, 0)}.get(face, (8.5, 3))
    blink = t % 2.7 < .09
    for x, w, inner in ((31, 9, -1), (1, 14, 1)):
        if blink or face == "happy":
            ink(c, INK); c.set_line_width(line * 1.3); c.move_to(x - w, 0); c.curve_to(x - w / 2, -7, x + w / 2, -7, x + w, 0); c.stroke()
        else:
            tilt = slant * inner * .5
            c.move_to(x - w, -tilt); c.curve_to(x - w * .4, -wide - tilt, x + w * .5, -wide + tilt, x + w, tilt)
            c.curve_to(x + w * .4, wide * .8 + tilt, x - w * .4, wide * .8 - tilt, x - w, -tilt)
            ink(c, WHITE); c.fill_preserve(); c.save(); c.clip()
            r = 3.2 if face == "shock" else wide * .82
            ink(c, lighten(rgb(p["aura"]), -.15)); c.arc(x + 2, 0, r, 0, TAU); c.fill()
            ink(c, INK); c.arc(x + 2, 0, r * .45, 0, TAU); c.fill(); ink(c, WHITE); c.arc(x + 4, -2.2, r * .26, 0, TAU); c.fill(); c.restore()
            ink(c, INK); c.set_line_width(line * 1.5)
            c.move_to(x - w - 2, -tilt); c.curve_to(x - w * .4, -wide - tilt - 1, x + w * .5, -wide + tilt - 1, x + w + 1, tilt); c.stroke()
        lift = -9 if face == "shock" else 0
        poly(c, [(x - w * 1.15, -14 - slant * inner + lift), (x, -19 + lift), (x + w * 1.15, -14 + slant * inner + lift), (x + w, -9 + slant * inner + lift), (x - w, -10 - slant * inner + lift)])
        ink(c, (.93, .93, .95) if p.get("beard") else lighten(hair, -.3) if kind not in ("bald", "hood") else INK); c.fill()
    ink(c, INK); c.set_line_width(line * .8)
    c.move_to(20, 6); c.line_to(27, 22); c.line_to(18, 24); c.stroke()
    if p.get("scar"):
        ink(c, (.68, .16, .16)); c.set_line_width(line * 1.1); c.move_to(-8, -26); c.line_to(6, 22); c.stroke()
    if p.get("beard"):
        shape([(-26, 34), (0, 38), (18, 30), (36, 34), (40, 26), (34, 66), blow(18, 124, .5), blow(4, 96, .5), (-14, 66)], (.95, .95, .97))
    if talk > .15 or face == "shock":
        k = max(talk, .45)
        c.save(); c.translate(17, 43); c.scale(10, 2 + (11 if face in ("angry", "shock") else 6) * k); c.arc(0, 0, 1, 0, TAU); c.restore()
        ink(c, (.36, .05, .09)); c.fill_preserve(); ink(c, INK); c.set_line_width(line); c.stroke()
        if face in ("angry", "shock"):
            c.rectangle(10, 43 - 8 * k, 14, 4 * k); ink(c, WHITE); c.fill()
    else:
        up = {"smug": -7, "happy": -6, "angry": 4}.get(face, 0)
        ink(c, INK); c.set_line_width(line); c.move_to(6, 43); c.curve_to(12, 45, 20, 45, 29, 43 + up); c.stroke()
    # hair in front
    if kind in ("spiky", "long", "tail", "bob"):
        r = noise(p["hc"], kind)
        out = {"spiky": 64, "long": 14, "tail": 12, "bob": 10}[kind]
        pts = [(-42, 14)]
        for i in range(8):
            a = math.radians(188 + i * 21)
            s = out * (.65 + r.random() * .6) 
            tip = (math.cos(a - .16) * (52 + s), math.sin(a - .16) * (66 + s))
            pts += [blow(*tip, .5 if kind == "spiky" else .1), (math.cos(a + .14) * 50, math.sin(a + .14) * 68)]
        pts += [(46, -30), blow(40, -8, .15), (30, -36), blow(20, -10, .15), (8, -40), blow(-10, -12, .15), (-18, -40), blow(-30, -4, .15), (-34, -24)]
        shape(pts, hair, (5, -9))
        ink(c, lighten(hair, .45), .75); poly(c, [(-22, -58), (6, -68), (30, -58), (8, -61)]); c.fill()
    elif kind == "hood":
        shape([(52, -30), (44, -78), (0, -92), (-48, -74), (-58, 10), (-40, 50), (-38, -10), (-20, -46), (20, -52)], hair)
    elif p.get("beard"):
        shape([(-14, -66), (-22, -86), (-8, -100), (8, -88), (4, -66)], (.95, .95, .97))


def fighter(c, p, s, t, face="angry", talk=0.0):
    """Draw one person standing at the origin, 640 tall, looking right."""
    lean, nod, sf, ef, sb, eb, hf, kf, hb, kb = s["pose"]
    skin, top, trim, pants = (rgb(p[k]) for k in ("skin", "top", "trim", "pants"))
    wind = max(-1, min(3.2, s["vx"] * s["side"] / 700)) + (.35 if s["h"] > 20 else 0)
    go = lambda o, a, d: (o[0] + math.sin(math.radians(a)) * d, o[1] + math.cos(math.radians(a)) * d)
    knees = [(go((dx, 0), a, 150), a - b) for dx, a, b in ((14, hf, kf), (-14, hb, kb))]
    feet = [go(k, a, 150) for k, a in knees]
    c.save()
    c.scale(s["side"] * p.get("size", 1), p.get("size", 1))
    c.translate(0, -s["h"])
    c.translate(0, -320); c.rotate(math.radians(s["spin"]) * s["side"]); c.translate(0, 320)
    c.translate(0, -max(f[1] for f in feet) - 22)  # the lower foot always touches the ground
    chest = go((0, 0), 180 - lean, 175)
    across = (math.cos(math.radians(lean)), math.sin(math.radians(lean)))
    side = lambda o, d, up=0.0: (o[0] + across[0] * d + across[1] * up, o[1] + across[1] * d - across[0] * up)

    def leg(i, dx):
        k, f = knees[i][0], feet[i]
        shade = pants if i == 0 else lighten(pants, -.22)
        toe = go(f, knees[i][1] + 82, 44)
        limb(c, [(f[0], f[1] + 4), toe], [17, 11], lighten(trim, -.45))
        thigh, calf = go((dx, 0), (hf, hb)[i], 75), go(k, knees[i][1], 70)
        limb(c, [(dx, -4), thigh, k, calf, go(k, knees[i][1], 122)], [42, 46, 35, 38, 25], shade)

    def arm(a, e, at, front):
        el = go(at, a + lean * .4, 108)
        ha = go(el, a + e + lean * .4, 100)
        tone = skin if front else lighten(skin, -.2)
        cloth = top if front else lighten(top, -.22)
        up, low = go(at, a + lean * .4, 48), go(el, a + e + lean * .4, 45)
        if p.get("weapon") and front:
            weapon(c, p, ha, a + e + lean * .4)
        limb(c, [at, up, el, low, ha], [29, 31, 23, 25, 16], tone)
        if p.get("coat"):
            limb(c, [at, up, el, low], [33, 35, 30, 34], cloth)
        else:
            limb(c, [at, up], [34, 35], cloth)
            limb(c, [go(ha, a + e + lean * .4 + 180, 26), go(ha, a + e + lean * .4 + 180, 8)], [20, 19], trim)
        limb(c, [ha, go(ha, a + e + lean * .4, 16)], [21, 19], tone, 4)

    shoulder = side(chest, 0, -14)
    arm(sb, eb, side(shoulder, -34), False)
    flap = lambda k: math.sin(t * 9 + k) * 12
    tail = lambda x, y, k: (x - wind * 52 * k + flap(k), y - max(wind, 0) * 26 * k)
    if p.get("coat"):
        body(c, [(-44, -40), (44, -40), (46, 40), tail(34, 200, .5), tail(-30, 230, .9), tail(-90, 190, 1.2), (-52, 40)], lighten(top, -.12))
    leg(1, -14); leg(0, 14)
    for k in (.9, 1.4):  # sash
        body(c, [(-34, -26), (-22, -6), tail(-66, 60 + k * 20, k), tail(-92, 44 + k * 22, k)], trim, 4)
    hip = (0, 0)
    body(c, [side(chest, -64, 4), side(chest, -20, 24), side(chest, 24, 24), side(chest, 62, 2), side(chest, 58, -60), side(hip, 42, 22), side(hip, 42, -18),
             side(hip, -42, -18), side(hip, -42, 22), side(chest, -58, -70)], top, 5, (14, -6))
    poly(c, [side(chest, -8, 24), side(chest, 26, 24), side(chest, 22, -62)]); ink(c, skin); c.fill_preserve(); ink(c, rgb(p["trim"])); c.set_line_width(9); c.stroke()
    body(c, [side(hip, -45, 26), side(hip, 45, 26), side(hip, 45, -6), side(hip, -45, -6)], trim, 4)
    limb(c, [side(chest, 6, 8), side(chest, 10, 46)], [22, 20], lighten(skin, -.2))
    c.save(); c.translate(*side(chest, 16, 92)); c.rotate(math.radians(lean + nod)); c.scale(.98, .98)
    head(c, p, face, t, wind, 4, talk); c.restore()
    arm(sf, ef, side(shoulder, 34), True)
    c.restore()


def weapon(c, p, at, a):
    c.save(); c.translate(*at); c.rotate(-math.radians(a) + math.pi / 2 - .5); c.set_line_cap(cairo.LINE_CAP_ROUND)
    if p["weapon"] == "staff":
        limb(c, [(-170, 0), (290, 0)], [8, 8], rgb("#a5653a")); limb(c, [(240, 0), (290, 0)], [11, 11], rgb(p["aura"]))
    else:
        body(c, [(14, -8), (250, -14), (312, 2), (250, 8), (14, 8)], (.86, .91, .97), 4, (0, -7))
        limb(c, [(-46, 0), (6, 0)], [8, 8], INK); limb(c, [(12, -18), (12, 18)], [6, 6], rgb("#d8a83a"))
    c.restore()


# ---------- places ----------
@lru_cache(4)
def place(name):
    """Paint the background once, in layers: (picture, how much it follows the camera, x and y of its corner)."""
    top, low, far, near, ground, lines, thing, _ = SCENES[name]
    top, low, far, near, ground, lines = map(rgb, (top, low, far, near, ground, lines))
    r = noise(name)

    def layer(w, h):
        s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        return s, cairo.Context(s)

    def blobs(c, x, y, w, h, color, n, size):
        """Brush dabs, darker below and lighter above, for leaves and rock."""
        for i in range(n):
            u, v = r.gauss(0, .38), r.gauss(0, .36)
            ink(c, lighten(color, max(-.45, min(.4, -v * .55 + r.uniform(-.14, .14)))), .92)
            c.save(); c.translate(x + u * w, y + v * h); c.rotate(r.uniform(0, 3)); c.scale(1, .55); c.arc(0, 0, size * r.uniform(.5, 1.3), 0, TAU); c.restore(); c.fill()

    sky, c = layer(W + 200, H + 200)
    g = cairo.LinearGradient(0, 0, 0, H * .72); g.add_color_stop_rgb(0, *top); g.add_color_stop_rgb(1, *low); c.set_source(g); c.paint()
    if thing != "hall":
        if name in ("city", "volcano", "desert", "snow"):
            ink(c, lighten(low, .6)); c.arc(860, 520, 120, 0, TAU); c.fill()
        for i in range(9):
            x, y = r.uniform(0, W + 200), r.uniform(250, 1050)
            for shade, dy in ((lighten(low, .25), 0), (lighten(low, .7), -14)):
                ink(c, shade, .55)
                q = noise(name, i)
                for j in range(9):
                    c.save(); c.translate(x + (j - 4) * 44, y + dy + q.uniform(-14, 10)); c.scale(1, .42); c.arc(0, 0, q.uniform(34, 80) * (1 - abs(j - 4) / 7), 0, TAU); c.restore(); c.fill()
    hills, c = layer(3000, 1100)
    for k, (color, base, tall) in enumerate(((lighten(far, .28), 420, 330), (far, 620, 300), (near, 830, 210))):
        q, pts = noise(name, "h", k), []
        a, b = q.uniform(0, 6), q.uniform(0, 6)
        for x in range(0, 3001, 24):
            pts.append((x, base - tall * (.45 * math.sin(x / 410 + a) + .3 * math.sin(x / 173 + b) + .1 * math.sin(x / 47 + a * b)) * (.6 if thing in ("hall", "towers") else 1)))
        poly(c, pts + [(3000, 1100), (0, 1100)]); ink(c, color); c.fill_preserve()
        c.save(); c.clip()
        for i in range(260):
            x = q.uniform(0, 3000); y = pts[int(x / 24)][1] + q.uniform(0, 260)
            ink(c, lighten(color, q.uniform(-.22, .16)), .5); poly(c, [(x, y), (x + q.uniform(20, 70), y + q.uniform(40, 130)), (x - q.uniform(10, 50), y + q.uniform(50, 130))]); c.fill()
        c.restore()
    mid, c = layer(4400, 1500)  # ground line at y 1300, middle at x 2200
    def post(x, w, h, color):
        body(c, [(x - w, 1300), (x - w, 1300 - h), (x + w, 1300 - h), (x + w, 1300)], color, 4, (w * .5, 0))
    for x in range(60, 4400, 340 if thing in ("bamboo", "towers", "pines") else 620):
        x += r.uniform(-70, 70)
        if thing == "temple" and 1600 < x < 2900 or thing == "gate" and 1700 < x < 2700:
            continue
        if thing == "towers":
            h, w = r.uniform(420, 1150), r.uniform(100, 170)
            post(x, w, h, lighten(near, r.uniform(.04, .18)))
            for a in range(int(x - w) + 22, int(x + w) - 26, 44):
                for b in range(int(1300 - h) + 34, 1250, 62):
                    if r.random() < .5:
                        ink(c, rgb(r.choice(["#ffd873", "#ff8fc8", "#7fe3ff"])), .85); c.rectangle(a, b, 22, 32); c.fill()
        elif thing == "bamboo":
            for i in range(3):
                bx = x + i * 80; post(bx, 13, 1250, lighten(rgb("#5fa04a"), r.uniform(-.35, .15)))
                for y in range(120, 1300, 150):
                    ink(c, INK); c.rectangle(bx - 16, y, 32, 5); c.fill()
            blobs(c, x + 60, 150, 260, 170, rgb("#3f8a4a"), 130, 26)
        elif thing == "pines":
            post(x, 15, 260, rgb("#4a3a3a"))
            for i in range(5):
                y, w = 1130 - i * 120, 180 - i * 30
                body(c, [(x - w, y), (x, y - 190), (x + w, y), (x + w * .4, y + 24), (x - w * .4, y + 24)], rgb("#2e5a5a"), 4, (12, -8))
                poly(c, [(x - w * .4, y - 70), (x, y - 190), (x + w * .5, y - 62), (x + 8, y - 96)]); ink(c, (.95, .97, 1)); c.fill()
        elif thing == "hall":
            post(x, 34, 1250, rgb("#6b3a22"))
            for a in range(int(x) + 90, int(x) + 520, 86):
                ink(c, rgb("#f2dcae"), .85); c.rectangle(a, 420, 76, 640); c.fill()
                ink(c, rgb("#54341f")); c.set_line_width(6)
                for y in range(420, 1061, 128):
                    c.move_to(a, y); c.line_to(a + 76, y); c.stroke()
        elif thing == "rocks":
            h, w = r.uniform(260, 760), r.uniform(90, 200)
            pts = [(x - w, 1300)] + [(x - w + 2 * w * i / 6 + r.uniform(-16, 16), 1300 - h * (.55 + .45 * math.sin(math.pi * (i + .6) / 7)) + r.uniform(-60, 60)) for i in range(7)] + [(x + w, 1300)]
            body(c, pts, lighten(near, .12), 5, (w * .4, -20))
        else:
            post(x, 18, 330, rgb("#5a3a2a")); blobs(c, x, 880, 330, 270, rgb("#e88fb0" if thing == "gate" else "#3b8048"), 420, 24)
    if thing in ("temple", "gate"):
        red = rgb("#a8322a")
        for x in ((1800, 2150, 2500, 2700) if thing == "temple" else (1900, 2500)):
            post(x, 26, 720, red)
        roof = lambda y, a, b, color: body(c, [(a - 130, y), (a - 40, y - 60), (a + 40, y - 150), (b - 40, y - 150), (b + 40, y - 60), (b + 130, y), (b, y - 16), (a, y - 16)], color, 5, (0, -26))
        if thing == "temple":
            roof(600, 1780, 2720, rgb("#46506a")); body(c, [(1900, 450), (2600, 450), (2600, 340), (1900, 340)], red, 4); roof(350, 1860, 2640, rgb("#46506a"))
        else:
            roof(640, 1880, 2520, red); body(c, [(1850, 760), (2550, 760), (2550, 716), (1850, 716)], red)
    floor, c = layer(4400, 2400)  # horizon at y 0, fighters stand at y 170
    g = cairo.LinearGradient(0, 0, 0, 1300); g.add_color_stop_rgb(0, *lighten(ground, -.25)); g.add_color_stop_rgb(.2, *ground); g.add_color_stop_rgb(1, *lighten(ground, -.45)); c.set_source(g); c.paint()
    rows = [0, 26, 62, 112, 182, 280, 420, 620, 900, 1300, 1800, 2400]
    for i, (y0, y1) in enumerate(zip(rows, rows[1:])):
        for x in range(-60, 61):
            u = (x + .5 * (i % 2)) * 92
            corner = lambda a, y: (2200 + a * (.5 + y / 420) + r.uniform(-5, 5), y + r.uniform(-3, 3))
            pts = [corner(u, y0), corner(u + 92, y0), corner(u + 92, y1), corner(u, y1)]
            if pts[1][0] < 0 or pts[0][0] > 4400:
                continue
            poly(c, pts); ink(c, lighten(ground, r.uniform(-.2, .12)), .5); c.fill_preserve()
            ink(c, lines, .8 if name != "snow" else .3); c.set_line_width(1.5 + i * .5); c.stroke()
    for i in range(500):
        y = r.uniform(4, 1000); ink(c, lighten(ground, r.uniform(-.4, .25)), .5); c.save(); c.translate(r.uniform(0, 4400), y); c.scale(1, .3); c.arc(0, 0, r.uniform(2, 8) * (1 + y / 260), 0, TAU); c.restore(); c.fill()
    return [(sky, .03, -W / 2 - 100, None), (hills, .25, -1500, -880), (mid, .75, -2200, -1410), (floor, 1, -2200, -170)]


def draw(c, f, t):
    """One finished picture. Movement is on twos, like drawn anime, while the camera runs smoothly."""
    skit = f.skit
    now = math.floor(t * 15 + 1e-6) / 15
    live = [(e, (t - e["at"]) / e["secs"]) for e in f.fx if e["at"] <= t < e["at"] + e["secs"]]
    says = [s for s in f.says if s[0] <= t < s[1]]
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    cut = next(((e, p) for e, p in live if e["kind"] == "cut"), None)
    if cut:
        ink(c, INK if t - cut[0]["at"] > .07 else WHITE); c.paint()
        k = min((t - cut[0]["at"]) / .12, 1); g = 26 * (1 - cut[1]) + 3
        for w, color in ((g * 2.4, rgb(skit["cast"][cut[0]["who"]]["aura"])), (g, WHITE)):
            poly(c, [(-20, 1240), (W * k * 1.05, 1240 - 640 * k), (W * k * .5, 1240 - 320 * k + w)]); ink(c, color); c.fill()
        return
    if says:
        closeup(c, f, says[0], t, now)
    else:
        world(c, f, t, now, live)
    text(c, f, says, t)


def closeup(c, f, say, t, now):
    start, end, who, words, face = say
    p, s = f.skit["cast"][who], f.at(who, start)
    aura, k = rgb(p["aura"]), (t - start) / (end - start)
    sky, _, _, _ = place(f.skit["scene"])[0]
    c.save(); c.scale(1.6, 1.6); c.set_source_surface(sky, -200 - k * 40, -300); c.paint(); c.restore()
    if face in ("angry", "shock"):
        r = noise(int(now * 15)); ink(c, lighten(aura, -.45), .8); c.paint()
        for i in range(46):  # lines rushing to the face
            a, w = r.uniform(0, TAU), r.uniform(.006, .03)
            d = r.uniform(430, 760); ink(c, lighten(aura, r.choice([.55, -.2, .1])), .8)
            poly(c, [(W / 2 + math.cos(a) * d, 900 + math.sin(a) * d), (W / 2 + math.cos(a - w) * 1600, 900 + math.sin(a - w) * 1600), (W / 2 + math.cos(a + w) * 1600, 900 + math.sin(a + w) * 1600)]); c.fill()
    z = 6.1 + k * .5
    c.save(); c.translate(W / 2 - s["side"] * 10, 930); c.scale(z * s["side"], z)
    if face == "shock":
        c.translate(math.sin(t * 90) * .8, 0)
    top, skin = rgb(p["top"]), rgb(p["skin"])
    body(c, [(-26, 40), (22, 50), (26, 100), (-34, 100)], lighten(skin, -.2), 1.3)
    body(c, [(-20, 78), (-104, 104), (-130, 230), (130, 230), (104, 112), (32, 80), (8, 128)], top, 1.5, (10, -3))
    poly(c, [(-20, 78), (8, 128), (32, 80)]); ink(c, rgb(p["trim"])); c.set_line_width(7); c.stroke()
    q = min(k * 1.12, 1)
    talk = abs(math.sin(now * 23)) * (q < 1)
    head(c, p, face, now, .25, 1.7, talk); c.restore()


def world(c, f, t, now, live):
    skit = f.skit
    x, y, z, rot = f.camera(t)
    shake = sum(e["n"] * (1 - p) for e, p in live if e["kind"] == "shake")
    r = noise(int(t * 30)); sx, sy = r.uniform(-1, 1) * min(shake, 60), r.uniform(-1, 1) * min(shake, 60)
    stamp = next((e for e, p in live if e["kind"] == "ink"), None)
    flip = bool(stamp) and t - stamp["at"] > .045
    color = lambda who: rgb(skit["cast"][who]["aura"])
    c.save(); c.translate(W / 2 + sx, H * .56 + sy); c.rotate(rot); c.save()
    if stamp:
        ink(c, INK if flip else WHITE); c.save(); c.rotate(-rot); c.rectangle(-W, -H, 2 * W, 2 * H); c.fill(); c.restore()
    else:
        for img, k, left, up in place(skit["scene"]):
            c.save()
            if up is None:
                c.scale(1.12, 1.12); c.translate(max(-90, min(90, -x * k)), 0); c.set_source_surface(img, left, -H * .56 - 90)
            else:
                zz = 1 + (z - 1) * (.35 + .65 * k); c.scale(zz, zz); c.translate(-x * k, y * (.5 + .5 * k)); c.set_source_surface(img, left, up)
            c.get_source().set_filter(cairo.FILTER_BILINEAR); c.paint(); c.restore()
    c.scale(z, z); c.translate(-x, y)
    for e, p in live:
        if e["kind"] == "crater" and not stamp:
            q = noise(e["seed"], "c"); c.save(); c.translate(e["x"], 8); c.scale(1, .24)
            ink(c, INK, .75); poly(c, [(math.cos(a / 14 * TAU) * q.uniform(90, 190), math.sin(a / 14 * TAU) * q.uniform(90, 190)) for a in range(14)]); c.fill()
            c.set_line_width(9)
            for a in range(9):
                u = q.uniform(0, TAU); c.move_to(math.cos(u) * 120, math.sin(u) * 120)
                for d in (200, 270, 340):
                    c.line_to(math.cos(u + q.uniform(-.16, .16)) * d, math.sin(u + q.uniform(-.16, .16)) * d)
                c.stroke()
            c.restore()
    people = {w: f.at(w, now) for w in skit["cast"]}
    gone = {e["who"] for e, _ in live if e["kind"] == "gone"}
    for e, p in live:
        if e["kind"] == "aura" and not stamp:
            flame(c, people[e["who"]], color(e["who"]), now, e["n"] * min(p * 5, 1, (1 - p) * 5), skit["cast"][e["who"]].get("size", 1))
    if not stamp:
        for w, s in people.items():
            ink(c, INK, .4); c.save(); c.translate(s["x"], 6); c.scale(1, .16); c.arc(0, 0, max(130 - s["h"] * .1, 30), 0, TAU); c.restore(); c.fill()
    for w, s in sorted(people.items(), key=lambda i: i[1]["name"] in STRIKES or i[1]["name"] == "slam"):
        if w in gone:
            continue
        if any(e["kind"] == "ghost" and e["who"] == w for e, _ in live) and not stamp:
            for back in (3, 2, 1):
                old = f.at(w, now - back * .05)
                if abs(old["x"] - s["x"]) + abs(old["h"] - s["h"]) > 25:
                    shadow(c, skit["cast"][w], old, now, color(w), .42 - back * .09)
        if stamp:
            shadow(c, skit["cast"][w], s, now, WHITE if flip else INK, 1)
            continue
        c.save(); c.translate(s["x"], 0)
        fighter(c, skit["cast"][w], s, now, "shock" if s["name"] in ("hurt", "fly") else "happy" if s["name"] == "laugh" else "calm" if s["name"] in ("stand", "pray", "back") else "angry")
        c.restore()
    for e, p in live:
        effect(c, e, p, color(e["who"]) if "who" in e else WHITE, people, now, stamp, flip, f)
    c.restore(); c.restore()
    for e, p in live:
        if e["kind"] == "lines":
            r = noise(int(t * 30), "l")
            for i in range(26):
                yy, a = r.uniform(0, H), r.uniform(0, W); d = r.uniform(300, 900)
                ink(c, WHITE, r.uniform(.3, .85)); poly(c, [(a, yy), (a - e["side"] * d, yy - r.uniform(2, 7)), (a - e["side"] * d, yy + r.uniform(2, 7))]); c.fill()
    if not stamp:
        weather(c, SCENES[skit["scene"]][7], t, x)


def shadow(c, p, s, t, color, a):
    """The fighter as one flat colour."""
    c.push_group(); c.save(); c.translate(s["x"], 0); fighter(c, p, s, t); c.restore(); m = c.pop_group()
    ink(c, color, a); c.mask(m)


def flame(c, s, color, t, n, size=1):
    for k, col, a in ((1.25, color, .45), (1, lighten(color, .35), .75), (.72, lighten(color, .8), .8)):
        q, pts = noise(int(t * 15), k), []
        for i in range(25):
            u = math.pi + i / 24 * math.pi
            d = (1.25 if i % 2 else .82) * q.uniform(.85, 1.15) * n ** .4
            pts.append((s["x"] + math.cos(u) * (200 if 0 < i < 24 else 110) * k * d * size, -s["h"] - 240 * size + math.sin(u) * 520 * k * d * size + (0 if 0 < i < 24 else 240 * size)))
        ink(c, col, a * min(n, 1)); poly(c, pts); c.fill()


def effect(c, e, p, color, people, t, stamp, flip, f):
    kind, r = e["kind"], noise(e["seed"])
    if kind == "ink" and stamp:
        ink(c, WHITE if flip else INK)
        for i in range(34):
            a, w, d = r.uniform(0, TAU), r.uniform(.008, .05), r.uniform(260, 620)
            o = (e["x"], -e["h"]); poly(c, [(o[0] + math.cos(a) * d, o[1] + math.sin(a) * d), (o[0] + math.cos(a - w) * 3600, o[1] + math.sin(a - w) * 3600), (o[0] + math.cos(a + w) * 3600, o[1] + math.sin(a + w) * 3600)]); c.fill()
    if stamp:
        if kind == "spark":
            star(c, e["x"], -e["h"], 125, color, r)
        return
    if kind == "spark":
        if p < .45:
            star(c, e["x"], -e["h"], 44 + e["n"] * 4, color, noise(e["seed"], int(t * 15)))
        for i in range(e["n"]):
            a, v = r.uniform(0, TAU), r.uniform(200, 620); d0, d1 = v * p ** .5, v * max(p - .22, 0) ** .5
            ink(c, r.choice([WHITE, color, lighten(color, .5)])); c.set_line_width(r.uniform(4, 11) * (1 - p)); c.set_line_cap(cairo.LINE_CAP_ROUND)
            c.move_to(e["x"] + math.cos(a) * d0, -e["h"] + math.sin(a) * d0 + 120 * p * p); c.line_to(e["x"] + math.cos(a) * d1, -e["h"] + math.sin(a) * d1); c.stroke()
    elif kind == "ring":
        q = 1 - (1 - p) ** 3
        for k, col in ((1, WHITE), (.86, color)):
            ink(c, col, 1 - p); c.set_line_width(46 * (1 - p) * k + 1); c.new_sub_path(); c.arc(e["x"], -e["h"], 60 + 620 * q * k, 0, TAU); c.stroke()
    elif kind == "dust":
        for i in range(e["n"]):
            a, v, s = r.uniform(-1, 1), r.uniform(.4, 1), r.uniform(28, 70)
            x, y, d = e["x"] + a * 340 * p ** .5, -e["h"] - v * 130 * p ** .6 + 8, s * (.5 + p) * (1 - p) ** .5
            ink(c, (.62, .56, .5), .9 * (1 - p)); c.arc(x, y, d, 0, TAU); c.fill(); ink(c, (.9, .86, .8), .9 * (1 - p)); c.arc(x + d * .16, y - d * .18, d * .76, 0, TAU); c.fill()
    elif kind in ("rocks", "float"):
        ground = lighten(rgb(SCENES[f.skit["scene"]][4]), -.15)
        for i in range(e.get("n", 14)):
            s, sec = r.uniform(9, 40), p * e["secs"]
            if kind == "rocks":
                x, y = e["x"] + r.uniform(-1, 1) * 560 * sec, -r.uniform(500, 1500) * sec + 1500 * sec * sec
            else:
                x, y = e["x"] + r.uniform(-330, 330), -r.uniform(90, 420) * sec ** 1.4
            if y > 10:
                continue
            spin = r.uniform(0, 6) + sec * r.uniform(-9, 9)
            body(c, [(x + math.cos(spin + k * 1.25) * s * r.uniform(.6, 1.2), y + math.sin(spin + k * 1.25) * s * r.uniform(.6, 1.2)) for k in range(5)], ground, 3, (s * .25, -s * .25))
    elif kind == "arc":
        s = people[e["who"]]; size = f.skit["cast"][e["who"]].get("size", 1)
        c.save(); c.translate(s["x"], -s["h"] - 380 * size); c.scale(s["side"] * size, size)
        if e["move"] in ("slash", "kick", "upper"):  # a crescent: the smear of the blade or foot
            R, (a0, a1) = {"slash": (400, (-1.9, .75)), "kick": (290, (1.5, -.35)), "upper": (270, (1.3, -1.5))}[e["move"]]
            hd, tl = a0 + (a1 - a0) * min(p * 2.4, 1), a0 + (a1 - a0) * max(p * 1.5 - .5, 0)
            for k, col, a in ((1, color, .8), (.62, WHITE, .95)):
                pts = [(math.cos(tl + (hd - tl) * i / 16) * R, math.sin(tl + (hd - tl) * i / 16) * R) for i in range(17)]
                pts += [(math.cos(tl + (hd - tl) * i / 16) * (R - 120 * k * math.sin(i / 16 * math.pi * .75)), math.sin(tl + (hd - tl) * i / 16) * (R - 120 * k * math.sin(i / 16 * math.pi * .75))) for i in range(16, -1, -1)]
                poly(c, pts); ink(c, col, a * (1 - p * .6)); c.fill()
        else:
            for i in range(9):
                yy = r.uniform(-60, 40); ink(c, r.choice([WHITE, color]), (1 - p) * .9)
                poly(c, [(260, yy * .4), (-r.uniform(60, 260), yy - 5), (-r.uniform(60, 260), yy + 5)]); c.fill()
        c.restore()
    elif kind == "streak":
        for i in range(12):
            yy = -r.uniform(30, 620); ink(c, r.choice([WHITE, INK]), 1 - p); poly(c, [(e["x"], yy), ((e["x"] + e["to"]) / 2, yy - 7), (e["to"], yy), ((e["x"] + e["to"]) / 2, yy + 7)]); c.fill()
    elif kind == "beam":
        grow = min(p * 7, 1); fade = min((1 - p) * 5, 1); q = noise(int(t * 30)); y = -400
        x0, x1 = e["x"] + e["side"] * 130, e["x"] + e["side"] * (130 + 2600 * grow)
        if e["block"]:
            x1 = min(x1, e["to"] - 50, key=lambda v: v * e["side"])
        for w, col in ((150, color), (112, lighten(color, .45)), (66, WHITE)):
            pts, n = [], 26
            for sgn in (-1, 1):
                row = [(x0 + (x1 - x0) * i / n, y + sgn * w * fade * (min(i / 3 + .25, 1)) * q.uniform(.78, 1.2)) for i in range(n + 1)]
                pts += row if sgn < 0 else row[::-1]
            ink(c, col, .92); poly(c, pts); c.fill(); c.arc(x0, y, w * .95 * fade, 0, TAU); c.fill()
        if e["block"]:
            star(c, x1, y, 190, color, q)
    elif kind == "giant":
        grow = 1 - (1 - min(p * 3.2, 1)) ** 2; fade = min((1 - p) * 4, 1); side = e["side"]
        x = e["x"] - side * 700 + (e["to"] - e["x"] + side * 560) * grow
        c.save(); c.translate(x, -430); c.scale(side * 2.5, 2.5); q = noise(int(t * 15))
        c.push_group()
        poly(c, [(-900, -150)] + [(-900 + i * 80, -118 + q.uniform(-34, 12)) for i in range(1, 10)] + [(-80, -92), (-80, 92)] + [(-900 + i * 80, 118 + q.uniform(-12, 34)) for i in range(9, 0, -1)] + [(-900, 150)])
        ink(c, lighten(color, .1)); c.fill()
        limb(c, [(-900, 0), (-80, 0)], [78, 66], lighten(color, .3), 5)
        body(c, [(-90, -84), (30, -112), (104, -88), (116, 84), (40, 112), (-90, 86)], lighten(color, .3), 6, (22, -22))
        for i in range(4):
            limb(c, [(60, -80 + i * 52), (118, -78 + i * 52)], [27, 25], lighten(color, .45), 5)
        limb(c, [(-10, 98), (74, 74)], [27, 23], lighten(color, .55), 5)
        m = c.pop_group(); c.set_source(m); c.paint_with_alpha(.94 * fade); c.restore()


def star(c, x, y, size, color, r):
    """The jagged flash where a blow lands."""
    for k, col in ((1.25, INK), (1.12, color), (.72, WHITE)):
        q = random.Random(size)
        poly(c, [(x + math.cos(i / 18 * TAU) * size * k * (q.uniform(1, 1.9) if i % 2 else .5), y + math.sin(i / 18 * TAU) * size * k * (q.uniform(1, 1.9) if i % 2 else .5)) for i in range(18)])
        ink(c, col); c.fill()


def weather(c, kind, t, x):
    r = noise(kind)
    look = {"leaf": (16, (.35, .62, .25), 210, 130), "petal": (26, (1, .72, .82), 170, 140), "snow": (70, WHITE, 60, 190), "rain": (90, (.75, .82, 1), 160, 2300),
            "ember": (40, (1, .55, .15), 60, -260), "dust": (22, (1, .92, .75), 120, 14)}[kind]
    for i in range(look[0]):
        s, k = r.uniform(4, 12), r.uniform(.7, 1.5)
        a = (r.uniform(0, W + 200) - t * look[2] * k - x * .5 * k) % (W + 200) - 100
        b = (r.uniform(0, H + 200) + t * look[3] * k) % (H + 200) - 100
        ink(c, look[1], .5 if kind in ("rain", "dust") else .9)
        if kind == "rain":
            c.set_line_width(2.5); c.move_to(a, b); c.line_to(a - 8, b + 70); c.stroke()
        else:
            c.save(); c.translate(a, b); c.rotate(t * k * 3 + i); c.scale(1, .45 if kind in ("leaf", "petal") else 1); c.arc(0, 0, s * (1.4 if kind in ("leaf", "petal") else .6), 0, TAU); c.restore(); c.fill()


def text(c, f, says, t):
    card = [w for at, w in f.cards if at <= t < at + 2.2]
    if card:
        make.lettering(c, card[-1], 290, 150, WHITE, YELLOW, 2)
    elif t < 4.5:
        make.lettering(c, f.skit["hook"], 290, 150, WHITE, YELLOW, 2, 1 + .2 * max(0, 1 - t / .2) ** 2)
    if says:
        at, end, who, words, _ = says[0]
        make.lettering(c, make.spoken(words, (t - at) / (end - at)), 1560, 112, lighten(rgb(f.skit["cast"][who]["aura"]), .5), YELLOW, 1)


# ---------- sound ----------
def sound(name, rng):
    n = lambda s: rng.uniform(-1, 1, int(s * 44100))
    fade = lambda x, k: x * np.exp(-np.arange(len(x)) / 44100 * k)
    soft = lambda x, k: np.convolve(x, np.ones(k) / k ** .5, "same")
    swell = lambda s: np.sin(np.linspace(0, np.pi, int(s * 44100))) ** 2
    if name in ("whoosh", "swing", "warp"):
        s = {"whoosh": .4, "swing": .16, "warp": .25}[name]
        return soft(n(s), 14 if name != "warp" else 5) * swell(s) * .42
    if name == "tap":
        return fade(make.tone([260, 90], .12), 32) * .6 + fade(n(.12), 60) * .4
    if name == "hit":
        return fade(make.tone([190, 48], .3), 15) * 1.1 + fade(soft(n(.3), 4), 28) * .8
    if name == "boom":
        return fade(make.tone([120, 28], 1.1), 4) * 1.2 + fade(soft(n(1.1), 26), 5) * .7
    if name == "clang":
        return sum(fade(make.tone([q, q], .8), 7) for q in (1870, 2610, 3480, 4190)) * .13 + fade(n(.8), 70) * .4
    if name == "charge":
        s = 1.3
        return (make.tone([70, 260], s) * .4 + soft(n(s), 9) * .25) * np.linspace(.1, 1, int(s * 44100)) ** 1.5
    if name == "beam":
        s = 1.1
        return (np.sign(make.tone([150, 95], s)) * .16 + soft(n(s), 6) * .4) * np.exp(-np.linspace(0, 2.2, int(s * 44100)))
    if name == "cut":
        return fade(make.tone([5200, 2600], .7), 9) * .4 + fade(n(.7), 45) * .6
    return fade(make.tone([95, 52], .5), 9) * 1.2  # drum


def soundtrack(f, path):
    rng, r = np.random.default_rng(1), noise(f.skit["hook"], "music")
    mix = np.zeros(int(f.secs * 44100) + 44100)
    cuts = [e["at"] for e in f.fx if e["kind"] == "cut"]

    def put(w, t):
        a = int(t * 44100); w = w[:len(mix) - a]; mix[a:a + len(w)] += w

    beat, root = 60 / r.choice([138, 146, 154]) / 2, r.choice([49, 55, 58.3])
    chords, tune = r.choice([(0, 0, -4, -2), (0, 3, -2, -4), (0, -4, 3, -2)]), [r.choice([12, 15, 19, 24, 22, 17]) for _ in range(16)]
    drum, big, hat = sound("drum", rng) * .42, sound("boom", rng) * .22, sound("swing", rng) * .1
    for i in range(int(f.secs / beat)):
        t = i * beat
        if any(q - .2 < t < q + 1.7 for q in cuts):  # silence makes the last blow land
            continue
        calm = any(a - .1 <= t < b for a, b, *_ in f.says)
        k, bar = .28 if calm else 1, chords[i // 16 % 4]
        if i % 16 in (0, 3, 6, 8, 10, 11, 14):
            put(drum * k, t)
        if i % 32 == 0:
            put(big * k, t)
        put(hat * k, t)
        x = np.arange(int(beat * 1.6 * 44100)) / 44100
        q = root * 2 ** (bar / 12)
        put(sum(np.sin(TAU * q * h * x) / h for h in range(1, 7)) * np.exp(-x * 9) * .15 * k, t)
        if i % 2 == 0 and i // 32 % 2 == 1 or i % 4 == 0:  # brass-like lead
            q = root * 2 ** ((bar + tune[i // 2 % 16]) / 12) * 2
            put(sum(np.sin(TAU * q * h * x * (1 + .001 * h)) / h ** 1.3 for h in range(1, 9)) * np.minimum(x * 40, 1) * np.exp(-x * 5) * .075 * k, t)
    for at, wav in f.voices:
        put(wav * 1.2, at)
    for at, name in f.sfx:
        put(sound(name, rng) * .75, at)
    mix = mix[:int(f.secs * 44100)]
    assert np.isfinite(mix).all(), "broken sound"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100)
        w.writeframes((np.tanh(mix * 1.3) * 28000).astype("<i2").tobytes())


# ---------- output ----------
def check(skit, name):
    f = Fight(skit)
    assert 62 <= f.secs <= 170, f"{name}: {f.secs:.0f}s long, should be 62-170s"
    assert skit["scene"] in SCENES and len(skit["cast"]) == 2 and len(skit["hook"]) <= 40, f"{name}: scene, cast or hook"
    for p in skit["cast"].values():
        assert p["hair"] in HAIR and p.get("weapon", "sword") in ("sword", "staff"), f"{name}: {p}"
        [rgb(p[k]) for k in ("skin", "top", "trim", "pants", "aura")]
    assert all(len(w) <= 40 for _, w in f.cards), f"{name}: card too long"
    return f.secs


def render(skit, path):
    said = []
    for b in skit["beats"]:
        if isinstance(b, str) and ": " in b:
            head, _, words = b.partition(": ")
            said.append((head.split()[0], words, (head.split() + ["calm"])[1]))
    f = Fight(skit, say.cast_lines(skit["cast"], said))
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "a.wav"
        soundtrack(f, wav)
        enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(wav),
                                "-vf", TV, *TV_TAGS, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "160k", "-shortest",
                                "-movflags", "+faststart", str(path)], stdin=subprocess.PIPE, creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        img = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
        for i in range(int(f.secs * FPS)):
            draw(cairo.Context(img), f, i / FPS)
            img.flush(); enc.stdin.write(img.get_data())
        enc.stdin.close()
        if enc.wait():
            raise SystemExit("ffmpeg failed")
    make.review(path, f.secs)


if __name__ == "__main__":
    skit, times = json.loads(Path(sys.argv[1]).read_text("utf-8")), [float(x) for x in sys.argv[2:]]
    f = Fight(skit)
    print(f"{f.secs:.1f}s", "impacts:", *[round(e["at"], 2) for e in f.fx if e["kind"] in ("ink", "beam", "giant", "cut")][:12])
    img, k = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H), 1 / 3
    sheet = cairo.ImageSurface(cairo.FORMAT_ARGB32, int(W * k) * len(times), int(H * k))
    s = cairo.Context(sheet)
    for i, t in enumerate(times):
        draw(cairo.Context(img), f, t)
        s.save(); s.translate(i * int(W * k), 0); s.scale(k, k); s.set_source_surface(img); s.paint(); s.restore()
    sheet.flush()
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{sheet.get_width()}x{sheet.get_height()}", "-i", "-",
                    "-frames:v", "1", "-update", "1", str(make.OUT / "still.jpg")], input=bytes(sheet.get_data()), check=True)
