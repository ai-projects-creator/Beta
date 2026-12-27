# Paper robot
Turns a trading agent's daily blog (Google Sheet) into a narrated cut-paper video, checks it, and posts it
to Instagram as a Reel. There are four series:

- **Daily recap**: every trading day.
- **Trade of the day**: one trade and what it teaches, on days when a trade closed.
- **The week in review**: every Saturday.
- **What we changed**: Sundays, only when the system changed that week.
- **The big story**: when a stock moved at least 5% within an hour of a headline the AI had read. At most 2 a week.
- **The month in review**: on the last day of the month, after the close: spend, results, comparison, discoveries and lessons.

Nothing is made for days when the US stock market is closed (`paperbot/market.py`).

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

## Blog
`blog.py` turns the agent's daily log into a public story (Claude, every number checked, then a second Claude call reads the
text and looks at the picture), `picture.py` draws the cut-paper illustration and `site.py` draws the pages. It runs after
every posting run and publishes to GitHub Pages, next to the videos. Details: BLOG.md.
