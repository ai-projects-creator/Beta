"""Turns facts + script into the storyboard: scenes in order, each with its spoken lines and what to draw."""
from __future__ import annotations

import os
from datetime import date

from .sheet import NAMES
from .story import Script


# Background of the opening scene, which is also the cover in the profile grid. Red is last: the first two posts are red.
OPENERS = ["#2b50d8", "#efae1f", "#6a3fb5", "#f09bb8", "#0f7c86", "#e58a2d", "#e5482d"]


def next_opener(recent: list[str]) -> str:
    """The opening colour used longest ago. `recent` lists the colours of earlier videos, oldest first."""
    last = {c: i for i, c in enumerate(recent)}
    return min(OPENERS, key=lambda c: last.get(c, -1))


def cover_ms(b: dict) -> int:
    """The moment used as the cover: the opening sign and stamps are up and the next scene has not started."""
    first = b["scenes"][0]
    return int(min(first["marks"][0] + 2.3, first["end"] - .1) * 1000)


def build(facts: dict, s: Script, opener: str = OPENERS[0]) -> dict:
    weekly = facts["kind"] == "weekly"
    d = date.fromisoformat(facts["date"])
    tot = facts["week"] if weekly else facts["today"]
    sc: list[dict] = [{"type": "hook", "lines": s.hook_lines, "sign": s.hook_sign, "stamps": s.hook_stamps[:3],
                       "mood": s.hook_mood}]
    if weekly:
        sc.append({"type": "week", "lines": s.funnel_lines, "days": facts["days"]})
        sc.append({"type": "race", "lines": s.race_lines, "traders": facts["traders"]})
    else:
        sc.append({"type": "funnel", "lines": s.funnel_lines, "read": s.headlines_read,
                   "tickers": [t["ticker"] for t in facts["show"]], "count": tot["trades"]})
    if not facts["show"] and not weekly:
        sc.append({"type": "quiet", "lines": s.quiet_lines,
                   "traders": [{"trader": NAMES[v], "equity": facts["equity"][v]} for v in NAMES]})
    facts_by = {t["id"]: t for t in facts["show"]}
    for t in s.trades:
        f = facts_by[t.id]
        label = ("BEST TRADE" if f["pnl"] > 0 else "WORST TRADE") if weekly else f["trader"].upper()
        sc.append({"type": "trade", "lines": t.lines, "h1": t.clipping_top, "h2": t.clipping_bottom, "label": label,
                   **{k: f[k] for k in ("ticker", "side", "entry", "target", "stop", "exit", "pnl", "minutes")}})
    if tot["trades"]:
        sc.append({"type": "total", "lines": [s.total_line], "pnl": tot["pnl"],
                   "chips": [t["pnl"] for t in facts["trades"]][-10:]})
    since = facts["since_start"]
    sc.append({"type": "lesson", "lines": [x.say for x in s.lesson_lines], "visuals": [x.visual for x in s.lesson_lines],
               "sign": s.lesson_sign, "cards": [{"ticker": t["ticker"], "confidence": t["ai_confidence"],
                                                 "verdict": "NO TRADE" if t["version"] == "C" and (t["ai_confidence"] or 0) < 50 else "TRADE"}
                                                for t in facts["show"]],
               "since": {"trades": since["trades"], "pnl": since["pnl"]}})
    sc.append({"type": "out", "lines": s.out_lines, "sign": os.environ.get("HANDLE") or "SEE YOU SOON", "snow": d.month == 12 or (d.month == 1 and d.day < 7),
               "hat": d.month == 12 and 10 <= d.day <= 26})
    # colors: the opening changes per video, trades cycle through three, everything else has its own
    tc = ["#1c7f56", "#efae1f", "#f09bb8"]
    fixed = {"hook": opener, "funnel": "#2b50d8", "week": "#2b50d8", "race": "#0f7c86", "quiet": "#e58a2d",
             "total": "#3a3631", "lesson": "#6a3fb5", "out": "#14284f"}
    # used instead when the opening already has that colour
    spare = {"funnel": "#6a3fb5", "week": "#6a3fb5", "race": "#6a3fb5", "quiet": "#0f7c86", "lesson": "#0f7c86", "trade": "#e58a2d"}
    k = 0
    for x in sc:
        x["color"] = fixed.get(x["type"]) or tc[k % 3]
        if x["type"] != "hook" and x["color"] == opener:
            x["color"] = spare[x["type"]]
        k += x["type"] == "trade"
    day = f"{d.day} {d.strftime('%b').upper()}"
    m = date.fromisoformat(facts["monday"]) if weekly else d
    span = f"{m.day}\u2013{day}" if m.month == d.month else f"{m.day} {m.strftime('%b').upper()}\u2013{day}"
    label = f"WEEKLY ROUND-UP \u00b7 {span}" if weekly else f"ROBOT TRADER'S DIARY \u00b7 {day}"
    return {"id": facts["id"], "label": label, "scenes": [x for x in sc if x["lines"]],
            "names": {t["ticker"]: t["company"] for t in facts["trades"]}}
