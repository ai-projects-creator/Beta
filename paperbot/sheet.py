"""Reads the public dashboard sheet and turns it into plain facts. Every number in a video starts here."""
from __future__ import annotations

import csv
import json
import io
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from . import market

CLOCK = "%Y-%m-%d %H:%M"
# Changes made on days without a blog post, by date. The blogs cover the rest.
CHANGES = json.loads((Path(__file__).parent / "changes.json").read_text())
# Something special that happened on a day and belongs in its daily video, by date: facts in
# plain sentences, and an ending of its own (the question to viewers, and the same question painted).
DAY_NOTES = json.loads((Path(__file__).parent / "day_notes.json").read_text())
NAMES = {"A": "Middleweight", "B": "Lightweight", "C": "Hunter"}
ROBOTS = {"Middleweight": "version A: medium companies worth $2 billion to $10 billion, many small positions (5% of its pot each, up to 15 at once)",
          "Lightweight": "version B: exactly the same rules as Middleweight, but small companies worth $300 million to $2 billion",
          "Hunter": "version C, the bold one: about 110 hand-picked stocks, few big positions (up to 25% of its pot each, up to 4 at once). Will do the opposite of a kind of call once that kind is proven wrong; none is so far"}
RULES = ("Each robot trades fresh news about a company on its own list, only when the chance that the stock moves its way over the next 5 trading days is at least 60%: "
         "first the AI's own estimate, later the measured record of such calls. It can hold a position for days, up to 4 weeks. It has no fixed profit target: it gets out at a stop "
         "that follows the price, on opposite news, or after 4 weeks. Calls are judged after 1, 3, 5 and 10 trading days, not after an hour. A day without trades is normal.")
# The robots were rebuilt on the evening of 29 Dec 2026. Everything before REDESIGN is about the older team and its rules.
REDESIGN = "2026-12-30"
REBUILT_AT = "2026-12-29 19:45"  # sheet time: trades entered from here on follow the new rules
OLD_NAMES = {"A": "Sniper", "B": "Drift rider", "C": "Hunter"}
OLD_ROBOTS = {"Sniper": "version A, the picky one: trades only on the strongest signals",
              "Drift rider": "version B, the patient one: can hold a trade for days",
              "Hunter": "version C, the high risk one: can buy even when the AI itself advises no trade"}
OLD_RULES = "These are the robots before they were rebuilt. They mostly traded within hours, and were judged on the hour after the news."


def names_on(day: str) -> dict:
    """The robots' names on that day, by version."""
    return NAMES if day >= REDESIGN else OLD_NAMES


def _team(day: str) -> dict:
    new = day >= REDESIGN
    return {"robots": ROBOTS if new else OLD_ROBOTS, "rules": RULES if new else OLD_RULES}


def new_rules(t: dict) -> bool:
    return t["entered"] >= REBUILT_AT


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
    try:
        bench = fetch("Benchmarks")
    except requests.RequestException:
        bench = []
    if bench and not {"Date", "SPY close", "NVDA close"} <= set(bench[0]):  # Google answers with another tab if this one isn't there
        bench = []
    return {"blog": fetch("Daily Blog"), "trades": fetch("Trades"), "equity": fetch("Equity"), "spend": spend, "benchmarks": bench}


BEFORE = "2026-12-29"   # the last close before the rebuilt robots started


def _newest(raw: dict, day: str) -> bool:
    """Is this the latest day in the log? Only then do the prices of the open positions belong to it."""
    return not any(r["Date"] > day for r in raw["blog"] if r["Date"])


