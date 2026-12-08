# Advent story

A story in daily episodes, sent to the box as ordinary parent messages
([ADR 0027](../../docs/decisions/0027-story-character-voice.md)). Scripts and
audio live in `episodes/` (gitignored: private, and this repo is public).

Each episode opens cold: a blip (`episodes/sfx/blip.m4a`), then Piep's
transmission. Day 1 is Piep only; from day 2 Papa closes as himself.

Each day:

1. The script is `episodes/<date>.md`: a `## PIEP` section and, from day 2, a
   `## PAPA` section. Papa records his part as `episodes/<date>.dad.m4a`.
2. `~/.venvs/dadbox/bin/python tools/advent/build_episode.py --date <date>`
   renders Piep (ElevenLabs, from the `## PIEP` text only; `[brackets]` are
   acting directions for the expressive model), adds the radio sound and the
   blip, and writes `episodes/<date>.m4a`.
3. `push_episodes.sh` copies finished episodes to S1 (the always-on Mac at
   home). S1 runs `send_episode.py` at 07:01 (`ma.arnold.dadbox-advent.plist`)
   and sends the day's file as `parent-a`, once, never during the box's quiet
   hours. `--dry-run` shows what it would do. Set up or update S1 with
   `tools/advent/install_s1.sh`; S1's log is
   `~/Library/Logs/dadbox-advent/send.log` there.

Keys: the ElevenLabs key in this Mac's Keychain as `dadbox.elevenlabs`;
`ELEVENLABS_VOICE_ID` and `ELEVENLABS_MODEL` in `tools/advent/.env`; the box's
in `tools/fakebox/.env`. Choose the voice with `build_episode.py --voices` and
`--sample VOICE_ID …`.

Don't send a normal message between an episode and the child's answer: Play
with nothing new replays only the latest message.
