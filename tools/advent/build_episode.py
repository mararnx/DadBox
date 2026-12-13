#!/usr/bin/env python3
"""build_episode — the parent's take plus Piep's voice, as one episode (ADR 0027).

    build_episode.py [--date 2026-12-09] [--piep-file clip.mp3] [--piep-only] [--no-papa]
    build_episode.py --voices                 list the account's voices
    build_episode.py --sample VOICE_ID …      one short Piep sample per voice, to choose by ear

Reads episodes/<date>.md (the `## PIEP` section) and the narration: either
episodes/<date>.dad1.m4a and .dad2.m4a (two takes, from studio.py) or
episodes/<date>.dad.m4a (one take, with a silence of two seconds or more where
Piep speaks). Renders
Piep with ElevenLabs, gives the voice a radio sound, puts it into the longest
silence of the take and writes episodes/<date>.m4a for send_episode.py.

{{name}} in the PIEP text cuts in episodes/sfx/name.wav at that point; the sound stays on this Mac.

Only the written PIEP text leaves this Mac; the recording never does.
The key: Keychain item dadbox.elevenlabs (or ELEVENLABS_API_KEY in tools/advent/.env,
gitignored). The voice: ELEVENLABS_VOICE_ID in that .env.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
EPISODES = HERE / "episodes"
FFMPEG = "/opt/homebrew/bin/ffmpeg"
API = "https://api.elevenlabs.io/v1"
MODEL = "eleven_multilingual_v2"
KEYCHAIN_ITEM = "dadbox.elevenlabs"
MIN_GAP_S = 1.5                     # a silence shorter than this is a breath, not Piep's slot
SAMPLE = "Hallo? Hallo! Hier spricht Piep, Bordingenieur der Sternschnuppe Sieben. Hört mich jemand?"
# A handheld radio: narrow band, a little grit, levelled like the narration.
# A friendly radio, not a robot: wide band, gentle compression, a little presence, no bit-crusher.
# The hiss lives in a quiet bed under the voice (build_cold), not in the voice itself.
RADIO = "highpass=f=180,lowpass=f=6500,acompressor=threshold=-18dB:ratio=3:attack=10:release=250,equalizer=f=2000:t=q:w=1:g=2"
LEVEL = "loudnorm=I=-16:TP=-1.5:LRA=11"


def load_env() -> None:
    f = HERE / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def api_key() -> str:
    key = os.environ.get("ELEVENLABS_API_KEY", "")
    if not key:                                     # preferred: this Mac's login Keychain, never a file
        r = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", KEYCHAIN_ITEM, "-w"],
                           capture_output=True, text=True)
        key = r.stdout.strip()
    if not key:
        sys.exit(f"no ElevenLabs key: Keychain item {KEYCHAIN_ITEM}, or ELEVENLABS_API_KEY in tools/advent/.env")
    return key


def ff(*args: str) -> str:
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostdin", *args], capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"ffmpeg failed:\n{r.stderr[-800:]}")
    return r.stderr


def piep_text(date: str) -> str:
    md = (EPISODES / f"{date}.md").read_text()
    m = re.search(r"^## PIEP\s*\n(.*?)(?=^## |\Z)", md, re.S | re.M)
    if not m:
        sys.exit(f"{date}.md has no '## PIEP' section")
    return re.sub(r"[ \t]*\n(?!\n)", " ", m.group(1)).strip()      # unwrap lines, keep paragraphs


def model() -> str:
    """ELEVENLABS_MODEL in .env picks it; eleven_v4 acts out [tags] such as [whispers]."""
    return os.environ.get("ELEVENLABS_MODEL", MODEL)


def tts(text: str, voice: str, out: Path) -> None:
    import requests
    m = model()
    if m.startswith("eleven_v4") or m.startswith("eleven_v3"):    # no style or speed on these; German stated
        body = {"text": text, "model_id": m, "language_code": "de", "seed": 2412,
                "voice_settings": {"stability": 0.5, "similarity_boost": 0.8}}
    else:                                                          # older models would read [tags] aloud
        body = {"text": re.sub(r"\[[^\]]*\]\s*", "", text), "model_id": m,
                "voice_settings": {"stability": 0.4, "similarity_boost": 0.8, "style": 0.5}}
    r = requests.post(f"{API}/text-to-speech/{voice}", params={"output_format": "mp3_44100_128"},
                      headers={"xi-api-key": api_key()}, timeout=180, json=body)
    if r.status_code != 200:
        sys.exit(f"ElevenLabs → {r.status_code} {r.text[:300]}")
    out.write_bytes(r.content)


SOUND = re.compile(r"\s*\{\{([\w-]+)\}\}\s*")       # {{name}} in the PIEP text: episodes/sfx/name.wav goes here


def render_piep(date: str) -> Path:
    """Cached by text and voice, so a rebuild costs nothing. {{name}} splits the text: the words
    on either side are rendered apart, and the sound is cut in here, on this Mac."""
    text, voice = piep_text(date), os.environ.get("ELEVENLABS_VOICE_ID", "")
    if not voice:
        sys.exit("ELEVENLABS_VOICE_ID is empty — choose one with --voices / --sample")
    pieces = SOUND.split(text)                          # words, name, words, name, …, words
    sounds = [EPISODES / "sfx" / f"{n}.wav" for n in pieces[1::2]]
    for f in sounds:
        if not f.exists():
            sys.exit(f"no sound {f.relative_to(HERE)}")
    clips = [say(date, t, voice) if t else None for t in pieces[0::2]]
    if not sounds:
        return clips[0]
    parts = [p for pair in zip(clips, sounds + [None]) for p in pair if p]
    fmt = "aformat=sample_fmts=s16:channel_layouts=mono:sample_rates=44100"
    graph = "".join(f"[{i}:a]{'' if p in sounds else LEVEL + ','}aresample=44100,{fmt},apad=pad_dur=0.45[a{i}];"
                    for i, p in enumerate(parts))
    graph += "".join(f"[a{i}]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=0:a=1[out]"
    out = EPISODES / f"{date}.piep.cut.wav"
    ff("-y", *[x for p in parts for x in ("-i", str(p))], "-filter_complex", graph, "-map", "[out]", str(out))
    return out


def say(date: str, text: str, voice: str) -> Path:
    tag = hashlib.sha256(f"{voice}\n{model()}\n{text}".encode()).hexdigest()[:10]
    out = EPISODES / f"{date}.piep.{tag}.mp3"
    if not out.exists():
        tts(text, voice, out)
        print(f"rendered Piep: {len(text)} characters → {out.name}")
    return out


def longest_gap(take: Path) -> tuple[float, float] | None:
    """The longest inner silence of the take, as (start, end) in seconds."""
    log = ff("-i", str(take), "-af", f"silencedetect=noise=-35dB:d={MIN_GAP_S}", "-f", "null", "-")
    total = re.search(r"Duration: (\d+):(\d+):([\d.]+)", log)
    length = int(total[1]) * 3600 + int(total[2]) * 60 + float(total[3])
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", log)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", log)]
    gaps = [(s, e) for s, e in zip(starts, ends) if s > 1.0 and e < length - 1.0]   # not the lead-in or the tail
    return max(gaps, key=lambda g: g[1] - g[0]) if gaps else None


def build_two(date: str, piep: Path, one: Path, two: Path) -> Path:
    """Two takes from the recorder (studio.py): part 1, Piep, part 2. Silence at the cut ends is trimmed."""
    out = EPISODES / f"{date}.m4a"
    static = "anoisesrc=d=0.35:c=pink:a=0.12,highpass=f=800,afade=t=in:d=0.05,afade=t=out:st=0.2:d=0.15"
    trim = "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.15"
    part = (f"aresample=44100,{trim},areverse,{trim},areverse,{LEVEL},aformat=channel_layouts=mono")
    graph = (f"[0:a]{part}[a];[2:a]{part}[b];"
             f"[1:a]aresample=44100,{RADIO},{LEVEL},aformat=channel_layouts=mono[p];{static}[s1];{static}[s2];"
             f"[a][s1][p][s2][b]concat=n=5:v=0:a=1[out]")
    ff("-y", "-i", str(one), "-i", str(piep), "-i", str(two), "-filter_complex", graph, "-map", "[out]",
       "-ac", "1", "-ar", "44100", "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", str(out))
    print(f"wrote {out.relative_to(HERE)}")
    return out


BLIP = EPISODES / "sfx" / "blip.m4a"        # the signature opening; chosen by ear from sfx/blip-*.m4a


def cold_open(date: str) -> bool:
    """The 'half real' frame: no narrator intro; ## PIEP, then perhaps ## PAPA (Papa as himself)."""
    md = (EPISODES / f"{date}.md").read_text()
    return "## PAPA 1" not in md


