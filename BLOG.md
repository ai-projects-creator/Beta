# The blog
It runs by itself: every 15 minutes the posting job looks for a new daily log in the sheet and publishes it as a story.

- **What it writes**: one story per log, with tables of the trades, the robots and the headlines, an AI-made picture, and one
  line to share. Weeks get a page of their own from Saturday on, and months from
  their last day on, with the numbers of the monthly video. `paperbot/months/<YYYY-MM>.md` adds a story line to such a page.
- **Running question**: can a robot make steady money, and so earn the right to trade the project's own real money? Every mention of paper money says that it is
  for now, until the AI proves itself. Readers are never invited to invest, to copy trades or to give money.
- **Checks**: numbers must be in the log or the trade list; names in `BANNED_WORDS`, addresses and keys stop a post; a second
  Claude call looks for mistakes, private details, advice, and brands, writing or people in the picture. After 6 failed runs a
  plain post with only the numbers goes online, and Telegram says so.
- **Pictures**: Claude picks and places flat shapes and `picture.py` draws them, so a picture can't hold text, logos or real
  people. Each file carries the IPTC mark for AI-made media.
- **Videos**: once a video is on Instagram, its link is added to the post or week it belongs to. Nothing loads from Instagram
  before the reader taps Play.
- **Storage**: `data/<date>.json` on `gh-pages` is the post, and the pages are drawn from it again at each run. To correct a
  post, change that file. To write it again, delete it.
- **Pause**: the variable `BLOG` = `false`. `ENABLED` = `false` pauses it together with the videos.
- **Test**: Actions > Try a script > kind "blog" and a date. It prints the story and publishes nothing.
- **Introduction**: the four pages under "New here?" are files in `paperbot/guides`, with the matching video that is pinned on
  Instagram. Change them when the robots' rules, the costs or the parts of the system change.
- The stories up to 25 December 2026 are in `paperbot/posts`; they were written before the blog existed. A file there also replaces
  the automatic story of its day, for example when the log is rewritten later.
  `<date>-<words>.md` is an extra story next to the one of that day. It goes online at once; `nr` sets the order within a day, and a changed
  `updated` replaces the stored story.
