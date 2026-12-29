"""Reads the public dashboard sheet and turns it into plain facts. Every number in a video starts here."""
from __future__ import annotations

import csv
import json
import io
import os
import re
from datetime import date, timedelta
from pathlib import Path

import requests

from . import market

# Changes made on days without a blog post, by date. The blogs cover the rest.
CHANGES = json.loads((Path(__file__).parent / "changes.json").read_text())
# Something special that happened on a day and belongs in its daily video, by date: facts in
# plain sentences, and an ending of its own (the question to viewers, and the same question painted).
DAY_NOTES = json.loads((Path(__file__).parent / "day_notes.json").read_text())
NAMES = {"A": "Sniper", "B": "Drift rider", "C": "Hunter"}
ROBOTS = {"Sniper": "version A, the picky one: trades only on the strongest signals",
          "Drift rider": "version B, the patient one: can hold a trade for days",
          "Hunter": "version C, the high risk one: can buy even when the AI itself advises no trade"}
# The first trading day on which the robots may sell short, as "YYYY-MM-DD". None: not live yet, and no video may say it is.
SHORTS_SINCE: str | None = "2026-12-29"
POTS = [("", 1000.0), ("2026-12-25", 10000.0)]  # the pots were reset to $10,000 on 25 Dec


def fetch(tab: str) -> list[dict]:
    url = f"https://docs.google.com/spreadsheets/d/{os.environ['SHEET_ID']}/gviz/tq"
    r = requests.get(url, params={"tqx": "out:csv", "sheet": tab}, timeout=60)
    r.raise_for_status()
    r.encoding = "utf-8"
    return list(csv.DictReader(io.StringIO(r.text)))


def num(s: str) -> float | None:
    m = re.sub(r"[^0-9.\-]", "", (s or "").replace("\u2212", "-"))
    try:
        return float(m)
    except ValueError:
        return None


def load() -> dict:
    try:
        spend = fetch("AI spend")
    except requests.RequestException:  # only the monthly overview needs it, and it copes without
        spend = []
    return {"blog": fetch("Daily Blog"), "trades": fetch("Trades"), "equity": fetch("Equity"), "spend": spend}


def _trade(r: dict) -> dict:
    from datetime import datetime
    f = "%Y-%m-%d %H:%M"
    a, b = datetime.strptime(r["Entered"], f), datetime.strptime(r["Exited"], f)
    return {"id": r["Key"], "version": r["Version"], "trader": NAMES.get(r["Version"], r["Version"]),
            "ticker": r["Ticker"], "company": r["Company"], "side": r["Side"], "entered": r["Entered"],
            "exited": r["Exited"], "minutes": max(1, round((b - a).total_seconds() / 60)),
            "entry": num(r["Entry"]), "target": num(r["Target"]), "stop": num(r["Stop"]), "exit": num(r["Exit"]),
            "exit_reason": r["Exit reason"], "pnl": num(r["Realistic P&L $"]), "ai_confidence": num(r["AI confidence"]),
            "headline": r["Headline"], "source": r["Source"], "ai_rationale": r["AI rationale"],
            "ai_expected_move_pct": num(r.get("Expected move %", "")), "ai_causal_chain": r.get("Causal chain", ""),
            "ai_main_risk": r.get("Main risk", "")}


def closed_trades(raw: dict) -> list[dict]:
    out = []
    for r in raw["trades"]:
        if r["Status"] != "closed" or not r["Exited"]:
            continue
        t = _trade(r)
        if None not in (t["entry"], t["target"], t["stop"], t["exit"], t["pnl"]):
            out.append(t)
    return sorted(out, key=lambda t: (t["exited"], t["entered"]))


def can_short(facts: dict) -> bool:
    """Were the robots allowed to sell short in the period of this video? A short trade in the list proves it too."""
    return bool(SHORTS_SINCE and facts["date"] >= SHORTS_SINCE) or any(t.get("side") == "short" for t in facts.get("trades", []))


def short_selling(facts: dict) -> str:
    if can_short(facts):
        return ("The robots may buy a stock, or sell it short: a bet that the price falls. They use no borrowed money to make bets bigger. "
                + (f"Short selling started on {SHORTS_SINCE}; before that they could only buy." if SHORTS_SINCE else ""))
    return ("In this period the robots could only buy stocks. They could not sell short or bet on a fall. Do not mention short selling, "
            "also not as a plan, even if a text in the facts does.")


