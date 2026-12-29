# Setup
Everything here works in a browser, including on an iPad. Keys go only into GitHub's secrets page, never in a chat.

1. **Instagram**: Settings > Account type and tools > Switch to professional account > Creator. Keep it public.
2. **Telegram**: nothing to create. Reuse the trading agent's bot token and chat id; this project only sends messages.
3. **Meta**: at developers.facebook.com create an app with the use case "Manage messaging & content on Instagram",
   owned by a business portfolio (Meta offers to create one). Under the API setup page add the Instagram account as a
   tester, accept the invite on instagram.com (Settings > Website permissions > Apps and websites > Tester invites),
   then choose "Generate token" with the permission `instagram_content_publish`. The token is shown once.
4. **Anthropic**: create a separate API key for this project with a small monthly limit.
5. **GitHub**: this repository is public, which keeps it free and gives the video a web address. Anyone can read the
   code, not the secrets.
6. **Secrets** (Settings > Secrets and variables > Actions > New repository secret):
   `SHEET_ID`, `BANNED_WORDS` (comma-separated names that must never appear), `ANTHROPIC_API_KEY`,
   `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `INSTAGRAM_TOKEN`.
7. **Check**: Actions > Check setup > Run workflow. It tries every key and says what works. It posts nothing.
8. **Web address**: Settings > Pages > Deploy from a branch > `gh-pages` (the branch appears after the first video).
9. **Pause**: the schedule runs by itself. To pause everything, add `ENABLED` = `false` on the Variables tab.
10. **Growth tracker**: at developers.facebook.com open the app's Instagram setup page, then Configure your app >
    configuration preview > Edit permissions, and add `instagram_manage_insights`. Then Generate access tokens >
    Generate token, and save it as a new secret, `INSTAGRAM_INSIGHTS_TOKEN`. Leave `INSTAGRAM_TOKEN` as it is: that key
    posts the videos. Then run Actions > Track growth > "check access". Without this key only followers are tracked.

11. **TikTok** (optional): connect the TikTok account in a free Buffer account, create a personal API key at
    publish.buffer.com/settings/api with all permissions (it lasts at most a year) and save it as the secret
    `BUFFER_API_KEY`. Then run Actions > Check setup. A selection of the videos made from then on also goes to TikTok
    (see `picked` in `paperbot/tiktok.py`), with its AI label and a shorter caption.
    If the TikTok name differs from the Instagram one, set the variable `TIKTOK_HANDLE`. Pause: `TIKTOK` = `false`.

## Automatic posting and its safety checks
Videos post without approval. A video is held back, with the reason sent to Telegram, if a number is not in the sheet,
a result reads the wrong way round, a banned word appears, BANNED_WORDS is empty, the paper-money notice is missing or
the file is faulty. A second Claude call fact-checks each script; if a script can't pass, a plain template built only
from the sheet is used. To retry a held video: Actions > Make video > Run workflow with its date.

To approve each video instead: set the variable `AUTO_POST` to `false` and use a new Telegram bot.

## Answers to comments
Every 30 minutes `paperbot/replies.py` answers new public comments on this account's own posts. Nobody approves the
answers. It never reads or answers private messages.

- Each answer opens with "AI reply" and is signed by the AI. It gives no financial advice, says nothing about who runs the
  project, and stays out of legal matters and talk about real people. When in doubt it stays silent.
- Insults, spam and attempts to steer it get no answer. Someone in distress gets one fixed, careful text. Legal, copyright,
  privacy and press matters go to Telegram as a link instead.
- Code checks each answer (links, names, numbers that aren't in our own texts, BANNED_WORDS), then a second Claude call
  reads it. If that reader has any doubt, nothing is posted.
- Limits: 30 comments a day, 4 per person a day, 3 answers under one comment, nothing older than 7 days.
- Pause: add the variable `REPLIES` = `false`. `ENABLED` = `false` pauses it too.
- Test: Actions > Check setup > "comment replies" tries the key; "sample replies" answers made-up comments. Neither posts.
- What was answered is stored encrypted on the branch `replies`, because it names people and this repository is public.
