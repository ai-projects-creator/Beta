{"card": "How a trade happens", "video": "decision", "title": "From headline to trade: how 1,900 stories became 3", "standfirst": "What happens between breaking news and a robot pressing 'buy'. Spoiler: usually nothing.", "short": ["A quick AI throws most headlines away, and a more careful one studies the few that are left.", "Fixed rules make the decision, based on how often calls like this one were right before.", "The way out is planned before the robot buys, and every call is checked afterwards."], "takeaway": "The AI has an opinion. The rules have the last word.", "summary": "How our AI trading bot decides, step by step: from thousands of headlines a day to a handful of paper trades, and how it checks itself.", "picture": {"background": "green", "mood": "worried", "arms": "up", "robot_x": 880, "robot_size": 1.1, "hat": false, "alt": "A cardboard robot watches newspapers go through a big sieve.", "props": [{"name": "newspapers", "x": 250, "y": 200, "size": 1.0, "tilt": -10}, {"name": "sieve", "x": 470, "y": 400, "size": 1.45, "tilt": 0}], "extra_shapes": []}}
A headline lands. Somewhere in it is a company, a number and a lot of excitement. The robot now has to answer the question that every one of us faces with a phone in hand: does this matter, or is it just loud?

## Step 1: the bouncer
A small, quick AI gives each headline a score from 0 to 100 for how much it could matter to a stock on our list. Most are turned away at the door. So is old news, and so is everything that arrives while the market is closed.

This is what that looked like on 23 December 2026:

| What happened to the headline | Headlines
| Arrived while the market was closed | 1,448
| Not important enough | 392
| Old news | 45
| Read closely, then "no trade" | 22
| Read closely, then a trade | 3

## Step 2: the analyst
The survivors go to a slower, more careful AI. It works out what happened, whether it is really new, which way the price could go, how far, and how much of that has **already** happened. Good news that everybody expected moves nothing.

## Step 3: the rule book
Here the AI loses its vote. Plain code, without any AI, looks up how often calls of this kind were right before, from this kind of source and about this kind of news. It ignores how sure the AI says it is, because we checked: that said nothing about being right.

If the odds are too low, nothing happens. If the price has already made most of its move, nothing happens. Nothing happens a lot.

## Step 4: the way out, first
Before a robot trades, it has already decided when to leave: at which profit, at which loss and at what time. Each limit fits the stock, because a jumpy one needs more room than a calm one.

## Step 5: the report card
One hour and 4 hours later we look at what the price really did, also for the trades that were **not** made. By 24 December the AI had the direction right 69 out of 142 times. That is 49%, so for now a coin is a serious rival.

That number is why the experiment exists. The interesting part is finding out which kinds of news beat the coin, if any do.