def versus(raw: dict, day: str) -> dict | None:
    """Every rebuilt robot next to the S&P 500 and to holding only Nvidia, in per cent up to the close of `day`: for its week and
    since the start. All measured from the same close to the same close. None if a number is missing."""
    d = date.fromisoformat(day)
    friday = (d - timedelta(d.weekday() + 3)).isoformat()
    rows = {r["Date"]: r for r in raw.get("benchmarks", []) if r["Date"] <= day}
    now = {x["trader"]: x["balance"] for x in standing(raw, day)}
    newest = _newest(raw, day)

    def at(when: str) -> dict | None:
        r = rows.get(when)
        if not r:
            return None
        robots = {n: num(r.get(v) or "") for v, n in NAMES.items()}
        if when == day:
            robots = {n: now[n] if newest else b or now[n] for n, b in robots.items()}   # the same numbers as everywhere else in the video
        elif when == BEFORE:
            robots = {n: START_POT for n in robots}
        out = {**robots, "S&P 500": num(r["SPY close"]), "Nvidia": num(r["NVDA close"])}
        return out if all(out.values()) else None

    def change(a: dict | None, b: dict | None) -> dict | None:
        return {k: round((b[k] / a[k] - 1) * 100, 2) for k in b} if a and b else None
    week_start = max([x for x in rows if x <= friday] + [BEFORE])
    first, last = at(BEFORE), at(day)
    since = change(first, last)
    if not since:
        return None
    return {"since_start_pct": since, "this_week_pct": change(at(week_start), last), "measured_from_the_close_of": BEFORE, "to_the_close_of": day,
            "this_week_from_the_close_of": week_start,
            "note": "Open positions count at their last price. Holding only the S&P 500 or only Nvidia is a comparison, not a tip."
                    + (" The robots have only just started, so this covers a few trading days." if (d - date.fromisoformat(BEFORE)).days < 7 else "")}


def _held(a: datetime, b: datetime) -> str:
    m = max(1, round((b - a).total_seconds() / 60))
    n, unit = (m, "minute") if m < 120 else (round(m / 60), "hour") if m < 1440 else (round(m / 1440), "day")
    return f"{n} {unit}{'' if n == 1 else 's'}"


def _base(r: dict) -> dict:
    """What every trade has, open or closed."""
    new = r["Entered"] >= REBUILT_AT
    out = {"id": r["Key"], "version": r["Version"], "trader": (NAMES if new else OLD_NAMES).get(r["Version"], r["Version"]),
           "ticker": r["Ticker"], "company": r["Company"], "side": r["Side"], "entered": r["Entered"],
           "entry": num(r["Entry"]), "target": num(r["Target"]), "stop": num(r["Stop"]), "ai_confidence": num(r["AI confidence"]),
           "headline": r["Headline"], "source": r["Source"], "ai_rationale": r["AI rationale"],
           "ai_expected_move_pct": num(r.get("Expected move %", "")), "ai_causal_chain": r.get("Causal chain", ""),
           "ai_main_risk": r.get("Main risk", "")}
    if new:  # no fixed target any more, and what counts is the chance over 5 trading days, not the AI's confidence
        chance = num(r.get("Measured chance", ""))   # "63%", or 0.63 when the sheet drops the format
        out |= {"target": None, "ai_confidence": None, "chance_over_5_days_pct": round(chance * 100, 1) if chance and chance <= 1 else chance}
    return out


def _trade(r: dict) -> dict:
    a, b = datetime.strptime(r["Entered"], CLOCK), datetime.strptime(r["Exited"], CLOCK)
    return {**_base(r), "exited": r["Exited"], "minutes": max(1, round((b - a).total_seconds() / 60)), "held": _held(a, b),
            "exit": num(r["Exit"]), "exit_reason": r["Exit reason"], "pnl": num(r["Realistic P&L $"])}


def open_positions(raw: dict, day: str) -> list[dict]:
    """Trades that are still open at the end of `day`, oldest first. The sheet only knows the latest price, so there are none
    for a day that has a later blog post."""
    if not _newest(raw, day):
        return []
    out = []
    for r in raw["trades"]:
        if r["Status"] != "open" or not r["Entered"] or r["Entered"][:10] > day:
            continue
        t = _base(r)
        now, pnl = num(r.get("Price now", "")), num(r.get("Unrealised P&L $", ""))
        if None in (t["entry"], now, pnl):
            continue
        a, b = date.fromisoformat(r["Entered"][:10]), date.fromisoformat(day)
        n = sum(market.is_open(a + timedelta(i)) for i in range((b - a).days + 1))
        out.append({**t, "status": "still open", "opened": a.isoformat(), "trading_day_number": n, "price_now": now, "pnl_so_far": pnl,
                    "move_so_far_pct": round((now / t["entry"] - 1) * 100, 2)})
    return sorted(out, key=lambda t: t["entered"])


