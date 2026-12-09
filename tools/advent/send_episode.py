#!/usr/bin/env python3
"""send_episode — today's advent episode, to the box, as parent-a.

    send_episode.py [--date 2026-12-09] [--dry-run] [--now] [--again]

Looks for tools/advent/episodes/<date>.m4a (or .mp3/.wav/.ogg, converted to
AAC with ffmpeg), seals it with the family key and uploads it through
fakebox's client, exactly as the app would. Safe to run twice: a date that
was sent is never sent again (state/sent.json), and an interrupted upload is
resumed under the same message id.

Refuses during the box's quiet hours unless --now, so the chime is heard.
Config: tools/fakebox/.env. Runs on S1, which never sleeps: launchd at 07:01
(ma.arnold.dadbox-advent.plist). Episodes get there with push_episodes.sh.
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "fakebox"))
import fakebox as fb  # noqa: E402

EPISODES = HERE / "episodes"
STATE = HERE / "state"
SENT = STATE / "sent.json"
FFMPEG, FFPROBE = "/opt/homebrew/bin/ffmpeg", "/opt/homebrew/bin/ffprobe"


def log(msg: str) -> None:
    line = f"{datetime.now().isoformat(timespec='seconds')}  {msg}"
    print(line)
    STATE.mkdir(exist_ok=True)
    with (STATE / "log.txt").open("a") as f:
        f.write(line + "\n")


def find_episode(date: str) -> Path | None:
    for ext in ("m4a", "mp3", "wav", "ogg"):
        p = EPISODES / f"{date}.{ext}"
        if p.exists():
            return p
    return None


def streamable(audio: bytes) -> bool:
    """The box decodes from a pipe (ffmpeg -i pipe:0), so the moov index must come before mdat."""
    i = 0
    while i + 8 <= len(audio):
        size, kind = struct.unpack(">I4s", audio[i:i + 8])
        if kind == b"moov":
            return True
        if kind == b"mdat" or size < 8:
            return False
        i += size
    return False


def as_m4a(src: Path) -> bytes:
    """AAC-LC mono in M4A (codec 3), what the app sends, with the index first (faststart)."""
    if src.suffix == ".m4a":
        audio = src.read_bytes()
    else:
        if not Path(FFMPEG).exists():
            sys.exit(f"{src.name}: only .m4a can be sent from a Mac without ffmpeg")
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "ep.m4a"
            subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(src), "-ac", "1", "-ar", "44100",
                            "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", str(out)], check=True)
            audio = out.read_bytes()
    if not streamable(audio):
        log(f"{src.name}: moov after mdat — the box cannot play it from a pipe; rebuild with faststart. Not sent.")
        sys.exit(3)
    return audio


def duration_ms(src: Path) -> int:
    """ffprobe where it is installed (the MacBook), else macOS's own afinfo (S1)."""
    if Path(FFPROBE).exists():
        out = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration",
                              "-of", "csv=p=0", str(src)], check=True, capture_output=True, text=True)
        return round(float(out.stdout.strip()) * 1000)
    out = subprocess.run(["/usr/bin/afinfo", str(src)], check=True, capture_output=True, text=True).stdout
    m = re.search(r"estimated duration: ([\d.]+) sec", out)
    if not m:
        sys.exit(f"afinfo could not read the length of {src.name}")
    return round(float(m.group(1)) * 1000)


def in_quiet_hours(q: dict) -> bool:
    now = datetime.now(ZoneInfo(q["tz"])).strftime("%H:%M")
    start, end = q["start"], q["end"]
    return (start <= now < end) if start < end else (now >= start or now < end)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--date", default=datetime.now(ZoneInfo("Europe/Zurich")).strftime("%Y-%m-%d"))
    p.add_argument("--dry-run", action="store_true", help="everything but the upload")
    p.add_argument("--now", action="store_true", help="send even in quiet hours (no chime)")
    p.add_argument("--again", action="store_true", help="send a date that was already sent")
    a = p.parse_args()

    sent = json.loads(SENT.read_text()) if SENT.exists() else {}
    entry = sent.get(a.date)
    if entry and entry.get("state") == "complete" and not a.again:
        log(f"{a.date}: already sent as {entry['id']} — nothing to do")
        return

    src = find_episode(a.date)
    if not src:
        log(f"{a.date}: no episode file in {EPISODES} — nothing sent")
        sys.exit(1)

    fb.load_env()
    c = fb.Client("parent-a")
    status = c.call("GET", "/device/status").json()
    quiet = in_quiet_hours(status["settings"]["quiet_hours"])
    ms = duration_ms(src)
    audio = as_m4a(src)
    max_seq = c.call("GET", "/messages?limit=1").json().get("max_seq") or 0
    log(f"{a.date}: {src.name}, {ms / 1000:.0f} s, {len(audio)} bytes; box late={status.get('late')}, "
        f"quiet hours now={quiet}, next seq {max_seq + 1}")
    if a.dry_run:
        log("dry run — nothing sent")
        return
    if quiet and not a.now:
        log("quiet hours on the box — not sent (use --now to send without the chime)")
        sys.exit(2)

    outbox = c.dir / "outbox"
    if entry and entry.get("state") == "uploading" and (outbox / f"{entry['id']}.dbx").exists() and not a.again:
        mid = entry["id"]                                   # an upload that was cut off: same id, same bytes
        log(f"resuming {mid}")
    else:
        mid, key_id = fb.ulid(), min(c.keys)
        container = fb.seal(audio, message_id=mid, key=c.keys[key_id], key_id=key_id,
                            codec=fb.CODEC_AAC_M4A, duration_ms=ms)
        meta = {"seq": max_seq + 1, "to": "box", "created_at": datetime.now(timezone.utc).isoformat(),
                "time_ok": True, "duration_ms": ms, "codec": fb.CODEC_AAC_M4A, "key_id": key_id,
                "bytes": len(container)}
        (outbox / f"{mid}.dbx").write_bytes(container)
        for _ in range(5):                                  # the app shares this counter: ADR 0025
            r = c.http.put(f"{c.url}/messages/{mid}", json=meta, timeout=30)
            if r.status_code == 409 and "max_seq" in r.text:
                meta["seq"] = r.json()["max_seq"] + 1
                continue
            if r.status_code >= 400:
                sys.exit(f"PUT /messages/{mid} → {r.status_code} {r.text}")
            break
        else:
            sys.exit("seq conflict five times running — giving up")
        (outbox / f"{mid}.json").write_text(json.dumps(meta))
        (c.dir / "seq").write_text(str(meta["seq"]))
        sent[a.date] = {"id": mid, "seq": meta["seq"], "state": "uploading", "file": src.name}
        STATE.mkdir(exist_ok=True)
        SENT.write_text(json.dumps(sent, indent=2))

    fb.upload(c, mid)
    sent[a.date]["state"] = "complete"
    sent[a.date]["sent_at"] = datetime.now().isoformat(timespec="seconds")
    SENT.write_text(json.dumps(sent, indent=2))
    log(f"{a.date}: sent as {mid}")


if __name__ == "__main__":
    main()
