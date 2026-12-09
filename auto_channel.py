RuntimeError(f"Upload failed {r2.status_code}: {r2.text[:300]}")
    return r2.json()["id"]


def next_slot(state):
    now = datetime.now(timezone.utc)
    last = datetime.fromisoformat(state["last_publish"]) if state.get("last_publish") else now
    slot = max(last + timedelta(hours=SPACING_HOURS), now + timedelta(hours=1))
    state["last_publish"] = slot.isoformat()
    return slot.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def make_meta(entry, text, url):
    first = re.split(r"(?<=[.!?])\s", text.strip())[0]
    title = first[:80].rstrip(" ,;:-") + " #shorts"
    who = entry.get("uploader") or entry.get("channel") or "the original creator"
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
    entry = pick_trending(state)
    if not entry:
        sys.exit("No new suitable video found.")
    print(f"    -> {entry.get('title')}")

    print("2/5 Downloading...")
    video, url = download(entry)
    print("3/5 Transcribing...")
    sents, words = transcribe(video)
    clips = pick_clips(sents)
    print(f"4/5 Making {len(clips)} clips...")
    OUT.mkdir(exist_ok=True)
    uploaded = 0
    for n, (sc, st, en, text) in enumerate(clips, 1):
        ass, mp4 = OUT / f"{entry['id']}_{n}.ass", OUT / f"{entry['id']}_{n}.mp4"
        make_ass(words, st, en, ass.as_posix())
        render(video, st, en, ass.as_posix(), mp4)
        ass.unlink()
        if UPLOAD:
            title, desc, tags = make_meta(entry, text, url)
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