def papa_speaks(date: str) -> bool:
    return "## PAPA" in (EPISODES / f"{date}.md").read_text()


def build_cold(date: str, piep: Path, take: Path | None) -> Path:
    """Blip, Piep's transmission, the signal breaking up; then, if he speaks, a beat of silence and Papa."""
    out = EPISODES / f"{date}.m4a"
    if not BLIP.exists():
        sys.exit(f"no opening blip: copy one of sfx/blip-*.m4a to {BLIP.relative_to(HERE)}")
    trim = "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.15"
    mono = "aformat=channel_layouts=mono:sample_rates=44100"
    crackle = "anoisesrc=d=0.4:c=pink:a=0.10,highpass=f=800,afade=t=in:d=0.05,afade=t=out:st=0.25:d=0.15," + mono
    lost = "anoisesrc=d=1.6:c=pink:a=0.14,highpass=f=600,lowpass=f=5000,afade=t=out:st=0.3:d=1.3," + mono
    # A clip with sounds cut in is levelled already, word by word; loudnorm again would lift a soft knock.
    level = "volume=6dB,alimiter=limit=0.84:level=disabled" if piep.name.endswith(".cut.wav") else LEVEL
    graph = (f"[0:a]{mono}[blip];{crackle}[c];"
             f"[1:a]aresample=44100,{RADIO},{level},{mono}[p0];"
             f"anoisesrc=c=pink:a=0.012,highpass=f=900,lowpass=f=7000,{mono}[hiss];"
             "[p0][hiss]amix=inputs=2:duration=first:normalize=0[p];"
             f"{lost}[l];")
    inputs = ["-i", str(BLIP), "-i", str(piep)]
    if take:
        graph += ("anullsrc=r=44100:cl=mono,atrim=duration=0.8[gap];"
                  f"[2:a]aresample=44100,{trim},areverse,{trim},areverse,{LEVEL},{mono}[d];"
                  "[blip][c][p][l][gap][d]concat=n=6:v=0:a=1[out]")
        inputs += ["-i", str(take)]
    else:
        graph += "[blip][c][p][l]concat=n=4:v=0:a=1[out]"
    ff("-y", *inputs, "-filter_complex", graph, "-map", "[out]",
       "-ac", "1", "-ar", "44100", "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", str(out))
    print(f"wrote {out.relative_to(HERE)}")
    return out


