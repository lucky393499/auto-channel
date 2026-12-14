#!/usr/bin/env python3
"""
AUTO CHANNEL - free, end to end.

Each run it:
  1. checks the creators you listed and picks the fastest-rising new video
  2. downloads it and transcribes it (Whisper)
  3. picks the best moments and cuts them (normal 16:9 videos, or vertical Shorts)
  4. tightens the edit (cuts long silences), adds sound effects and animated captions
     (Hindi/Urdu speech gets captions in Hinglish, i.e. Roman letters)
  5. uploads the clips to YOUR channel, scheduled a few hours apart

Commands:
  python auto_channel.py          run once
  python auto_channel.py login    one-time: connect your YouTube channel

Only list creators who allow clipping/reuse of their videos.
Settings can be edited below or set as environment variables (GitHub Actions).
"""
import json, os, re, shutil, subprocess, sys, time, wave
from datetime import datetime, timedelta, timezone
from pathlib import Path

from hinglish import HINGLISH_PROMPT, hinglish_text, hinglish_token

# ======================= SETTINGS =======================
# Channel links (or single video links) of creators who ALLOW clipping.
CHANNELS_IN_FILE = [
    # "https://www.youtube.com/@SomePodcast",
]
FORMAT = os.environ.get("FORMAT", "shorts")   # "long" = normal 16:9 videos, "shorts" = vertical Shorts
LONG = FORMAT == "long"
CLIPS_PER_RUN = int(os.environ.get("CLIPS_PER_RUN", 2 if LONG else 3))
MIN_LEN, MAX_LEN = (480, 900) if LONG else (25, 55)   # video length in seconds (8-15 min / 25-55 s)
MODE = os.environ.get("MODE", "blur")   # Shorts only: "blur" (whole frame) or "crop" (zoom on center)
QUALITY = int(os.environ.get("QUALITY", 1080 if LONG else 720))   # source download height
MAX_ANALYZE_MIN = 90               # only look at the first N minutes of a video
MAX_AGE_DAYS = int(os.environ.get("MAX_AGE_DAYS", 60))   # ignore source videos older than this
SPACING_HOURS = int(os.environ.get("SPACING_HOURS", 8))   # gap between scheduled uploads
UPLOAD = os.environ.get("UPLOAD", "1") == "1"   # "0" = just make the clips
SFX = os.environ.get("SFX", "1") == "1"             # synthesized sound effects (whoosh, pop, ding)
TIGHTEN = os.environ.get("TIGHTEN", "1") == "1"     # cut long silences (jump cuts)
HINGLISH = os.environ.get("HINGLISH", "1") == "1"   # Hindi/Urdu speech -> Hinglish captions
# ========================================================

CHANNELS = [c for c in re.split(r"[\s,]+", os.environ.get("CHANNELS", "")) if c] or CHANNELS_IN_FILE
WORK, OUT, STATE = Path("work"), Path("clips"), Path("state.json")
COOKIES = Path("cookies.txt")
TOKEN_URL = "https://oauth2.googleapis.com/token"

HOOKS = {"secret", "never", "always", "mistake", "truth", "crazy", "insane",
         "biggest", "worst", "best", "why", "how", "money", "stop", "nobody",
         "everyone", "actually", "wrong", "lesson", "story", "problem", "real",
         # Hinglish hooks
         "kyun", "kaise", "sach", "galti", "paisa", "paise", "lakh", "crore", "kabhi", "sabse",
         "pagal", "gajab", "dhoka", "raaz", "mushkil", "jhooth", "khatra", "zabardast"}
MONEY = {"money", "paisa", "paise", "lakh", "lakhs", "crore", "million", "billion", "rupees",
         "dollars", "hazaar", "thousand"}


def run(cmd):
    subprocess.run(cmd, check=True)


# ---------------------------------------------------------------- state
def load_state():
    if STATE.exists():
        return json.loads(STATE.read_text())
    return {"done": [], "last_publish": None}


def save_state(st):
    STATE.write_text(json.dumps(st, indent=1))


