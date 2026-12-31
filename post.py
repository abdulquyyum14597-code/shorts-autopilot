"""Review and upload finished videos through the signed-in browser. No AI calls.

  python post.py list                          what is waiting, approved and posted, with views of each video
  python post.py approve NAME [NAME...]        only approved videos can ever be uploaded; listen.py must pass first
  python post.py youtube|tiktok|instagram [--max 1]    post the oldest waiting videos, PUBLICLY
  python post.py daily                         post what is due by this hour, then track. Run every hour by a Windows task. Settings are in PLAN.md
  python post.py track                         add followers and views to stats.csv, and views of each video to views.json
  python post.py sweep                         free disk space (make.py also does this on every run)
  python post.py --test                        offline self-check

Sign-ins live in the playwright-cli profile "shorts". secrets/accounts.json (never committed) names the
account each platform must be on: {"youtube": "channel id", "tiktok": "name", "instagram": "name"}.
If an upload fails, out/failed.png shows the page.
"""
import argparse
import csv
import json
import shutil
import socket
import math
import re
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent
OUT, SECRETS, STATS = ROOT / "out", ROOT / "secrets", ROOT / "stats.csv"
VIEWS = ROOT / "views.json"
PLATFORMS = "youtube", "tiktok", "instagram"
PLAN, REPORT, TRENDS = ROOT / "PLAN.md", ROOT / "REPORT.md", OUT / "research.txt"


def settings(text=None):
    """The "- name: value" lines of PLAN.md, which the user edits by hand."""
    # utf-8-sig: Notepad may put a mark at the start of the file
    found = {k.lower(): v for k, v in re.findall(r"^- ([^:\n]+): *(.+?) *$", text or PLAN.read_text("utf-8-sig"), re.M)}
    try:
        plan = {k: int(found[name].split(":")[0]) for k, name in {
            "most": "videos per day", "first": "first post at", "last": "last post at", "keep": "days to keep posted videos",
            "report": "days between reports", "trends": "days between trend searches"}.items()}
        plan["platforms"] = [x.strip().lower() for x in found["post on"].split(",")]
        plan["days"] = {k: int(v) for k, v in found.items() if re.fullmatch(r"\d{4}-\d\d-\d\d", k)}
        assert 0 <= plan["first"] <= plan["last"] <= 23, "the first post must not be after the last"
        assert all(0 <= n <= 20 for n in [plan["most"], *plan["days"].values()]), "0 to 20 videos per day"
        assert set(plan["platforms"]) <= set(PLATFORMS), "Post on can name YouTube, TikTok and Instagram"
        assert min(plan["keep"], plan["report"], plan["trends"]) >= 1, "days must be 1 or more"
    except (KeyError, ValueError, AssertionError) as e:
        raise SystemExit(f"PLAN.md settings cannot be read, nothing was done: {e!r}")
    return plan


def due(now, plan):
    """Posts that should be up by this hour: the day's number spread between the first and last hour."""
    if not plan["first"] <= now.tm_hour <= plan["last"]:
        return 0
    most = plan["days"].get(time.strftime("%Y-%m-%d", now), plan["most"])
    return math.ceil(most * (now.tm_hour - plan["first"] + 1) / (plan["last"] - plan["first"] + 1))


def old(day, days):
    """True when `days` have passed since `day` (YYYY-MM-DD), or it never happened."""
    return not day or (date.today() - date.fromisoformat(day)).days >= days


def oldest_first(path):
    return len(path.stem), path.stem  # reaper2 before reaper10


def load(path):
    return json.loads(path.read_text("utf-8"))


def mark(path, **change):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({**load(path), **change}, indent=1), "utf-8")
    tmp.replace(path)


def ready(platform, most, out=OUT):
    """Approved, not yet on this platform, and within today's limit."""
    specs = [(p, load(p)) for p in sorted(out.glob("*.json"), key=oldest_first)]
    entries = [s["posted"].get(platform, {}) for _, s in specs]
    entries = [e for e in entries if e.get("day") == time.strftime("%Y-%m-%d")]
    today = len(entries)
    if sum(e["id"].startswith("started") for e in entries) > 1:
        return []  # two failures today: a site limit or a changed page, so do not use up more videos
    return [(p, s) for p, s in specs if s["approved"] and platform not in s["posted"] and p.with_suffix(".mp4").exists()][:max(most - today, 0)]


