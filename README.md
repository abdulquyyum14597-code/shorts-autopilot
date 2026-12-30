# Shorts Autopilot

Python scripts that turn a short JSON script into an animated vertical video with voices and captions, then post it to YouTube Shorts, TikTok and Instagram Reels on a schedule. I use it to run my own animated series.

![Python](https://img.shields.io/badge/Python-3-blue) ![Platform](https://img.shields.io/badge/Windows-tested-lightgrey) ![License](https://img.shields.io/badge/License-MIT-green)

## What it makes

3D clay comedy, rendered in Blender (12 moments from one video):

![3D comedy](docs/comedy.jpg)

2D anime fight, drawn with Cairo:

![2D fight](docs/fight.jpg)

## How it works

```
skits/*.json  ->  make.py  ->  listen.py  ->  post.py approve  ->  post.py daily
   script         render       sound check     your review        upload and track
```

| File | Job |
|---|---|
| `make.py`, `scene3d.py` | 3D comedies: timing, sound, captions, Blender rendering |
| `fight.py` | 2D anime fights: ink lines, impact frames, speed lines |
| `say.py` | Voices from Google's Gemini text-to-speech, cached on disk |
| `listen.py` | Gemini listens to each video and compares it with reference audio you provide |
| `post.py` | Approval, posting schedule, view and follower tracking, disk clean-up |
| `upload.js` | Fills in each site's own upload page with Playwright |
| `research.py` | Lists the Shorts that are growing fastest |
| `words.py` | Small writing jobs through OpenRouter's free models |

## Posting safeguards

- Only approved videos can be posted, and approval needs a passed sound check.
- The uploader checks the signed-in account name before posting, so it does not post to the wrong account.
- A video is marked before its upload starts. After a crash it is skipped, so it is never posted twice.
- If the internet is down, or YouTube says the daily upload limit is reached, the video stays in line.
- After two failed uploads on a site in one day, it stops using that site until the next day.
- YouTube gets at most one video an hour. While it is behind the other sites, it posts outside the set hours too until it catches up.

## Setup

You need Windows, Python 3, Node.js, Google Chrome, [FFmpeg](https://ffmpeg.org) on your PATH, and [Blender](https://www.blender.org/download/) (portable zip) unpacked to `tools/blender` for the 3D videos.

```powershell
pip install -r requirements.txt
```

```powershell
npm install -g @playwright/cli
```

1. Get a free [Gemini API key](https://aistudio.google.com/apikey) and put `GEMINI_API_KEY=your-key` in `~/.config/watch/.env`.
2. Create `secrets/accounts.json` with the account each site must be on:
   ```json
   {"youtube": "your channel id", "tiktok": "your name", "instagram": "your name"}
   ```
3. Sign in once. The browser profile keeps you signed in:
   ```powershell
   playwright-cli -s=shorts open https://studio.youtube.com --persistent --headed --browser=chrome
   ```
   Open TikTok and Instagram in the same window and sign in, then run `playwright-cli -s=shorts close`.
4. Save one or two clips of audio you want to match as `out/ref/viral1.mp3` and `out/ref/viral2.mp3`.
5. Set your posting hours and videos per day in `PLAN.md`.

## Use

```powershell
python make.py
```

```powershell
python listen.py reaper1
```

```powershell
python post.py approve reaper1
```

```powershell
python post.py daily
```

`python post.py list` shows what is waiting, approved and posted. Each script file has its full format written at the top (`make.py` for comedies, `fight.py` for fights), and `skits/` has 45 examples. Write your own stories before you post: the examples are already published.

To run it unattended, add two hourly tasks in Windows Task Scheduler, replacing the folder path:

```powershell
schtasks /create /tn "Shorts render" /sc hourly /tr "cmd /c cd /d C:\path\to\project && python make.py >> out\render.log 2>&1"
```

```powershell
schtasks /create /tn "Shorts daily post" /sc hourly /tr "cmd /c cd /d C:\path\to\project && python post.py daily >> out\daily.log 2>&1"
```

## Good to know

- The uploader drives the websites, so it can break when a site changes its pages. `out/failed.png` shows where it stopped.
- Automated posting may be against a platform's rules, and platforms can limit repetitive or mass-produced videos. Read their terms and use it on your own accounts at your own risk.
- Free Gemini and OpenRouter requests have daily limits.

## License

[MIT](LICENSE)