def _open_facts(raw: dict, day: str) -> dict:
    """Open positions as facts for a script: the total, and the ones worth naming."""
    ps = open_positions(raw, day)
    if not ps:
        return {}
    big = sorted(ps, key=lambda t: (t["opened"] != day, -abs(t["pnl_so_far"])))[:8]
    return {"open_total": {"open_positions": len(ps), "ahead": sum(t["pnl_so_far"] > 0 for t in ps), "behind": sum(t["pnl_so_far"] < 0 for t in ps),
                           "opened_this_day": sum(t["opened"] == day for t in ps), "pnl_so_far": round(sum(t["pnl_so_far"] for t in ps), 2)},
            "open_positions": big,
            "open_note": "Open positions are not finished: pnl_so_far is at the last known price, before selling costs, and not in any result."}


def closed_trades(raw: dict) -> list[dict]:
    out = []
    for r in raw["trades"]:
        if r["Status"] != "closed" or not r["Exited"]:
            continue
        t = _trade(r)
        if None not in (t["entry"], t["stop"], t["exit"], t["pnl"]) and (t["target"] is not None or new_rules(t)):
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
    past = [t for t in done if t["exited"][:10] <= day]
    if day >= REDESIGN:   # results of the older team don't count for the rebuilt robots
        past = [t for t in past if new_rules(t)]
    opened = [t for t in open_positions(raw, day) + today if t["entered"][:10] == day]
    return {"kind": "daily", "id": day, "date": day, "day_number": market.day_number(d), **_team(day), "names": names_on(day), "number_of_robots": 3, "weekday": d.strftime("%A"),
            "next_session": "the next session", "blog": blog, **({"story_of_the_day": DAY_NOTES[day]["facts"]} if day in DAY_NOTES else {}),
            "today": _snap(_totals(today), blog), "trades": today, "show": pick(today),
            "since_start": _snap(_totals(past), blog), "equity": pots_at(done, day), "opened_today": len(opened), "opened_tickers": [t["ticker"] for t in opened][:3],
            **({"since_start_note": "since_start counts only the rebuilt robots, which started on 30 December 2026. The blog may count older trades too."} if day >= REDESIGN else {}),
            **_open_facts(raw, day)}


START_POT = 10000.0
BIG_RESULT = 100.0   # dollars, 1% of a robot's pot: a win or loss this big gets a video of its own


def standing(raw: dict, day: str) -> list[dict]:
    """Where each rebuilt robot stands at the end of `day`: closed trades with costs, plus open positions at the last price."""
    done, still = [t for t in closed_trades(raw) if new_rules(t) and t["exited"][:10] <= day], open_positions(raw, day)
    out = []
    for v, n in NAMES.items():
        a, b = [t for t in done if t["version"] == v], [t for t in still if t["version"] == v]
        pnl = round(sum(t["pnl"] for t in a) + sum(t["pnl_so_far"] for t in b), 2)
        out.append({"version": v, "trader": n, "closed_trades": len(a), "closed_with_a_gain": sum(t["pnl"] > 0 for t in a), "open_positions": len(b),
                    "result_so_far": pnl, "balance": round(START_POT + pnl, 2), "result_so_far_pct": round(pnl / START_POT * 100, 2)})
    return out