def behind(platforms, out=OUT):
    """Whether an approved video is up everywhere else but not on YouTube."""
    others = set(platforms) - {"youtube"}
    specs = [(p, load(p)) for p in out.glob("*.json")]
    return bool(others) and any(s["approved"] and "youtube" not in s["posted"] and others <= set(s["posted"])
                                and p.with_suffix(".mp4").exists() for p, s in specs)


def run(platform, most, upload, out=OUT, each=None):
    for path, spec in ready(platform, most, out)[:each]:
        # Recorded before uploading: after a crash the video is skipped, never posted twice.
        entry = {"day": time.strftime("%Y-%m-%d"), "at": time.strftime("%H:%M:%S"), "id": "started, check the account by hand"}
        mark(path, posted={**spec["posted"], platform: entry})
        try:
            entry["id"] = upload(path.with_suffix(".mp4"), spec)
        except (SystemExit, Exception) as e:
            if "upload limit" in str(e):  # the site refused it, nothing went up: try again later
                mark(path, posted=spec["posted"])
            raise
        mark(path, posted={**spec["posted"], platform: entry})
        print(platform, path.stem, entry["id"], flush=True)


def browser(*args, wait=60):
    """One playwright-cli call in the signed-in browser profile."""
    r = subprocess.run([shutil.which("playwright-cli"), "-s=shorts", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=wait, cwd=ROOT)
    if r.returncode or "### Error" in r.stdout:
        raise SystemExit(f"browser: {(r.stdout + r.stderr)[:1200]}")
    return r.stdout


def page(function, v):
    """Run one function of upload.js in a new tab and return what it says."""
    code = f"""async page => {{
{(ROOT / "upload.js").read_text("utf-8")}
const tab = await page.context().newPage();
try {{ return await {function}(tab, {json.dumps(v)}); }}
catch (e) {{ await tab.screenshot({{path: {json.dumps((OUT / "failed.png").as_posix())}}}).catch(() => 0); throw e; }}
finally {{ await tab.close(); }}
}}"""
    script = OUT / "upload.tmp.js"
    script.write_text(code, "utf-8")
    said = browser("run-code", f"--filename={script}", wait=600)
    return json.loads(said.split("### Result\n", 1)[1].splitlines()[0])


def website(platform):
    """An upload function that fills in the platform's own upload page."""
    account = load(SECRETS / "accounts.json")[platform]
    return lambda video, spec: page(platform, {"file": video.as_posix(), "title": spec["title"],
                                               "caption": spec["caption"], "account": account})


def track():
    posted = [(s["title"].removesuffix(" #shorts"), s["posted"]) for s in map(load, OUT.glob("*.json"))]
    on = lambda x: [t for t, p in posted if x in p]
    got = page("track", {**load(SECRETS / "accounts.json"), "titles": on("tiktok")})
    videos = got.pop("videos")
    # Instagram shows views without titles, newest first
    newest = sorted(on("instagram"), key=lambda t: (dict(posted)[t]["instagram"]["day"], dict(posted)[t]["instagram"].get("at", "")), reverse=True)
    # the page loads only the newest few. More reels than we posted means they cannot be matched
    videos["instagram"] = zip(newest, videos["instagram"]) if len(newest) >= len(videos["instagram"]) else []
    old = load(VIEWS) if VIEWS.exists() else {}
    views = {t: old.get(t, {}) for t, p in posted if p}
    for x, rows in videos.items():
        for t, n in rows:
            if (t := (t or "").removesuffix(" #shorts")) in views and n:
                views[t][x] = n
    VIEWS.write_text(json.dumps(views, indent=1), "utf-8")
    row = {"day": time.strftime("%Y-%m-%d %H:%M"), **got}
    new = not STATS.exists()
    with STATS.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, row)
        if new:
            w.writeheader()
        w.writerow(row)
    print(", ".join(f"{k} {v or '?'}" for k, v in row.items()))