# ------------------------------------------------- 1. find rising video
def ytdlp():
    cmd = ["yt-dlp", "--js-runtimes", "node", "--remote-components", "ejs:github"]
    if COOKIES.exists():
        cmd += ["--cookies", str(COOKIES)]
    return cmd


def is_video_url(u):
    return "watch?v=" in u or "youtu.be/" in u


def clean_channel(u):
    """Drop tracking bits like ?si=... and a trailing /videos."""
    u = u.split("?")[0].split("#")[0].rstrip("/")
    return u[:-7] if u.endswith("/videos") else u


def pick_trending(state):
    """Unprocessed videos, fastest-gaining first (views per hour)."""
    found, now = [], time.time()
    min_src = 900 if LONG else 240                 # source must be at least 15 min (long) / 4 min (Shorts)
    for src in CHANNELS:
        video = is_video_url(src)
        url = src if video else clean_channel(src) + "/videos"
        cmd = ytdlp() + ["-J", "--skip-download"]
        if not video:
            cmd += ["--playlist-end", "12"]
        p = subprocess.run(cmd + [url], capture_output=True, text=True)
        try:
            # yt-dlp exits 1 if ANY video errored (age-restricted, members-only),
            # but the rest of the output is still valid, so read it anyway.
            data = json.loads(p.stdout)
        except Exception:
            print(f"  could not read {src}: {p.stderr[-300:]}")
            continue
        entries = [data] if video else (data.get("entries") or [])
        n = {"readable": 0, "unreadable": 0, "used": 0, "length": 0, "live": 0, "old": 0, "ok": 0}
        for e in entries:
            if not e:
                n["unreadable"] += 1
                continue
            n["readable"] += 1
            if e.get("id") in state["done"]:
                n["used"] += 1
                continue
            dur = e.get("duration") or 0
            if not (min_src <= dur <= 4 * 3600):
                n["length"] += 1
                continue
            if e.get("live_status") in ("is_live", "is_upcoming"):
                n["live"] += 1
                continue
            age_h = max((now - (e.get("timestamp") or now)) / 3600, 6)
            if age_h > 24 * MAX_AGE_DAYS:
                n["old"] += 1
                continue
            n["ok"] += 1
            found.append(((e.get("view_count") or 0) / age_h, e))
        print(f"  {src.split('?')[0]}: readable {n['readable']}, unreadable {n['unreadable']}, "
              f"already used {n['used']}, wrong length {n['length']}, live {n['live']}, "
              f"too old {n['old']}, usable {n['ok']}")
    found.sort(key=lambda x: x[0], reverse=True)
    return [e for _, e in found]


# --------------------------------------------------------- 2. download
def download(entry):
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir()
    url = entry.get("webpage_url") or f"https://www.youtube.com/watch?v={entry['id']}"
    run(ytdlp() + ["-f", f"bv*[height<={QUALITY}]+ba/b[height<={QUALITY}]",
                   "--merge-output-format", "mp4", "-o", str(WORK / "source.%(ext)s"), url])
    return str(WORK / "source.mp4"), url


def transcribe(video):
    from faster_whisper import WhisperModel
    try:
        import ctranslate2
        gpu = ctranslate2.get_cuda_device_count() > 0
    except Exception:
        gpu = False
    wav = str(WORK / "audio.wav")
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-t", str(MAX_ANALYZE_MIN * 60),
         "-vn", "-ac", "1", "-ar", "16000", wav])
    model = WhisperModel(os.environ.get("WHISPER_MODEL", "small"),
                         device="cuda" if gpu else "cpu",
                         compute_type="float16" if gpu else "int8")
    segs, info = model.transcribe(wav, word_timestamps=True, vad_filter=True)
    hindi = HINGLISH and info.language in ("hi", "ur")
    print(f"    spoken language: {info.language}" + (" -> Hinglish captions" if hindi else ""))
    if hindi:                              # Urdu and Hindi sound the same: read both as Hindi
        segs, info = model.transcribe(wav, language="hi", initial_prompt=HINGLISH_PROMPT,
                                      word_timestamps=True, vad_filter=True)
    sents, words = [], []
    for s in segs:
        text = s.text.strip()
        sents.append({"start": s.start, "end": s.end,
                      "text": hinglish_text(text) if hindi else text})
        for w in (s.words or []):
            tok = w.word.strip()
            if tok:
                words.append((w.start, w.end, hinglish_token(tok) if hindi else tok))
    return sents, words


