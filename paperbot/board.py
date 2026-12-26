"""Turns facts + script into the storyboard: scenes in order, each with its spoken lines and what to draw."""
from __future__ import annotations

import os
from datetime import date

from . import market
from .sheet import NAMES
from .story import CALL_TO_ACTION, AnyScript, Changes, Script, TradeOfDay, TradeStory, Weekly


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


def _trades(facts: dict, stories: list[TradeStory], label) -> list[dict]:
    by_id = {t["id"]: t for t in facts["show"]}
    return [{"type": "trade", "lines": t.lines, "h1": t.clipping_top, "h2": t.clipping_bottom, "label": label(by_id[t.id]),
             **{k: by_id[t.id][k] for k in ("ticker", "side", "entry", "target", "stop", "exit", "pnl", "minutes")}} for t in stories]


def _recap(facts: dict, s: Script) -> list[dict]:
    tot = facts["today"]
    sc: list[dict] = [{"type": "hook", "lines": s.hook_lines, "sign": s.hook_sign, "stamps": s.hook_stamps[:3],
                       "mood": s.hook_mood}]
    sc.append({"type": "funnel", "lines": s.funnel_lines, "read": s.headlines_read,
               "tickers": [t["ticker"] for t in facts["show"]], "count": tot["trades"]})
    if not facts["show"]:
        sc.append({"type": "quiet", "lines": s.quiet_lines,
                   "traders": [{"trader": NAMES[v], "equity": facts["equity"][v]} for v in NAMES]})
    sc += _trades(facts, s.trades, lambda f: f["trader"].upper())
    if tot["trades"]:
        sc.append({"type": "total", "lines": [s.total_line], "pnl": tot["pnl"],
                   "chips": [t["pnl"] for t in facts["trades"]][-10:]})
    since = facts["since_start"]
    sc.append({"type": "lesson", "lines": [x.say for x in s.lesson_lines], "visuals": [x.visual for x in s.lesson_lines],
               "sign": s.lesson_sign, "cards": [{"ticker": t["ticker"], "confidence": t["ai_confidence"],
                                                 "verdict": "NO TRADE" if t["version"] == "C" and (t["ai_confidence"] or 0) < 50 else "TRADE"}
                                                for t in facts["show"]],
               "since": {"trades": since["trades"], "pnl": since["pnl"]}})
    return sc


def _week(facts: dict, s: Weekly) -> list[dict]:
    sc = [{"type": "hook", "lines": s.hook_lines, "sign": s.hook_sign, "stamps": [], "mood": s.hook_mood},
          {"type": "w_robots", "lines": [r.line for r in s.robots], "traders": facts["traders"],
           "hits": [[i, .55, .6] for i in range(len(s.robots))]}]
    sc += _trades(facts, s.trades, lambda f: "BIGGEST WIN" if f["pnl"] > 0 else "BIGGEST LOSS")
    n = len(s.answer_lines)
    sc.append({"type": "lesson", "lines": s.answer_lines, "visuals": ["none"] * (n - 1) + ["sign"], "sign": s.answer_sign, "cards": [], "since": {}})
    if facts["week"]["trades"]:
        sc.append({"type": "total", "lines": [s.total_line], "pnl": facts["week"]["pnl"], "chips": [t["pnl"] for t in facts["trades"]][-10:]})
    sc.append({"type": "w_next", "lines": [s.next_line], "sign": s.next_sign, "title": "NEXT UP", "hits": [[0, .75, .6]]})
    return sc


def _changes(facts: dict, s: Changes) -> list[dict]:
    many = len(s.changes) > 1
    return [{"type": "hook", "lines": s.hook_lines, "sign": s.hook_sign, "stamps": [], "mood": s.hook_mood},
            *({"type": "w_change", "lines": [c.problem, c.what, c.why], "sign": c.sign, "hits": [[0, .4, .6], [1, .45, .7]],
               "title": ("CHANGE" if c.status == "changed" else "PLAN") + (f" {i + 1}" if many else "")} for i, c in enumerate(s.changes)),
            {"type": "w_next", "lines": [s.test_line], "sign": s.test_sign, "title": "THE TEST", "hits": [[0, .75, .6]]},
            {"type": "lesson", "lines": [s.paper_line], "visuals": ["sign"], "sign": ["PAPER", "MONEY"], "cards": [], "since": {}}]