def pots_at(done: list[dict], day: str) -> dict:
    """What each version's paper pot holds after the closed trades up to that day, costs included.
    The broker's own balance leaves out simulated costs, so it would not match the results in the videos."""
    since, start = next((d, x) for d, x in reversed(POTS) if d <= day)
    return {v: round(start + sum(t["pnl"] for t in done if t["version"] == v and since <= t["exited"][:10] <= day), 2) for v in NAMES}


def pick(trades: list[dict], n: int = 3) -> list[dict]:
    """At most n trades to show: the best, the worst, then the biggest others; in time order."""
    if len(trades) <= n:
        return trades
    s = sorted(trades, key=lambda t: t["pnl"])
    chosen = [s[0], s[-1]] + sorted(s[1:-1], key=lambda t: -abs(t["pnl"]))[: n - 2]
    return [t for t in trades if t in chosen]


def _totals(trades: list[dict]) -> dict:
    return {"trades": len(trades), "wins": sum(t["pnl"] > 0 for t in trades),
            "losses": sum(t["pnl"] <= 0 for t in trades), "pnl": round(sum(t["pnl"] for t in trades), 2)}


def _snap(tot: dict, text: str) -> dict:
    """The sheet shows trades rounded to cents, so a sum can be a cent or two off the blog. Use the blog's figure."""
    from .speech import numbers
    near = [n for n in numbers(text) if n and abs(n - abs(tot["pnl"])) <= 0.035]
    if near and tot["trades"]:
        best = min(near, key=lambda n: abs(n - abs(tot["pnl"])))
        tot["pnl"] = best if tot["pnl"] > 0 else -best
    return tot


def daily_facts(raw: dict, day: str) -> dict | None:
    blog = next((r["Daily Blog"] for r in raw["blog"] if r["Date"] == day), None)
    d = date.fromisoformat(day)
    if not blog or d < market.FIRST_DAY or not market.is_open(d):
        return None
    done = closed_trades(raw)
    today = [t for t in done if t["exited"][:10] == day]
    return {"kind": "daily", "id": day, "date": day, "day_number": market.day_number(d), "robots": ROBOTS, "number_of_robots": 3, "weekday": d.strftime("%A"),
            "next_session": "the next session", "blog": blog, **({"story_of_the_day": DAY_NOTES[day]["facts"]} if day in DAY_NOTES else {}),
            "today": _snap(_totals(today), blog), "trades": today, "show": pick(today),
            "since_start": _snap(_totals([t for t in done if t["exited"][:10] <= day]), blog), "equity": pots_at(done, day)}


def trade_facts(raw: dict, day: str) -> dict | None:
    """Everything for "Trade of the day": every trade closed that day, so the script can pick the one worth a look back."""
    f = daily_facts(raw, day)
    if not f or not f["trades"]:
        return None
    f.pop("story_of_the_day", None)  # that one belongs to the daily video
    return {**f, "kind": "trade", "id": f"{day}-trade"}


BIG_MOVE = 5.0  # per cent within an hour of the headline


def news_log() -> list[dict]:
    return fetch("News log")


