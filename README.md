# Paper robot
Turns a trading agent's daily blog (Google Sheet) into a narrated cut-paper video, checks it, and posts it
to Instagram as a Reel. At most one automatic video a day
(`plan()` in `__main__.py`):

- **Tuesday, robot face-off** (`duel`): the three robots next to each other.
- **Thursday, one trade or headline** (`trade`, else `story`): also a trade that is still open.
- **Saturday, the week in review** (`weekly`): how steady each robot is, and each one against the S&P 500 and Nvidia.
- **Sunday, what we changed** (`changes`): only when something changed that week.
- **When it happens** (`event`): a robot's first trade, a win or loss above 1% of its pot, or a robot doing the opposite of the AI's call.
- **The month in review** (`monthly`): on the last day of the month, after the close.

There is no daily recap any more; the blog tells every trading day. `make daily` still works by hand.

Nothing is made for days when the US stock market is closed (`paperbot/market.py`).

**Paper money only for now, until the AI proves itself. Not financial advice. Script, voice and animation are made with AI, and every post carries
Instagram's AI label.**

`sheet.py` facts -> `story.py` script (Claude, every number checked) -> `board.py` scenes -> `voice.py` + `sound.py`
-> `render.py` MP4 -> `telegram.py` notice -> `instagram.py` post. State and pending videos live on `gh-pages`.

- Preview on your own machine: `python -m paperbot make duel --date 2027-01-05 --preview out.mp4`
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