def _trade_of_day(facts: dict, s: TradeOfDay) -> list[dict]:
    t = next(t for t in facts["trades"] if t["id"] == s.trade_id)
    clip = {"h1": s.clipping_top, "h2": s.clipping_bottom}
    return [
        {"type": "hook", "lines": s.hook_lines, "sign": s.hook_sign, "stamps": [], "mood": s.hook_mood},
        {"type": "t_news", "lines": s.news_lines, "company": t["company"].upper(), "hits": [[0, .5, .6]], **clip},
        {"type": "t_thought", "lines": s.thought_lines, "sign": s.thought_sign, "confidence": t["ai_confidence"],
         "expected": t["ai_expected_move_pct"], "side": t["side"], "hits": [[len(s.thought_lines) - 1, 1.05, .6]]},
        {"type": "trade", "lines": [s.action_line, s.outcome_line], "label": t["trader"].upper(), **clip,
         **{k: t[k] for k in ("ticker", "side", "entry", "target", "stop", "exit", "pnl", "minutes")}},
        {"type": "lesson", "lines": s.lesson_lines, "visuals": ["none"] + ["sign"] * (len(s.lesson_lines) - 1),
         "sign": s.lesson_sign, "cards": [], "since": {}},
        {"type": "total", "lines": [s.result_line], "pnl": facts["today"]["pnl"], "chips": [x["pnl"] for x in facts["trades"]][-10:]}]


def _paint(scenes: list[dict], opener: str):
    """The opening changes per video. Every other scene has its usual color, unless the opening or a neighbour has it."""
    usual = {"hook": opener, "funnel": "#2b50d8", "quiet": "#e58a2d", "total": "#3a3631", "t_news": "#2b50d8", "t_thought": "#0f7c86",
             "lesson": "#6a3fb5", "w_robots": "#0f7c86", "w_change": "#e58a2d", "w_next": "#f09bb8", "out": "#14284f"}
    trades = ["#1c7f56", "#efae1f", "#f09bb8"]
    for i, x in enumerate(x for x in scenes if x["type"] == "trade"):
        x["color"] = trades[i % 3]
    for x in scenes:
        x.setdefault("color", usual.get(x["type"]))
    for i, x in enumerate(scenes[1:], 1):
        near = {opener, scenes[i - 1]["color"]} | ({scenes[i + 1]["color"]} if i + 1 < len(scenes) else set())
        if x["color"] in (opener, scenes[i - 1]["color"]):
            x["color"] = next(c for c in OPENERS if c not in near)


# the question of the ending, painted for people who watch without sound
ASK_SIGN = {"daily": ["CAN AI", "LEARN THIS?"], "trade": ["WOULD YOU", "HAVE BOUGHT?"], "weekly": ["PICK YOUR", "ROBOT"],
            "changes": ["WILL IT", "WORK?"]}


def build(facts: dict, s: AnyScript, opener: str = OPENERS[0]) -> dict:
    d = date.fromisoformat(facts["date"])
    sc = {"trade": _trade_of_day, "weekly": _week, "changes": _changes, "daily": _recap}[facts["kind"]](facts, s)
    sc.append({"type": "out", "lines": CALL_TO_ACTION[facts["kind"]], "ask": ASK_SIGN[facts["kind"]],
               "sign": os.environ.get("HANDLE") or "SEE YOU SOON", "snow": d.month == 12 or (d.month == 1 and d.day < 7),
               "hat": d.month == 12 and 10 <= d.day <= 26})
    _paint(sc, opener)
    if "monday" in facts:
        span = f"WEEK {facts['week_number']}"
        when = f"{span} ({market.short(date.fromisoformat(facts['monday']))}-{market.short(d)})"
    else:
        span = f"DAY {facts['day_number']}"
        when = f"{span} ({market.short(d)})"
    sc[0]["when"] = when
    label = {"daily": "ROBOT TRADER'S DIARY", "trade": "TRADE OF THE DAY", "weekly": "THE WEEK IN REVIEW",
             "changes": "WHAT WE CHANGED"}[facts["kind"]] + f" \u00b7 {span}"
    return {"id": facts["id"], "label": label, "scenes": [x for x in sc if x["lines"]],
            "names": {t["ticker"]: t["company"] for t in facts["trades"]}}