def story_facts(rows: list[dict], day: str) -> dict | None:
    """The day's biggest story: a headline the AI analysed after which the stock moved at least BIG_MOVE % within the hour.
    Only headlines whose whole hour fell in market hours count, because prices after the close are thin and unreliable."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    d = date.fromisoformat(day)
    if d < market.FIRST_DAY or not market.is_open(d) or not rows:
        return None
    seen_at = next(k for k in rows[0] if k.startswith("Seen"))
    best = None
    for r in rows:
        move = num(r["Move after 1h % (AI direction)"])
        if r[seen_at][:10] != day or move is None or not num(r["Price at news"]) or not r["AI rationale"]:
            continue
        move = -move if r["AI direction"] == "short" else move
        at = datetime.strptime(r[seen_at], "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("CET")).astimezone(ZoneInfo("America/New_York"))
        if at.date() != d or not 570 <= at.hour * 60 + at.minute <= 900:
            continue
        if abs(move) >= BIG_MOVE and (best is None or abs(move) > abs(best["move_1h_pct"])):
            traded = sorted({x.strip()[0] for x in r["Trades"].split(",") if x.strip()[:1] in NAMES})
            tried = {v for v in NAMES if v not in traded and re.search(rf"\b{v}: trade\b", r.get("Decision per version", ""))}
            best = {"move_1h_pct": move, "ticker": r["Ticker"], "headline": r["Headline"], "news_category": r["Category"],
                    "price_at_news": num(r["Price at news"]), "ai_direction": r["AI direction"], "ai_confidence": num(r["AI confidence"]),
                    "ai_expected_move_pct": num(r["Expected move %"]), "ai_rationale": r["AI rationale"],
                    "ai_first_impression": r["Screen reason"], "robots_that_bought": [NAMES[v] for v in traded if r["AI direction"] != "short"],
                    "robots_that_sold_short": [NAMES[v] for v in traded if r["AI direction"] == "short"],
                    "robots_that_passed": [n for v, n in NAMES.items() if v not in traded and v not in tried],
                    "robots_that_wanted_to_trade_but_whose_order_did_not_go_through": [NAMES[v] for v in sorted(tried)]}
    if not best:
        return None
    return {"kind": "story", "id": f"{day}-story", "date": day, "day_number": market.day_number(d), "robots": ROBOTS, "number_of_robots": 3, "hours_after_the_headline": 1, "minutes_after_the_headline": 60,
            "story": best, "trades": [],
            "note": "The move is what the price did in the hour after the headline. Nobody knows whether the headline caused it."}


def changes_facts(raw: dict, day: str) -> dict | None:
    """The same week as the weekly video, for the video about changes to the system."""
    f = weekly_facts(raw, day)
    if not f:
        return None
    # the video comes out on Sunday, so its week runs from the Sunday before to Saturday
    first = date.fromisoformat(f["monday"]) - timedelta(1)
    week = {(first + timedelta(i)).isoformat() for i in range(7)}
    return {**f, "kind": "changes", "id": f"{f['id']}-changes",
            "changes": [{"date": d, "changes": x} for d, x in sorted(CHANGES.items()) if d in week],
            "project_changes": [{"date": d, **x} for d, xs in sorted(EVOLUTION.items()) if d in week for x in xs]}


# How the project itself changed: models, news sources, budgets, rules, socials. Add a line here with every such change.
EVOLUTION = json.loads((Path(__file__).parent / "evolution.json").read_text())
SPEND = {"screening": "Haiku $", "analysis": "Sonnet $", "second opinion": "Opus $", "other": "Other $"}


def _month(raw: dict, done: list[dict], first: date) -> dict:
    """Results and recorded AI spend of one calendar month, for the overview and for comparing months."""
    key = first.isoformat()[:7]
    ts = [t for t in done if t["exited"][:7] == key]
    rows = [r for r in raw.get("spend", []) if r["Day (UTC)"][:7] == key]
    parts = {k: round(sum(num(r.get(c, "")) or 0 for r in rows), 2) for k, c in SPEND.items()}
    total = round(sum(num(r["Total $"]) or 0 for r in rows), 2)
    if rows and parts:  # rounding must not leave the bill a cent off its total
        top = max(parts, key=parts.get)
        parts[top] = round(parts[top] + total - sum(parts.values()), 2) if abs(total - sum(parts.values())) < .05 else parts[top]
    return {"month": first.strftime("%B %Y"), "result": _totals(ts),
            "ai_spend_usd": total if rows else None,
            "ai_spend_parts_usd": {k: v for k, v in parts.items() if v} if rows else {},
            "headlines_screened": int(sum(num(r.get("Haiku calls (screening)", "")) or 0 for r in rows)) or None,
            "headlines_analysed": int(sum(num(r.get("Sonnet calls (deep analysis)", "")) or 0 for r in rows)) or None}


def monthly_facts(raw: dict, day: str, wait_for_blog: bool = False) -> dict | None:
    """The calendar month of `day`. With `wait_for_blog` it returns nothing until the last trading day has its blog post."""
    d = date.fromisoformat(day)
    first, last = d.replace(day=1), market.month_end(d)
    key = day[:7]
    blogs = sorted(({"date": r["Date"], "text": r["Daily Blog"]} for r in raw["blog"] if r["Date"][:7] == key), key=lambda b: b["date"])
    if not blogs or last < market.FIRST_DAY:
        return None
    if wait_for_blog and market.is_open(last) and blogs[-1]["date"] < last.isoformat():
        return None
    done = closed_trades(raw)
    trades = [t for t in done if t["exited"][:7] == key]
    ranked = sorted(trades, key=lambda t: t["pnl"])
    keep = ("trader", "company", "side", "headline", "minutes", "pnl", "ai_confidence", "exit_reason", "ai_rationale")
    earlier, m = [], market.FIRST_DAY.replace(day=1)
    while m < first:
        earlier.append(_month(raw, done, m))
        m = market.month_end(m) + timedelta(days=1)
    weeks: dict[str, float] = {}
    for t in trades:
        e = date.fromisoformat(t["exited"][:10])
        k = (e - timedelta(days=e.weekday())).isoformat()
        weeks[k] = weeks.get(k, 0) + t["pnl"]
    notes = ["ai_spend_usd is what the trading robots' AI cost, in real money. The AI that writes the videos and the blog is not in it."]
    if not earlier:
        notes.append(f"This is the first month, so there is no earlier month to compare with. It is a short one: trading began on {market.FIRST_DAY:%B} {market.FIRST_DAY.day}.")
    notes += [f"On {date.fromisoformat(x):%B} {int(x[8:])} each pot was reset to ${pot:,.0f}. Results here are the closed trades only, so the reset is not a profit."
              for x, pot in POTS if x[:7] == key]
    now = _month(raw, done, first)
    now["result"] = _snap(now["result"], blogs[-1]["text"])
    traders = [{"version": v, "trader": NAMES[v], **_totals([t for t in trades if t["version"] == v])} for v in NAMES]
    for t in traders:
        if t["trades"] == now["result"]["trades"]:   # one robot made every trade, so its result is the total, to the cent
            t["pnl"] = now["result"]["pnl"]
    return {"kind": "monthly", "id": f"month-{key}", "date": last.isoformat(), "first": max(first, market.FIRST_DAY).isoformat(),
            "month_number": market.month_number(d), "robots": ROBOTS, **now, "notes": notes,
            "traders": traders,
            "best_trade": {k: ranked[-1][k] for k in keep} if ranked and ranked[-1]["pnl"] > 0 else None,
            "worst_trade": {k: ranked[0][k] for k in keep} if ranked and ranked[0]["pnl"] < 0 else None,
            "weeks": [round(x, 2) for _, x in sorted(weeks.items())], "earlier_months": earlier,
            "evolution": [{"date": x, **e} for x, es in sorted(EVOLUTION.items()) if x[:7] == key for e in es], "blogs": blogs, "trades": []}


def weekly_facts(raw: dict, saturday: str) -> dict | None:
    """The Monday-to-Friday week that ended just before `saturday` (any day of that weekend works)."""
    s = date.fromisoformat(saturday)
    mon = s - timedelta(days=s.weekday())
    days = [(mon + timedelta(days=i)).isoformat() for i in range(5)]
    blogs = [{"date": r["Date"], "text": r["Daily Blog"]} for r in raw["blog"] if r["Date"] in days]
    if not blogs or mon < market.FIRST_DAY:
        return None
    done = closed_trades(raw)
    week = [t for t in done if t["exited"][:10] in days]
    # Results come from closed trades, not account balances: a pot that is topped up or reset is not a profit.
    traders = [{"version": v, "trader": NAMES[v], **_totals([t for t in week if t["version"] == v])} for v in NAMES]
    text = " ".join(b["text"] for b in blogs)
    s2 = sorted(week, key=lambda t: t["pnl"])
    best = s2[-1] if s2 and s2[-1]["pnl"] > 0 else None
    worst = s2[0] if s2 and s2[0]["pnl"] < 0 else None
    has_blog = {b["date"] for b in blogs}
    return {"kind": "weekly", "id": f"week-{days[0]}", "date": days[-1], "monday": days[0], "week_number": market.week_number(mon), "robots": ROBOTS, "blogs": blogs,
            "changes": [{"date": d, "changes": x} for d, x in sorted(CHANGES.items()) if d in days],
            "week": _totals(week), "traders": traders, "trades": week, "show": sorted([t for t in (best, worst) if t], key=lambda t: t["entered"]),
            "days": [{"day": date.fromisoformat(d).strftime("%a").upper(), "open": d in has_blog,
                      **_totals([t for t in week if t["exited"][:10] == d])} for d in days],
            "since_start": _snap(_totals([t for t in done if t["exited"][:10] <= days[-1]]), text)}