def steadiness(raw: dict, day: str) -> list[dict]:
    """How steady each rebuilt robot has been: days and weeks up or down, and its biggest drop from a peak. From the daily values in
    the Benchmarks tab, and for the newest day from the same trades as `standing`, so that the two never disagree. Without that tab
    it takes the broker's balances in the Equity tab, which leave out the simulated costs."""
    ends: dict[str, dict] = {}
    marks = {r["Date"]: r for r in raw.get("benchmarks", []) if REDESIGN <= r["Date"] <= day and market.is_open(date.fromisoformat(r["Date"])) and all(num(r.get(v) or "") for v in NAMES)}
    if marks:
        ends = marks
        if _newest(raw, day):
            last = day if market.is_open(date.fromisoformat(day)) else _days_before(date.fromisoformat(day), 1).isoformat()
            ends[last] = {x["version"]: str(x["balance"]) for x in standing(raw, day)}
    else:
        for r in raw.get("equity", []):
            when = next((v for k, v in r.items() if k.startswith("Time")), "")
            if REDESIGN <= when[:10] <= day and market.is_open(date.fromisoformat(when[:10])):
                ends[when[:10]] = r   # the rows are in order of time, so the last one of a day stays
    out = []
    for v, n in NAMES.items():
        x = {d: num(r.get(v, "")) for d, r in sorted(ends.items())}
        x = {d: b for d, b in x.items() if b}
        weeks: dict[str, float] = {}
        for d, b in x.items():
            weeks[(date.fromisoformat(d) - timedelta(date.fromisoformat(d).weekday())).isoformat()] = b
        steps = lambda xs: [round(b - a, 2) for a, b in zip([START_POT, *xs], xs)]
        peak, drop = START_POT, 0.0
        for b in x.values():
            peak = max(peak, b)
            drop = max(drop, (peak - b) / peak * 100)
        ds, ws = steps(x.values()), steps(weeks.values())
        out.append({"trader": n, "days_up": sum(a > 0 for a in ds), "days_down": sum(a < 0 for a in ds), "days_flat": sum(a == 0 for a in ds),
                    "weeks_up": sum(a > 0 for a in ws), "weeks_down": sum(a < 0 for a in ws), "biggest_drop_from_a_peak_pct": round(drop, 2)})
    return out


def _compare(raw: dict, day: str) -> dict:
    """The robots next to each other. What counts is consistency; the S&P 500 is only background."""
    idx = market.sp500(date.fromisoformat(REDESIGN), date.fromisoformat(day))
    return {"standing": standing(raw, day), "steadiness": steadiness(raw, day), "start_pot": START_POT, "started_on": REDESIGN, "number_of_robots": 3,
            "trading_days_so_far": market.day_number(date.fromisoformat(day)) - market.day_number(date.fromisoformat(REDESIGN)) + 1,
            "sp500_change_pct": idx, "standing_note": "result_so_far, balance and per cent include open positions at their last price, before selling costs, "
            "so they are not final. Consistency is what matters in this project. sp500_change_pct is the S&P 500 index over the same days, as background only, or null if unknown."}


def _calls(raw: dict, first: str, day: str) -> list[dict]:
    """Trades of the rebuilt robots that closed from `first` to `day`, and all that are still open."""
    done = [{**t, "status": "closed"} for t in closed_trades(raw) if new_rules(t) and first <= t["exited"][:10] <= day]
    return done + open_positions(raw, day)


def _so_far(t: dict) -> float:
    return t["pnl"] if t["status"] == "closed" else t["pnl_so_far"]


def _ends(calls: list[dict]) -> list[dict]:
    """The best and the worst call."""
    s = sorted(calls, key=_so_far)
    return ([s[-1]] if s and _so_far(s[-1]) > 0 else []) + ([s[0]] if s and _so_far(s[0]) < 0 else [])


def _evening(raw: dict, day: str) -> dict | None:
    """The basis of every video made after a trading day of the rebuilt robots. Needs that day's log."""
    d = date.fromisoformat(day)
    blog = next((r["Daily Blog"] for r in raw["blog"] if r["Date"] == day), None)
    if not blog or day < REDESIGN or not market.is_open(d):
        return None
    return {"date": day, "day_number": market.day_number(d), "weekday": d.strftime("%A"), "number_of_robots": 3, "names": names_on(day), **_team(day), "blog": blog}


def _events(raw: dict, day: str, rows: list[dict]) -> dict:
    """Trades of the last 3 trading days that deserve a video right away, by id, each with the reason."""
    first, out = _days_before(date.fromisoformat(day), 2).isoformat(), {}
    calls = _calls(raw, REDESIGN, day)
    for v, n in NAMES.items():
        mine = [t for t in calls if t["version"] == v]
        if mine and (t := min(mine, key=lambda t: t["entered"]))["entered"][:10] >= first:
            out[t["id"]] = f"the first trade ever of the rebuilt {n}"
    said = {k.strip(): r["AI direction"] for r in rows for k in (r.get("Trades") or "").split(",") if k.strip()}
    for t in calls:
        if t["status"] == "closed" and t["exited"][:10] >= first and abs(t["pnl"]) >= BIG_RESULT:
            out[t["id"]] = f"a big {'win' if t['pnl'] > 0 else 'loss'}: more than 1% of the robot's pot"
        if t["entered"][:10] >= first and {said.get(t["id"]), t["side"]} == {"long", "short"}:
            out[t["id"]] = "the robot did the opposite of what the AI said, because this kind of call was proven wrong"
    return out


