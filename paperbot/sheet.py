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
NAMES = {"A": "Sniper", "B": "Drift rider", "C": "Hunter"}
ROBOTS = {"Sniper": "version A, the picky one: trades only on the strongest signals",
          "Drift rider": "version B, the patient one: can hold a trade for days",
          "Hunter": "version C, the high risk one: can buy even when the AI itself advises no trade"}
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
    return {"blog": fetch("Daily Blog"), "trades": fetch("Trades"), "equity": fetch("Equity")}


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
    return {"kind": "daily", "id": day, "date": day, "day_number": market.day_number(d), "robots": ROBOTS, "weekday": d.strftime("%A"),
            "next_session": "the next session", "blog": blog,
            "today": _snap(_totals(today), blog), "trades": today, "show": pick(today),
            "since_start": _snap(_totals([t for t in done if t["exited"][:10] <= day]), blog), "equity": pots_at(done, day)}


def trade_facts(raw: dict, day: str) -> dict | None:
    """Everything for "Trade of the day": every trade closed that day, so the script can pick the one worth a look back."""
    f = daily_facts(raw, day)
    if not f or not f["trades"]:
        return None
    return {**f, "kind": "trade", "id": f"{day}-trade"}


def changes_facts(raw: dict, day: str) -> dict | None:
    """The same week as the weekly video, for the video about changes to the system."""
    f = weekly_facts(raw, day)
    return {**f, "kind": "changes", "id": f"{f['id']}-changes"} if f else None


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