# ------------------------------------------------- 3. pick best moments
def score(text, dur):
    t = text.lower()
    toks = re.findall(r"[a-z']+", t)
    if not toks:
        return 0
    s = 2 * sum(w in HOOKS for w in toks)
    s += 3 * sum(w in HOOKS for w in toks[:12])        # strong opening hook
    s += 1.5 * t.count("?") + t.count("!")
    s += 1 if any(c.isdigit() for c in t) else 0
    s -= 0.5 * sum(w in {"um", "uh"} for w in toks)
    s += min(len(toks) / dur, 4)                        # speech density
    return s


def pick_clips(sents):
    cands = []
    for i, a in enumerate(sents):
        pause = a["start"] - sents[i - 1]["end"] if i else 1.0
        for j in range(i, len(sents)):
            dur = sents[j]["end"] - a["start"]
            if dur > MAX_LEN:
                break
            if dur >= MIN_LEN:
                text = " ".join(x["text"] for x in sents[i:j + 1])
                if len(text.split()) / dur >= 1.2:       # skip silence / music
                    sc = score(text, dur) + (1 if pause > 0.6 else 0)
                    cands.append((sc, a["start"], sents[j]["end"], text))
                break
    cands.sort(reverse=True)
    chosen = []
    for c in cands:
        if all(c[2] < k[1] - 2 or c[1] > k[2] + 2 for k in chosen):
            chosen.append(c)
        if len(chosen) == CLIPS_PER_RUN:
            break
    return sorted(chosen, key=lambda c: c[1])


# -------------------------------------------- 4. animated captions + cut
def ts(t):
    t = max(t, 0)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def ass_head():
    w, h, size, outline, margin = (1920, 1080, 54, 4, 70) if LONG else (1080, 1920, 80, 7, 480)
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Default,Arial,{size},&H00FFFFFF,&H000000FF,&H00000000,&H64000000,-1,0,0,0,100,100,1,0,1,{outline},0,2,50,50,{margin},1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""


POP = r"{\c&H0000FFFF&}" if LONG else r"{\fscx88\fscy88\t(0,90,\fscx118\fscy118)\c&H0000FFFF&}"   # yellow word


def clean(w):
    w = re.sub(r"[^\w'%$!?]", "", w)
    return w if LONG else w.upper()


def make_ass(words, start, end, path):
    ws = [(a, b, clean(t)) for a, b, t in words if a >= start and b <= end and clean(t)]
    lines = []
    n = 5 if LONG else 3                                 # words on screen at a time
    for k in range(0, len(ws), n):
        chunk = ws[k:k + n]
        for i, (a, b, _) in enumerate(chunk):
            nxt = chunk[i + 1][0] if i + 1 < len(chunk) else b + 0.15
            parts = [(POP + t + r"{\r}") if j == i else t
                     for j, (_, _, t) in enumerate(chunk)]
            lines.append(f"Dialogue: 0,{ts(a - start)},{ts(nxt - start)},Default,,0,0,0,,{' '.join(parts)}")
    Path(path).write_text(ass_head() + "\n".join(lines), encoding="utf-8")


SR = 44100


def _band_noise(n, lo, hi, rng):
    import numpy as np
    X = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / SR)
    X[(f < lo) | (f > hi)] = 0
    return np.fft.irfft(X, n)


def _sfx_bank():
    """Sound effects made from scratch (no files, no copyright)."""
    import numpy as np
    rng = np.random.default_rng(7)

    def norm(y):
        return y / (np.max(np.abs(y)) + 1e-9)
    n = int(0.55 * SR)
    t = np.linspace(0, 1, n)
    whoosh = norm((_band_noise(n, 150, 1200, rng) * (1 - t) + _band_noise(n, 1500, 7000, rng) * t)
                  * np.sin(np.pi * t) ** 1.5)
    t = np.arange(int(0.16 * SR)) / SR
    pop = norm(np.sin(2 * np.pi * (1600 * t - 4000 * t * t)) * np.exp(-28 * t))
    t = np.arange(int(0.5 * SR)) / SR
    thud = norm(np.sin(2 * np.pi * (120 * t - 120 * t * t)) * np.exp(-7 * t))
    t = np.arange(int(0.7 * SR)) / SR
    ding = norm((np.sin(2 * np.pi * 1320 * t) + 0.35 * np.sin(2 * np.pi * 2640 * t)) * np.exp(-9 * t))
    return {"whoosh": whoosh, "pop": pop, "thud": thud, "ding": ding}