def daily(now=False):
    """What the Windows task runs: the videos due by now on each platform, then the numbers.

    now: ignore the posting hours, up to the day's number (for when the user asks to post at once).
    """
    if (ROOT / "PAUSED").exists():  # delete the file to start posting again
        return
    plan = settings()
    most = plan["days"].get(time.strftime("%Y-%m-%d"), plan["most"]) if now else due(time.localtime(), plan)
    mosts = dict.fromkeys(plan["platforms"], most)
    if "youtube" in mosts and behind(plan["platforms"]):
        mosts["youtube"] = 10**6  # catch up at any hour, one a run, until YouTube's own limit refuses
    if not any(ready(x, mosts[x]) for x in plan["platforms"]):
        return
    try:
        socket.create_connection(("www.youtube.com", 443), 15).close()
    except OSError:  # offline, every upload would be marked as started and then never retried
        print("no internet, nothing posted", flush=True)
        return
    try:
        browser("close")
    except SystemExit:
        pass  # it was not open
    browser("open", "about:blank", "--persistent", "--headed", "--browser=chrome", wait=120)
    try:
        for x in plan["platforms"]:
            try:  # one site changing its page must not stop the others
                run(x, mosts[x], website(x), each=1 if x == "youtube" else 2)  # so a missed day does not come out at once
            except (SystemExit, Exception) as e:
                print(f"{x} FAILED: {e}", flush=True)
        track()
    finally:
        browser("close")


def sweep(out=OUT, plan=None):
    """Delete videos posted on every platform some days ago (PLAN.md), and leftovers untouched for as long.

    The small .json stays, so a video is never made or posted again.
    """
    plan = plan or settings()
    limit = time.time() - plan["keep"] * 86400
    day = time.strftime("%Y-%m-%d", time.localtime(limit))
    gone = []
    for video in out.glob("*.mp4"):
        info = video.with_suffix(".json")
        if info.exists():
            posts = [load(info)["posted"].get(x) for x in plan["platforms"]]
            done = all(e and not e["id"].startswith("started") and e["day"] <= day for e in posts)
        else:
            done = video.stat().st_mtime < limit
        if done:
            gone.append(video)
    for folder in (out / "frames").glob("*"):  # pictures of a render nobody finished
        if max(f.stat().st_mtime for f in [folder, *folder.iterdir()]) < limit:
            gone.append(folder)
    for g in gone:
        shutil.rmtree(g) if g.is_dir() else g.unlink()
        g.with_suffix(".jpg").unlink(missing_ok=True)
    if gone:
        print("cleaned up:", ", ".join(g.name for g in gone))


