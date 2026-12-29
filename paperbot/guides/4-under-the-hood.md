{"card": "What it's made of", "video": "vision", "title": "Under the hood: what the robots are made of, and what keeps breaking", "standfirst": "Two AI models, 21 news feeds, a rule book and a small AI budget. Plus the hard parts nobody puts in the brochure.", "short": ["The system is small: one cloud server, two AI models, a rule book in Python and a paper-trading account per robot.", "Reading the news costs roughly $1 to $1.70 on a normal trading day, with a hard limit.", "The worst bugs so far were very ordinary: old prices, unclear instructions and limits that were too tight."], "takeaway": "Most of our bugs had nothing to do with intelligence.", "summary": "The tech stack of our AI trading bot: Claude, Python, Alpaca paper trading and 21 news feeds, what it costs, and the bugs we ran into.", "picture": {"background": "orange", "mood": "happy", "arms": "one up", "robot_x": 310, "robot_size": 1.1, "hat": false, "alt": "A cardboard robot shows its gears, with a laptop and a wrench beside it.", "props": [{"name": "gears", "x": 700, "y": 250, "size": 1.4, "tilt": 0}, {"name": "laptop", "x": 960, "y": 440, "size": 1.3, "tilt": 0}, {"name": "wrench", "x": 690, "y": 470, "size": 0.9, "tilt": 25}], "extra_shapes": []}}
It started with a question to an AI: could you trade for a human, with nobody stepping in? It said yes. AIs do that. So the owner of the project asked it to build the thing, and to prove it.

Nearly all the code you see at work here was written by Claude, an AI made by Anthropic. This is what came out.

| Part | What it does
| A small cloud server | Runs day and night
| 21 news feeds | Bring in the headlines
| Claude Haiku | Skims every headline that arrives in time
| Claude Sonnet | Studies the few that matter
| A rule book in Python | Makes the final decision
| Alpaca, an online broker | Places the paper trades
| A SQLite database | Remembers every headline, call and trade
| Telegram and Google Sheets | Let the owner follow along

This blog and the videos run separately. They get the day's log and the list of trades, and can't touch the robots.

## What it costs
On a normal trading day the reading costs between $1 and $1.70. A hard limit of €2 a day and €25 a month stops the AI before it can read us into debt.

## What went wrong so far
• **We forgot the scale.** We asked for a score and didn't say out of how many. The AI used 0 to 3, we expected 0 to 100, and the robots [bought nothing all day](../../posts/2026-12-14/).
• **Old price tags.** The first trade [lasted one minute](../../posts/2026-12-16/), because the safety net was hung above the price the robot had really paid.
• **Noise dressed up as news.** Our first exits were so tight that a stock's normal wobble ended most trades. We [rebuilt them on Christmas Day](../../posts/2026-12-25/).

## What is still hard
• **Speed.** By the time a headline reaches us, professionals have often moved the price already.
• **Confidence.** The AI sounds equally sure when it is right and when it is wrong.
• **Costs.** Every trade pays for the spread, slippage and commission before it can earn a cent.
• **Patience.** With a handful of trades, luck and skill look exactly the same.

## Where this could go
The long-term idea is an AI that could look after the project's own real money. It would have to earn that with a long and proven record, and it is nowhere near one. So it is paper money for now, until the AI proves itself, and we write down what happens.