def build(date: str, piep: Path, no_papa: bool = False) -> Path:
    if cold_open(date):
        if no_papa or not papa_speaks(date):
            return build_cold(date, piep, None)
        take = next((p for p in (EPISODES / f"{date}.dad.m4a", EPISODES / f"{date}.dad1.m4a") if p.exists()), None)
        if not take:
            sys.exit(f"no take: record Papa's ending as episodes/{date}.dad.m4a first")
        return build_cold(date, piep, take)
    one, two = EPISODES / f"{date}.dad1.m4a", EPISODES / f"{date}.dad2.m4a"
    if one.exists() and two.exists():
        return build_two(date, piep, one, two)
    take = next((EPISODES / f"{date}.dad.{e}" for e in ("m4a", "wav", "mp3") if (EPISODES / f"{date}.dad.{e}").exists()), None)
    if not take:
        sys.exit(f"no take: record episodes/{date}.dad.m4a first")
    out = EPISODES / f"{date}.m4a"
    gap = longest_gap(take)
    static = "anoisesrc=d=0.35:c=pink:a=0.12,highpass=f=800,afade=t=in:d=0.05,afade=t=out:st=0.2:d=0.15"
    voice = f"[1:a]aresample=44100,{RADIO},{LEVEL},aformat=channel_layouts=mono[p]"
    if gap:
        print(f"Piep goes into the pause at {gap[0]:.1f}–{gap[1]:.1f} s")
        graph = (f"[0:a]aresample=44100,{LEVEL},aformat=channel_layouts=mono,asplit[a0][b0];"
                 f"[a0]atrim=end={gap[0] + 0.3:.2f},asetpts=PTS-STARTPTS[a];"
                 f"[b0]atrim=start={gap[1] - 0.3:.2f},asetpts=PTS-STARTPTS[b];"
                 f"{voice};{static}[s1];{static}[s2];"
                 f"[a][s1][p][s2][b]concat=n=5:v=0:a=1[out]")
    else:
        print("no pause of 1.5 s or more in the take — Piep goes first")
        graph = (f"[0:a]aresample=44100,{LEVEL},aformat=channel_layouts=mono[a];"
                 f"{voice};{static}[s1];{static}[s2];[s1][p][s2][a]concat=n=4:v=0:a=1[out]")
    ff("-y", "-i", str(take), "-i", str(piep), "-filter_complex", graph, "-map", "[out]",
       "-ac", "1", "-ar", "44100", "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", str(out))
    print(f"wrote {out.relative_to(HERE)}")
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--date", default=datetime.now(ZoneInfo("Europe/Zurich")).strftime("%Y-%m-%d"))
    p.add_argument("--piep-file", help="use this clip for Piep instead of rendering one")
    p.add_argument("--piep-only", action="store_true", help="render Piep's clip and stop")
    p.add_argument("--no-papa", action="store_true", help="mix without Papa's ending (a fallback until the take exists)")
    p.add_argument("--voices", action="store_true")
    p.add_argument("--sample", nargs="+", metavar="VOICE_ID")
    a = p.parse_args()
    load_env()

    if a.voices:
        import requests
        r = requests.get(f"{API}/voices", headers={"xi-api-key": api_key()}, timeout=30)
        if r.status_code != 200:
            sys.exit(f"ElevenLabs → {r.status_code} {r.text[:300]}")
        for v in r.json()["voices"]:
            labels = v.get("labels") or {}
            print(f"{v['voice_id']}  {v['name']:<28} {labels.get('gender', ''):<8} {labels.get('age', ''):<12} {labels.get('description', '')}")
        return
    if a.sample:
        (EPISODES / "samples").mkdir(exist_ok=True)
        for n, voice in enumerate(a.sample, 1):
            with tempfile.TemporaryDirectory() as d:
                raw = Path(d) / "raw.mp3"
                tts(SAMPLE, voice, raw)
                out = EPISODES / "samples" / f"{n}-{voice}.m4a"
                ff("-y", "-i", str(raw), "-af", f"{RADIO},{LEVEL}", "-ac", "1", "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", str(out))
                print(f"{n}: {out.relative_to(HERE)}")
        return

    piep = Path(a.piep_file) if a.piep_file else render_piep(a.date)
    if not a.piep_only:
        build(a.date, piep, no_papa=a.no_papa)


if __name__ == "__main__":
    main()