def trade_facts(raw: dict, day: str, told: set | None = None, events_only: bool = False, rows: list[dict] | None = None) -> dict | None:
    """One trade worth telling: one that closed in the last 5 trading days or is still open, that no video told before."""
    f = _evening(raw, day)
    if not f:
        return None
    events = _events(raw, day, rows or [])
    calls = [{**t, **({"why_now": events[t["id"]]} if t["id"] in events else {})}
             for t in _calls(raw, _days_before(date.fromisoformat(day), 4).isoformat(), day) if t["id"] not in (told or set())]
    if any("why_now" in t for t in calls) or events_only:
        calls = [t for t in calls if "why_now" in t]
    if not calls:
        return None
    calls = sorted(calls, key=lambda t: -abs(_so_far(t)))[:6]
    return {**f, "kind": "trade", "id": f"{day}-trade", "trades": calls, "standing": standing(raw, day)}


def duel_facts(raw: dict, day: str) -> dict | None:
    """The three robots against each other. Nothing to compare until at least one of them has traded."""
    f = _evening(raw, day)
    calls = _calls(raw, REDESIGN, day) if f else []
    if not calls:
        return None
    return {**f, "kind": "duel", "id": f"{day}-duel", **_compare(raw, day), "best_and_worst_call": _ends(calls), "trades": []}


BIG_MOVE = 5.0        # per cent within an hour of the headline
BIG_MOVE_DAYS = 15.0  # per cent within 5 trading days


def news_log() -> list[dict]:
    return fetch("News log")


def decided_not_traded(rows: list[dict], day: str) -> list[dict]:
    """Headlines of a day on which a robot decided to trade, although no trade came of it."""
    out = []
    for r in rows:
        seen = next((v for k, v in r.items() if k.startswith("Seen")), "")
        for v, n in names_on(day).items() if seen[:10] == day else []:
            m = re.search(rf"\b{v}: trade\b(?: decided, but ([^|]*))?", r.get("Decision per version", ""))
            if m and v not in {x.strip()[:1] for x in r.get("Trades", "").split(",")}:
                out.append({"robot": n, "ticker": r["Ticker"], "headline": r["Headline"], "direction": r["AI direction"],
                            "why_no_trade_followed": (m[1] or "").strip() or "not known"})
    return out


def _days_before(d: date, n: int) -> date:
    while n:
        d -= timedelta(1)
        n -= market.is_open(d)
    return d


