{"card": "How a trade happens", "video": "decision", "title": "From headline to trade: how 1,900 stories became 3", "standfirst": "What happens between breaking news and a robot pressing 'buy'. Spoiler: usually nothing.", "short": ["A quick AI throws most headlines away, and a more careful one studies the few that are left.", "Fixed rules make the decision. The AI only gives its opinion.", "The way out is planned before the robot buys, and every call is checked for days afterwards."], "takeaway": "The AI has an opinion. The rules have the last word.", "summary": "How our AI trading bot decides, step by step: from thousands of headlines a day to a handful of paper trades, and how it checks itself.", "picture": {"background": "green", "mood": "worried", "arms": "up", "robot_x": 880, "robot_size": 1.1, "hat": false, "alt": "A cardboard robot watches newspapers go through a big sieve.", "props": [{"name": "newspapers", "x": 250, "y": 200, "size": 1.0, "tilt": -10}, {"name": "sieve", "x": 470, "y": 400, "size": 1.45, "tilt": 0}], "extra_shapes": []}}
A headline lands. Somewhere in it is a company, a number and a lot of excitement. The robot now has to answer the question that every one of us faces with a phone in hand: does this matter, or is it just loud?

## Step 1: the bouncer
A small, quick AI gives each headline a score from 0 to 100 for how much it could matter to a stock on our lists. Most are turned away at the door. So is old news, and so is everything that arrives while the market is closed.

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
Here the AI loses its vote. Plain code, without any AI, asks for a chance of at least 60% that the price moves the right way within 5 trading days.

Where does that number come from? At first from the AI itself, and we know how thin that is: how sure it was said little about being right in our first weeks. So after 30 calls in one direction, its **real score** over 5 days takes over.

If the odds are too low, nothing happens. If the price has already made most of its move, nothing happens. Nothing happens a lot.

## Step 4: the way out, first
Before a robot trades, it has already decided how it will leave. There is a limit for the loss, a safety net that follows the price when things go well, and a last day: 20 trading days later. News that points the other way ends the trade too. Each limit fits the stock, because a jumpy one needs more room than a calm one.

## Step 5: the report card
Afterwards we look at what the price really did, from one hour to 10 trading days later, also for the trades that were **not** made. By 29 December the AI had the direction right 79 out of 152 times after one hour. That is 52%, so for now a coin is a serious rival. The scores over days are only starting to come in.

That number is why the experiment exists. The interesting part is finding out which kinds of news beat the coin, if any do.