def test():
    import os
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        for i in range(5):
            (d / f"{i}.json").write_text(json.dumps({"approved": i != 0, "posted": {}}))
            (d / f"{i}.mp4").touch()
        sent = []
        send = lambda video, spec: sent.append(video.stem) or "id"
        run("x", 2, send, d)
        run("x", 2, send, d)
        assert sent == ["1", "2"], sent  # skips unapproved, keeps the daily limit across runs
        def crash(video, spec):
            raise RuntimeError
        try:
            run("x", 3, crash, d)
        except RuntimeError:
            pass
        run("x", 9, send, d)
        assert sent == ["1", "2", "4"], sent  # the crashed one is not posted again
        run("y", 9, send, d, each=1)
        assert sent[3:] == ["1"], sent
        def full(video, spec):
            raise SystemExit("browser: daily upload limit reached")
        try:
            run("w", 9, full, d)
        except SystemExit:
            pass
        assert "w" not in load(d / "1.json")["posted"]  # refused by the site, so it stays due
        for i in (9, 10):
            (d / f"n{i}.json").write_text(json.dumps({"approved": True, "posted": {}}))
            (d / f"n{i}.mp4").touch()
        (d / "gone.json").write_text(json.dumps({"approved": True, "posted": {}}))  # its video was swept
        assert [p.stem for p, _ in ready("z", 9, d)][-2:] == ["n9", "n10"]
        for n in ("n9", "n10"):
            mark(d / f"{n}.json", posted={"z": {"day": time.strftime("%Y-%m-%d"), "id": "started, check"}})
        assert ready("z", 9, d) == []
        assert not behind(("youtube", "q"), d)
        (d / "n11.json").write_text(json.dumps({"approved": True, "posted": {"q": {}}}))
        (d / "n11.mp4").touch()
        assert behind(("youtube", "q"), d)
    text = """- Videos per day: 10
- 2026-12-27: 7
- First post at: 12:00
- Last post at: 21:00
- Post on: YouTube, TikTok, Instagram
- Days to keep posted videos: 3
- Days between reports: 3
- Days between trend searches: 3
"""
    plan = settings(text)
    at = lambda day, hour: due(time.strptime(f"{day} {hour}", "%Y-%m-%d %H"), plan)
    assert [at("2026-12-28", h) for h in (9, 12, 14, 21, 23)] == [0, 1, 3, 10, 0]
    assert [at("2026-12-27", 14), at("2026-12-27", 21)] == [3, 7]
    for a, b in ("10", "ten"), ("12:00", "22:00"), ("TikTok", "TikTik"), ("- Post on", "Post on"):
        try:
            settings(text.replace(a, b, 1))
        except SystemExit:
            continue
        raise AssertionError(f"accepted a broken plan: {b}")
    assert old("", 3) and old("2020-01-01", 3) and not old(date.today().isoformat(), 1)
    settings()  # the real PLAN.md
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        post = lambda day, i="id": {x: {"day": day, "id": i} for x in PLATFORMS}
        today = time.strftime("%Y-%m-%d")
        cases = {"posted": post("2020-01-01"), "today": post(today), "crashed": post("2020-01-01", "started, check"),
                 "partly": {"youtube": {"day": "2020-01-01", "id": "id"}}, "waiting": {}}
        for n, posted in cases.items():
            (d / f"{n}.mp4").touch()
            (d / f"{n}.json").write_text(json.dumps({"posted": posted}))
        for n in ("frames/stale/1.jpg", "frames/busy/1.jpg", "loose.mp4", "new.mp4"):
            (d / n).parent.mkdir(parents=True, exist_ok=True)
            (d / n).touch()
        for n in ("frames/stale/1.jpg", "frames/stale", "frames/busy", "loose.mp4", "waiting.mp4"):
            os.utime(d / n, (0, 0))
        sweep(d, plan)
        left = {p.stem for p in d.glob("*.mp4")} | {p.name for p in (d / "frames").iterdir()}
        assert left == {"today", "crashed", "partly", "waiting", "new", "busy"}, left
        assert (d / "posted.json").exists()
    print("ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        sys.exit(test())
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("what", choices=["list", "approve", "sweep", "track", "daily", *PLATFORMS])
    a.add_argument("names", nargs="*")
    a.add_argument("--max", type=int, default=1, help="most videos on this platform today")
    a.add_argument("--now", action="store_true", help="daily: post even outside the posting hours")
    a = a.parse_args()
    if a.what == "list":
        views = load(VIEWS) if VIEWS.exists() else {}
        for p in sorted(OUT.glob("*.json"), key=oldest_first):
            s = load(p)
            print(p.stem, "| approved" if s["approved"] else "| waiting", "|", ", ".join(s["posted"]) or "-", "|", s["title"], "| views:", views.get(s["title"].removesuffix(" #shorts"), "-"))
        plan = settings()
        done = sum(set(plan["platforms"]) <= set(load(p)["posted"]) for p in OUT.glob("*.json"))
        print(len(list((ROOT / "skits").glob("*.json"))) - done, "scripts not posted yet")
        report = re.search(r"\d{4}-\d\d-\d\d", REPORT.read_text("utf-8-sig")) if REPORT.exists() else None
        print("report:", "DUE" if old(report and report[0], plan["report"]) else "not due", "| trend search:",
              "DUE" if old(TRENDS.exists() and str(date.fromtimestamp(TRENDS.stat().st_mtime)), plan["trends"]) else "not due")
    elif a.what == "approve":
        for n in a.names:
            if not load(OUT / f"{n}.json").get("heard", {}).get("ok"):
                raise SystemExit(f"{n}: not approved. Its sound must pass first: python listen.py {n}")
            mark(OUT / f"{n}.json", approved=True)
    elif a.what in ("sweep", "track", "daily"):
        {"sweep": sweep, "track": track, "daily": lambda: daily(a.now)}[a.what]()
    elif ready(a.what, a.max):
        run(a.what, a.max, website(a.what))
    else:
        print("nothing approved is waiting")