def _biggest(rows: list[dict], d: date, column: str, least: float) -> dict | None:
    """The headline of day `d` the AI analysed with the largest later move in `column`, if that is at least `least` per cent.
    Only headlines whose whole hour fell in market hours count, because prices after the close are thin and unreliable."""
    seen_at, names, best = next(k for k in rows[0] if k.startswith("Seen")), names_on(d.isoformat()), None
    for r in rows:
        move = num(r.get(column, ""))
        if r[seen_at][:10] != d.isoformat() or move is None or not num(r["Price at news"]) or not r["AI rationale"]:
            continue
        move = -move if r["AI direction"] == "short" else move
        at = datetime.strptime(r[seen_at], CLOCK).replace(tzinfo=ZoneInfo("CET")).astimezone(ZoneInfo("America/New_York"))
        if at.date() != d or not 570 <= at.hour * 60 + at.minute <= 900:
            continue
        if abs(move) >= least and (best is None or abs(move) > abs(best["move_pct"])):
            traded = sorted({x.strip()[0] for x in r["Trades"].split(",") if x.strip()[:1] in names})
            tried = {v for v in names if v not in traded and re.search(rf"\b{v}: trade\b", r.get("Decision per version", ""))}
            why = r.get("Decision per version", "")
            for v, n in names.items():
                why = re.sub(rf"\b{v}: ", f"{n}: ", why)
            later = [x for x in rows if x["Ticker"] == r["Ticker"] and x[seen_at] > r[seen_at] and x["AI rationale"] and x["Headline"] != r["Headline"]]
            later = sorted(later, key=lambda x: -(num(x.get("Screen score (0-100)", "")) or 0))[:6]
            best = {"move_pct": move, "seen": r[seen_at][:10], "later_news_about_this_stock": [{"date": x[seen_at][:10], "headline": x["Headline"]} for x in later], "why_each_robot_did_or_did_not_trade": why, "ticker": r["Ticker"], "headline": r["Headline"], "news_category": r["Category"],
                    "price_at_news": num(r["Price at news"]), "ai_direction": r["AI direction"], "ai_confidence": num(r["AI confidence"]),
                    "ai_expected_move_pct": num(r["Expected move %"]), "ai_rationale": r["AI rationale"],
                    "ai_first_impression": r["Screen reason"], "robots_that_bought": [names[v] for v in traded if r["AI direction"] != "short"],
                    "robots_that_sold_short": [names[v] for v in traded if r["AI direction"] == "short"],
                    "robots_that_passed": [n for v, n in names.items() if v not in traded and v not in tried],
                    "robots_that_wanted_to_trade_but_whose_order_did_not_go_through": [names[v] for v in sorted(tried)]}
    return best


def story_facts(rows: list[dict], day: str, told: set | None = None) -> dict | None:
    """The most striking headline: the stock moved a lot within the hour, or in the days after it."""
    d = date.fromisoformat(day)
    if d < market.FIRST_DAY or not market.is_open(d) or not rows:
        return None
    rows = [r for r in rows if r["Headline"] not in (told or set())]
    # a big move counts first, then the largest smaller one, so that there is always a headline to tell if the robots made no trade
    looks = [("Move after 1h % (AI direction)", "1 hour", BIG_MOVE, 0, 0)]
    if day >= REDESIGN:
        looks = [("After 5 days %", "5 trading days", BIG_MOVE_DAYS, 5, 9), ("Move after 1 day %", "1 trading day", BIG_MOVE, 1, 5),
                 ("Move after 1h % (AI direction)", "1 hour", BIG_MOVE, 0, 4), ("Move after 1 day %", "1 trading day", 2.0, 1, 5)]
    for column, after, least, start, stop in looks:
        found = [(b, x) for n in range(start, stop + 1) if (x := _days_before(d, n)) >= market.FIRST_DAY
                 and (day < REDESIGN or x.isoformat() >= REDESIGN) and (b := _biggest(rows, x, column, least))]
        if found:
            best, seen = max(found, key=lambda f: abs(f[0]["move_pct"]))
            break
    else:
        return None
    return {"kind": "story", "id": f"{day}-story", "date": day, "day_number": market.day_number(d), **_team(seen.isoformat()), "names": names_on(seen.isoformat()),
            "number_of_robots": 3, "headline_date": seen.isoformat(), "time_after_the_headline": after, **({"minutes_after_the_headline": 60} if after == "1 hour" else {}),
            "story": best, "trades": [],
            "note": f"The move is what the price did in the {after} after the headline. Nobody knows whether the headline caused it."
                    + (" The robots judge their calls over days, so 1 hour says little about whether a call was right." if after == "1 hour" and day >= REDESIGN else "")}


def changes_facts(raw: dict, day: str) -> dict | None:
    """The same week as the weekly video, for the video about changes to the system."""
    f = _week(raw, day)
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


