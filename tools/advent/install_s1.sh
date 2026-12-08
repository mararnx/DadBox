#!/bin/sh
# Put the sender on S1 (~/dadbox-advent) and schedule it. Run from the repo root on the MacBook.
# Copies only what send_episode.py needs, plus the box's key file (mode 600, outside any repo).
set -eu
R=dadbox-advent
ssh s1 "mkdir -p $R/tools/advent/episodes $R/tools/advent/state $R/tools/fakebox $R/box/dadbox Library/Logs/dadbox-advent && chmod 700 $R"
rsync -t tools/advent/send_episode.py s1:$R/tools/advent/
rsync -t tools/fakebox/fakebox.py s1:$R/tools/fakebox/
rsync -t box/dadbox/__init__.py box/dadbox/container.py box/dadbox/state.py s1:$R/box/dadbox/
ssh s1 "umask 077; cat > $R/tools/fakebox/.env" < tools/fakebox/.env   # created 600, never world-readable
rsync -t tools/advent/ma.arnold.dadbox-advent.plist s1:Library/LaunchAgents/
ssh s1 "cd $R && { [ -x .venv/bin/python ] || /usr/bin/python3 -m venv .venv; } \
  && .venv/bin/pip install -q --disable-pip-version-check requests cryptography \
  && launchctl bootout gui/\$(id -u)/ma.arnold.dadbox-advent 2>/dev/null; \
  launchctl bootstrap gui/\$(id -u) ~/Library/LaunchAgents/ma.arnold.dadbox-advent.plist \
  && launchctl print gui/\$(id -u)/ma.arnold.dadbox-advent | grep -E 'state =|Hour|Minute'"
