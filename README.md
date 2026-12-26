# Paper robot
Turns a trading agent's daily blog (Google Sheet) into a narrated cut-paper video, checks it, and posts it
to Instagram as a Reel. A weekly round-up is made every Saturday.

**Paper money only. Not financial advice. Script, voice and animation are made with AI, and every post carries
Instagram's AI label.**

`sheet.py` facts -> `story.py` script (Claude, every number checked) -> `board.py` scenes -> `voice.py` + `sound.py`
-> `render.py` MP4 -> `telegram.py` notice -> `instagram.py` post. State and pending videos live on `gh-pages`.

- Preview on your own machine: `python -m paperbot make daily --date 2026-12-23 --preview out.mp4`
- Tests: `python -m pytest -q tests`
- Setup: see SETUP.md
- Fonts: Bowlby One, Old Standard TT, Archivo (SIL Open Font License). Voice: Kokoro (Apache 2.0).

`growth.py` tracks followers, reach and shares: read every morning, reported to Telegram on Tuesdays with a spreadsheet of
the whole history. The numbers are stored encrypted on the branch `growth` and are never printed in the logs. The key
comes from `TELEGRAM_BOT_TOKEN`, so changing that secret makes the stored history unreadable.