def sfx_events(rwords):
    """Where to put sounds: an intro whoosh, then a pop/ding on key words (not too often)."""
    ev = [(0.0, "whoosh", 0.32), (0.42, "thud", 0.30)]
    last, count = -9.0, 0
    for a, b, t in rwords:
        if a < 1.2 or count >= 5 or a - last < 2.5:
            continue
        w = re.sub(r"[^\w]", "", t.lower())
        if any(c.isdigit() for c in w) or w in MONEY:
            ev.append((max(a - 0.03, 0.0), "ding", 0.22))
        elif w in HOOKS or t.endswith(("!", "?")):
            ev.append((max(a - 0.03, 0.0), "pop", 0.30))
        else:
            continue
        last, count = a, count + 1
    return ev


def build_sfx(events, total, path):
    import numpy as np
    bank = _sfx_bank()
    n = int((total + 1.0) * SR)
    track = np.zeros(n)
    for t, kind, gain in events:
        i = int(max(t, 0.0) * SR)
        seg = bank[kind][: max(0, n - i)]
        track[i:i + len(seg)] += seg * gain
    y = np.clip(track, -1, 1)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.stack([y, y], axis=1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes(pcm.tobytes())


def keep_intervals(cw, start, end):
    """Stretches of the clip to keep: long silences are cut down to a short breath."""
    dur = end - start
    ws = [(a - start, b - start) for a, b, _ in cw]
    if len(ws) < 3:
        return [(0.0, dur)]
    pad, keep, cur = 0.15, [], max(0.0, ws[0][0] - 0.25)
    for (a0, b0), (a1, b1) in zip(ws, ws[1:]):
        if a1 - b0 > 0.7:
            keep.append((cur, b0 + pad))
            cur = a1 - pad
    keep.append((cur, min(dur, ws[-1][1] + 0.35)))
    keep = [(a, b) for a, b in keep if b - a > 0.2]
    return keep if keep and sum(b - a for a, b in keep) >= 8 else [(0.0, dur)]


def remap(cw, keep, start):
    """Word times after the silences are cut (relative to the new, shorter clip)."""
    out = []
    for a, b, t in cw:
        ra, rb, off = a - start, b - start, 0.0
        for ka, kb in keep:
            if ka - 1e-6 <= ra <= kb + 1e-6:
                out.append((ra - ka + off, min(rb, kb) - ka + off, t))
                break
            off += kb - ka
    return out


def clip_title(cw):
    out = []
    for _, _, t in cw[:14]:
        out.append(t)
        if re.search(r"[.!?]$", t):
            break
    return " ".join(out)


def render(video, start, end, ass, out, keep=None, sfx=None):
    parts = []
    if keep and len(keep) > 1:                              # cut the silences, then join the pieces
        k = len(keep)
        parts.append("[0:v]split=%d" % k + "".join(f"[v{i}]" for i in range(k)))
        parts.append("[0:a]asplit=%d" % k + "".join(f"[a{i}]" for i in range(k)))
        for i, (a, b) in enumerate(keep):
            parts.append(f"[v{i}]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS[tv{i}]")
            parts.append(f"[a{i}]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS[ta{i}]")
        parts.append("".join(f"[tv{i}][ta{i}]" for i in range(k)) + f"concat=n={k}:v=1:a=1[cv][ca]")
        vsrc, asrc = "[cv]", "[ca]"
    else:
        vsrc, asrc = "[0:v]", "[0:a]"
    if LONG:
        parts.append(f"{vsrc}scale=1920:1080:force_original_aspect_ratio=decrease,"
                     f"pad=1920:1080:(ow-iw)/2:(oh-ih)/2,ass={ass},setsar=1[v]")
    elif MODE == "crop":
        parts.append(f"{vsrc}crop=ih*9/16:ih,scale=1080:1920,ass={ass},setsar=1[v]")
    else:
        parts.append(f"{vsrc}split[sa][sb];[sa]scale=1080:1920,boxblur=25:5[bg];"
                     f"[sb]scale=1080:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,ass={ass},setsar=1[v]")
    if sfx:
        parts.append(f"{asrc}aformat=sample_rates=44100:channel_layouts=stereo[am];"
                     "[1:a]aformat=sample_rates=44100:channel_layouts=stereo[sf];"
                     "[am][sf]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
                     "loudnorm=I=-14:TP=-1.5:LRA=11[aout]")
    else:
        parts.append(f"{asrc}loudnorm=I=-14:TP=-1.5:LRA=11[aout]")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-ss", str(start), "-t", str(end - start), "-i", video]
    if sfx:
        cmd += ["-i", str(sfx)]
    cmd += ["-filter_complex", ";".join(parts), "-map", "[v]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-movflags", "+faststart", str(out)]
    run(cmd)


# ------------------------------------------------------ 5. YouTube upload
def login():
    import requests
    cid, sec = os.environ["YT_CLIENT_ID"], os.environ["YT_CLIENT_SECRET"]
    r = requests.post("https://oauth2.googleapis.com/device/code", timeout=30,
                      data={"client_id": cid, "scope": "https://www.googleapis.com/auth/youtube"}).json()
    print(f"\nOn your phone open: {r['verification_url']}\nEnter this code: {r['user_code']}\n")
    interval, deadline = r.get("interval", 5), time.time() + r["expires_in"]
    while time.time() < deadline:
        time.sleep(interval)
        t = requests.post(TOKEN_URL, timeout=30, data={
            "client_id": cid, "client_secret": sec, "device_code": r["device_code"],
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code"}).json()
        if "refresh_token" in t:
            Path("token.json").write_text(json.dumps(
                {"client_id": cid, "client_secret": sec, "refresh_token": t["refresh_token"]}))
            print("Connected. Save this as the YT_REFRESH_TOKEN secret:\n" + t["refresh_token"])
            return
        if t.get("error") == "slow_down":
            interval += 5
        elif t.get("error") != "authorization_pending":
            print("Login failed:", t)
            return
    print("Code expired - run login again.")


def access_token():
    import requests
    cid, sec, rt = (os.environ.get("YT_CLIENT_ID"), os.environ.get("YT_CLIENT_SECRET"),
                    os.environ.get("YT_REFRESH_TOKEN"))
    if not rt and Path("token.json").exists():
        tj = json.loads(Path("token.json").read_text())
        cid, sec, rt = tj["client_id"], tj["client_secret"], tj["refresh_token"]
    if not (cid and sec and rt):
        raise RuntimeError("Not logged in: run `python auto_channel.py login` first.")
    r = requests.post(TOKEN_URL, timeout=30, data={
        "client_id": cid, "client_secret": sec, "refresh_token": rt, "grant_type": "refresh_token"})
    r.raise_for_status()
    return r.json()["access_token"]


def upload(path, title, desc, tags, publish_at):
    import requests
    body = {"snippet": {"title": title, "description": desc, "tags": tags, "categoryId": "24"},
            "status": {"privacyStatus": "private" if publish_at else "public",
                       "selfDeclaredMadeForKids": False}}
    if publish_at:
        body["status"]["publishAt"] = publish_at
    size = os.path.getsize(path)
    r = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        timeout=60, data=json.dumps(body),
        headers={"Authorization": f"Bearer {access_token()}",
                 "Content-Type": "application/json; charset=UTF-8",
                 "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)})
    if r.status_code != 200:
        raise RuntimeError(f"Upload start failed {r.status_code}: {r.text[:300]}")
    with open(path, "rb") as f:
        r2 = requests.put(r.headers["Location"], data=f, timeout=900,
                          headers={"Content-Type": "video/mp4"})
    if r2.status_code not in (200, 201):
      raise RuntimeError(f"Upload failed {r2.status_code}: {r2.text[:300]}")
    return r2.json()["id"]


def next_slot(state):
    now = datetime.now(timezone.utc)
    last = datetime.fromisoformat(state["last_publish"]) if state.get("last_publish") else now
    slot = max(last + timedelta(hours=SPACING_HOURS), now + timedelta(hours=1))
    state["last_publish"] = slot.isoformat()
    return slot.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def make_meta(entry, text, url):
    first = re.split(r"(?<=[.!?])\s", text.strip())[0]
    who = entry.get("uploader") or entry.get("channel") or "the original creator"
    if LONG:
        title = first[:95].rstrip(" ,;:-")
        title = title[:1].upper() + title[1:]
        desc = f"{first}\n\nCredit: {who}\nOriginal video: {url}"
        return title, desc, [who, "highlights", "clips"]
    title = first[:80].rstrip(" ,;:-")
    title = title[:1].upper() + title[1:] + " #shorts"
    desc = f"{first}\n\nCredit: {who}\nFull video: {url}\n\n#shorts"
    return title, desc, [who, "shorts", "clips"]


# ------------------------------------------------------------------ main
def main():
    if len(sys.argv) > 1 and sys.argv[1] == "login":
        return login()
    if not CHANNELS:
        sys.exit("Add creator channel links (CHANNELS_IN_FILE or the CHANNELS variable).")
    state = load_state()

    print("1/5 Finding the fastest-rising video...")
    candidates = pick_trending(state)
    if not candidates:
        sys.exit("No new suitable video found (see the per-channel counts above).")

    print("2/5 Downloading...")
    entry = None
    for cand in candidates[:5]:
        print(f"    -> {cand.get('title')}")
        try:
            video, url = download(cand)
            entry = cand
            break
        except Exception as e:
            print(f"    could not download, skipping: {e}")
            state["done"].append(cand["id"])
            save_state(state)
    if not entry:
        sys.exit("Could not download any candidate video.")
    print("3/5 Transcribing...")
    sents, words = transcribe(video)
    clips = pick_clips(sents)
    print(f"4/5 Making {len(clips)} clips...")
    OUT.mkdir(exist_ok=True)
    uploaded = 0
    for n, (sc, st, en, text) in enumerate(clips, 1):
        cw = [w for w in words if w[0] >= st and w[1] <= en]
        keep = keep_intervals(cw, st, en) if TIGHTEN else [(0.0, en - st)]
        rw = remap(cw, keep, st)
        ass, mp4 = OUT / f"{entry['id']}_{n}.ass", OUT / f"{entry['id']}_{n}.mp4"
        sfx = None
        if SFX:
            try:
                sfx = WORK / "sfx.wav"
                build_sfx(sfx_events(rw), sum(b - a for a, b in keep), sfx)
            except Exception as e:
                print("    no sound effects this time:", e)
                sfx = None
        try:
            make_ass(rw, 0.0, 1e9, ass.as_posix())
            render(video, st, en, ass.as_posix(), mp4, keep, sfx)
        except Exception as e:                                # never lose the clip: fall back to a plain edit
            print("    edit failed, making the plain version:", e)
            make_ass([(a - st, b - st, t) for a, b, t in cw], 0.0, 1e9, ass.as_posix())
            render(video, st, en, ass.as_posix(), mp4)
        ass.unlink()
        if UPLOAD:
            title, desc, tags = make_meta(entry, clip_title(cw) or text, url)
            slot = next_slot(state)
            try:
                vid = upload(str(mp4), title, desc, tags, slot)
                uploaded += 1
                print(f"5/5 Uploaded clip {n}: https://youtu.be/{vid} (goes live {slot})")
            except Exception as e:
                print("Upload problem:", e)
                break                                     # likely quota/auth - stop for today
            save_state(state)
    if UPLOAD and clips and not uploaded:
        sys.exit("Nothing uploaded - fix the error above; this video will be retried next run.")
    state["done"].append(entry["id"])
    save_state(state)
    shutil.rmtree(WORK, ignore_errors=True)
    print("Done.")


if __name__ == "__main__":
    main()