def _by_robot(trades: list[dict], rebuilt: bool) -> tuple[list[dict], list[str]]:
    """Results per robot, either of the rebuilt robots or of the older ones, never mixed; and a note about the others' trades."""
    names = NAMES if rebuilt else OLD_NAMES
    mine, others = [t for t in trades if new_rules(t) == rebuilt], [t for t in trades if new_rules(t) != rebuilt]
    note = []
    if others:
        tot = _totals(others)
        note = [f"{'The older robots, before they were rebuilt,' if rebuilt else 'The rebuilt robots, from 30 December on,'} closed {tot['trades']} trades "
                f"with a result of ${tot['pnl']:.2f}. That is in the overall result, but not in the result per robot."]
    return [{"version": v, "trader": names[v], **_totals([t for t in mine if t["version"] == v])} for v in names], note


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
    rebuilt = first.isoformat() >= REDESIGN   # the month the robots were rebuilt is mostly about the older team
    team = _team(first.isoformat())
    traders, extra = _by_robot(trades, rebuilt)
    notes += extra
    if key == REDESIGN[:7]:
        notes.append(f"The robots were rebuilt for the trading day of 30 December: {json.dumps(ROBOTS)} {RULES}")
    elif any(m["month"] == "December 2026" for m in earlier):
        notes.append("December 2026 was almost entirely the work of the older robots, with other names and rules. Say so when comparing with it.")
    for t in traders:
        if t["trades"] == now["result"]["trades"]:   # one robot made every trade, so its result is the total, to the cent
            t["pnl"] = now["result"]["pnl"]
    return {"kind": "monthly", "id": f"month-{key}", "date": last.isoformat(), "first": max(first, market.FIRST_DAY).isoformat(),
            "month_number": market.month_number(d), **team, **now, "notes": notes,
            "traders": traders,
            "best_trade": {k: ranked[-1][k] for k in keep} if ranked and ranked[-1]["pnl"] > 0 else None,
            "worst_trade": {k: ranked[0][k] for k in keep} if ranked and ranked[0]["pnl"] < 0 else None,
            "weeks": [round(x, 2) for _, x in sorted(weeks.items())], "earlier_months": earlier,
            "evolution": [{"date": x, **e} for x, es in sorted(EVOLUTION.items()) if x[:7] == key for e in es], "blogs": blogs, "trades": [],
            **_open_facts(raw, last.isoformat()), **({"steadiness": steadiness(raw, last.isoformat())} if rebuilt else {})}


def _week(raw: dict, saturday: str) -> dict | None:
    """The Monday-to-Friday week that ended just before `saturday` (any day of that weekend works), with its daily logs."""
    s = date.fromisoformat(saturday)
    mon = s - timedelta(days=s.weekday())
    days = [(mon + timedelta(days=i)).isoformat() for i in range(5)]
    blogs = [{"date": r["Date"], "text": r["Daily Blog"]} for r in raw["blog"] if r["Date"] in days]
    if not blogs or mon < market.FIRST_DAY:
        return None
    last = max(b["date"] for b in blogs)
    notes = []
    if days[0] < REDESIGN <= days[-1]:
        notes = ["The robots were rebuilt during this week. Until 29 December they were Sniper, Drift rider and a faster Hunter, with other rules, and they made "
                 "no trade that week. The rebuilt robots started on 30 December. Never credit the new ones with what the older ones did."]
    return {"id": f"week-{days[0]}", "date": last, "monday": days[0], "friday": days[-1], "week_number": market.week_number(mon),
            "number_of_robots": 3, "names": names_on(last), **_team(last), "notes": notes, "blogs": blogs, "trades": []}


def weekly_facts(raw: dict, saturday: str, rows: list[dict] | None = None) -> dict | None:
    """The scoreboard: how steady each robot is, its balance, the best and the worst call, and what the robots stayed out of."""
    f = _week(raw, saturday)
    if not f or f["date"] < REDESIGN:
        return None
    calls = _calls(raw, f["monday"], f["date"])
    story = story_facts(rows or [], f["date"])
    stayed_out = story["story"] if story and not (story["story"]["robots_that_bought"] or story["story"]["robots_that_sold_short"]) else None
    return {**f, "kind": "weekly", **_compare(raw, f["date"]), "show": _ends(calls), "trades": calls,
            "closed_this_week": _totals([t for t in calls if t["status"] == "closed"]), "opened_this_week": sum(t["entered"][:10] >= f["monday"] for t in calls),
            "stayed_out_of": {**stayed_out, "move_is_after": story["time_after_the_headline"]} if stayed_out else None, "versus": versus(raw, f["date"])}
