# ADR 0027 — A synthetic voice for a story character

**Date:** 2026-12-07
**Status:** accepted for the advent story of December 2026 (user decision).
Narrows what "no speech services" covers; changes nothing on the box, the
server or the app.

## Context

- The rule reads "no transcription, no speech services, no third-party
  analytics, ever". It exists so that nothing a child or a parent *says* is
  ever heard, stored or processed by a third party.
- For Advent the parent sends a story in 16 daily episodes (9–24 December).
  The parent narrates. One fictional character, Piep, speaks in a voice that
  is not the parent's.
- The box's own two spoken lines are rendered offline with Kokoro
  ([ADR 0024](0024-no-status-leds-record-says-ready.md) §10). Kokoro was
  judged by ear for an adult status line; a character for a child, in German,
  wants a more expressive voice than it gives.

## Decision

- **Piep's lines are rendered with ElevenLabs text-to-speech**, on the Mac,
  from text written for the story. `tools/advent/build_episode.py` does it.
- **Only written story text goes to the service.** Never a recording, never
  anything the child said, not even retold: Piep's lines address the child as
  "Chefingenieur" and carry no name, place or quote.
- **No recording is ever sent for cloning, transcription or clean-up.** The
  parent's narration is cut and mixed locally with `ffmpeg`.
- The finished episode is an ordinary parent message: sealed on the Mac with
  the family key and uploaded as `parent-a`
  (`tools/advent/send_episode.py`). The server and the box cannot tell it
  from one recorded in the app.
- The rule now reads: **nothing anyone says into the box or the app goes to
  a transcription or speech service; nothing on the box or the server uses
  one.**

## Consequences

- What the child answers with Record reaches the story only through the
  parent, who listens in the app and decides what to retell.
- Episodes and scripts stay out of this public repo
  (`tools/advent/episodes/` is gitignored).
- A cloned parent voice is ruled out, not merely unused: it would need a
  recording sent to the service.
- A later story may reuse this; anything wider than a fictional character
  from written text needs a new decision.

## Revision, 16 December 2026: one local transcription

The parent allowed one exception, for one message: the child's 16-second
answer of 16 December (message `01M9YR2CXFGBHENY7PM2QT41X6`) was transcribed
**on the parent's Mac, offline**, with whisper.cpp 1.9.6 (Homebrew) and the
model `ggml-large-v3-turbo-q5_0.bin`. The decrypted audio was written to a
private temporary folder and deleted right after; the transcript was not
saved. Nothing went to a service.

This is not a standing permission. Every other answer still reaches the story
through the parent. Another transcription needs the parent's yes for that
message, and anything on the box, the server or the app still never uses one.
