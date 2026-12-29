"""Turns facts + script into the storyboard: scenes in order, each with its spoken lines and what to draw."""
from __future__ import annotations

import os
import re
from datetime import date

from . import market
from .sheet import DAY_NOTES
from .story import CALL_TO_ACTION, AnyScript, BigStory, Changes, Duel, Monthly, Script, TradeOfDay, TradeStory, Weekly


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
    sc += [{"type": "w_change", "lines": [m.problem, m.what, m.why], "sign": m.sign, "title": m.title.upper(), "color": ["#e58a2d", "#0f7c86"][i % 2],
            "stamps": [["PROBLEM", ""], ["THE CHOICE", ""]][i % 2], "hits": [[0, .4, .6], [1, .45, .7]]} for i, m in enumerate(s.moments)]
    sc.append({"type": "funnel", "lines": s.funnel_lines, "read": s.headlines_read,
               "tickers": [t["ticker"] for t in facts["show"]], "count": tot["trades"]})
    if not facts["show"]:
        sc.append({"type": "quiet", "lines": s.quiet_lines,
                   "traders": [{"trader": n, "equity": facts["equity"][v]} for v, n in facts["names"].items()]})
    sc += _trades(facts, s.trades, lambda f: f["trader"].upper())
    if tot["trades"]:
        sc.append({"type": "total", "lines": [s.total_line], "pnl": tot["pnl"],
                   "chips": [t["pnl"] for t in facts["trades"]][-10:]})
    since = facts["since_start"]
    sc.append({"type": "lesson", "lines": [x.say for x in s.lesson_lines], "visuals": [x.visual for x in s.lesson_lines],
               "sign": s.lesson_sign, "cards": [{"ticker": t["ticker"], "stamp": "BUY" if t["side"] == "long" else "SHORT", "confidence": t["ai_confidence"],
                                                 "verdict": "NO TRADE" if t["version"] == "C" and (t["ai_confidence"] or 0) < 50 else "TRADE"}
                                                for t in facts["show"]],
               "since": {"trades": since["trades"], "pnl": since["pnl"]}})
    return sc


PAPER = ["PAPER MONEY", "FOR NOW"]


def _sign(lines: list[str], sign: list[str]) -> dict:
    return {"type": "lesson", "lines": lines, "visuals": ["none"] * (len(lines) - 1) + ["sign"], "sign": sign, "cards": [], "since": {}}


def _call(t: dict, lines: list[str], clip: dict, label: str) -> dict:
    """A trade that ended, or one that is still open and drawn up to the last price."""
    still = t["status"] != "closed"
    n = t.get("trading_day_number")
    return {"type": "trade", "lines": lines, "label": label, **clip, **{k: t[k] for k in ("ticker", "side", "entry", "target", "stop")}, "open": still,
            "exit": t["price_now"] if still else t["exit"], "pnl": t["pnl_so_far"] if still else t["pnl"], "minutes": 0 if still else t["minutes"],
            "held": f"DAY {n}" if still else t["held"].upper()}


def _scoreboard(facts: dict, robots) -> dict:
    return {"type": "w_robots", "lines": [r.line for r in robots], "hits": [[i, .55, .6] for i in range(len(robots))],
            "traders": [{"trader": t["trader"], "trades": t["closed_trades"], "open": t["open_positions"], "pnl": t["result_so_far"]} for t in facts["standing"]]}


def _steady(facts: dict, line: str, sign: list[str]) -> dict:
    """Days (later weeks) up and down per robot, as green and red blocks."""
    unit = "days" if facts["trading_days_so_far"] <= 10 else "weeks"
    return {"type": "w_steady", "lines": [line], "sign": sign, "unit": unit.upper(), "hits": [[0, .3, .5]],
            "rows": [{"trader": s["trader"], "up": s[f"{unit}_up"], "down": s[f"{unit}_down"], "flat": s["days_flat"] if unit == "days" else 0,
                      "drop": s["biggest_drop_from_a_peak_pct"]} for s in facts["steadiness"]]}


def _versus(facts: dict, lines: list[str]) -> list[dict]:
    """The robots, the S&P 500 and Nvidia as bars: this week first, then since the start."""
    v = facts["versus"]
    if not lines:
        return []
    if not v:
        return [_sign(lines, ["S&P 500:", f"{facts['sp500_change_pct']:+.2f}%"])]
    parts = [("THIS WEEK", v["this_week_pct"])] * (len(lines) > 1 and bool(v["this_week_pct"])) + [("SINCE 30.12.26", v["since_start_pct"])]
    return [{"type": "w_versus", "lines": lines, "hits": [[i, .3, .5] for i in range(len(lines))],
             "parts": [{"title": t, "bars": [[k.upper(), x] for k, x in p.items()]} for t, p in parts]}]


def _week(facts: dict, s: Weekly) -> list[dict]:
    by_id = {t["id"]: t for t in facts["show"]}
    calls = [_call(by_id[t.id], t.lines, {"h1": t.clipping_top, "h2": t.clipping_bottom},
                   "BEST CALL" if (by_id[t.id].get("pnl") or by_id[t.id].get("pnl_so_far") or 0) > 0 else "WORST CALL") for t in s.trades]
    return [{"type": "hook", "lines": s.hook_lines, "sign": s.hook_sign, "stamps": [], "mood": s.hook_mood},
            _scoreboard(facts, s.robots), _steady(facts, s.steady_line, s.steady_sign), *_versus(facts, s.versus_lines), *calls,
            *([_sign(s.stayed_out_lines, s.stayed_out_sign)] if s.stayed_out_lines else []),
            {"type": "w_next", "lines": [s.next_line], "sign": s.next_sign, "title": "NEXT UP", "hits": [[0, .75, .6]]}, _sign([s.paper_line], PAPER)]


def _duel(facts: dict, s: Duel) -> list[dict]:
    return [{"type": "hook", "lines": s.hook_lines, "sign": s.hook_sign, "stamps": [], "mood": s.hook_mood},
            _scoreboard(facts, s.robots), _sign(s.moment_lines, s.moment_sign), _steady(facts, s.verdict_line, s.verdict_sign), _sign([s.paper_line], PAPER)]


def _story(facts: dict, s: BigStory) -> list[dict]:
    f = facts["story"]
    clip = {"h1": s.clipping_top, "h2": s.clipping_bottom}
    return [
        {"type": "hook", "lines": s.hook_lines, "sign": s.hook_sign, "stamps": [], "mood": s.hook_mood},
        {"type": "t_news", "lines": s.news_lines, "company": s.company.upper(), "hits": [[0, .5, .6]], **clip},
        {"type": "t_thought", "lines": s.thought_lines, "sign": s.thought_sign, "confidence": f["ai_confidence"],
         "expected": abs(f["ai_expected_move_pct"]) if f["ai_expected_move_pct"] is not None else None,
         "side": "short" if (f["ai_expected_move_pct"] or 0) < 0 else "long", "hits": [[len(s.thought_lines) - 1, 1.05, .6]]},
        {"type": "s_action", "lines": [s.action_line], "did": ["BOUGHT" if n in f["robots_that_bought"] else "SHORTED" if n in f["robots_that_sold_short"] else "PASSED" if n in f["robots_that_passed"] else "NO LUCK" for n in facts["names"].values()], "names": list(facts["names"].values()), "hits": [[0, .6, .6]]},
        {"type": "s_move", "lines": [s.move_line], "ticker": f["ticker"], "move": f["move_pct"], "after": facts["time_after_the_headline"].upper() + " LATER", "hits": [[0, 1.3, .7]]},
        {"type": "lesson", "lines": s.lesson_lines, "visuals": ["none"] * (len(s.lesson_lines) - 1) + ["sign"], "sign": s.lesson_sign,
         "cards": [], "since": {}}, _sign([s.paper_line], PAPER)]


def _month(facts: dict, s: Monthly) -> list[dict]:
    months = [{"name": m["month"][:3].upper(), "pnl": m["result"]["pnl"]} for m in facts["earlier_months"][-4:] + [facts]]
    n = len(s.learning_lines)
    return [{"type": "hook", "lines": s.hook_lines, "sign": s.hook_sign, "stamps": [], "mood": s.hook_mood},
            {"type": "m_spend", "lines": s.spend_lines, "total": facts["ai_spend_usd"], "hits": [[0, .4, .6]],
             "rows": [[k.upper(), v] for k, v in facts["ai_spend_parts_usd"].items()]},
            {"type": "w_robots", "lines": [r.line for r in s.robots], "traders": facts["traders"],
             "hits": [[i, .55, .6] for i in range(len(s.robots))]},
            *([{"type": "total", "lines": [s.total_line], "pnl": facts["result"]["pnl"], "chips": facts["weeks"]}] if facts["result"]["trades"]
              else [{"type": "lesson", "lines": [s.total_line], "visuals": ["sign"], "sign": ["0 TRADES"], "cards": [], "since": {}}]),
            {"type": "m_compare", "lines": s.compare_lines, "months": months, "hits": [[0, .5, .6]]},
            *([{"type": "m_evolve", "lines": [e.line for e in s.evolution], "hits": [[i, .35, .6] for i in range(len(s.evolution))],
                "steps": [{"area": {"models": "AI MODELS", "news": "NEWS SOURCES", "budget": "BUDGET", "rules": "RULES", "social": "GOING PUBLIC"}[e.area],
                           "sign": e.sign} for e in s.evolution]}] if s.evolution else []),
            *({"type": "m_found", "lines": [d.line], "sign": d.sign, "title": f"DISCOVERY {i + 1}", "hits": [[0, .7, .6]]}
              for i, d in enumerate(s.discoveries)),
            {"type": "lesson", "lines": s.learning_lines, "visuals": ["none"] * (n - 1) + ["sign"], "sign": s.learning_sign, "cards": [], "since": {}},
            {"type": "w_next", "lines": [s.next_line], "sign": s.next_sign, "title": "NEXT MONTH", "hits": [[0, .75, .6]]}]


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
        {"type": "t_thought", "lines": s.thought_lines, "sign": s.thought_sign, "confidence": t.get("chance_over_5_days_pct"), "sure": "OVER 5 DAYS",
         "expected": None, "side": t["side"], "hits": [[len(s.thought_lines) - 1, 1.05, .6]]},
        _call(t, [s.action_line, s.outcome_line, s.closing_line], clip, t["trader"].upper()),
        _sign(s.lesson_lines, s.lesson_sign), _sign([s.paper_line], PAPER)]


def _paint(scenes: list[dict], opener: str):
    """The opening changes per video. Every other scene has its usual color, unless the opening or a neighbour has it."""
    usual = {"hook": opener, "funnel": "#2b50d8", "quiet": "#e58a2d", "total": "#3a3631", "t_news": "#2b50d8", "t_thought": "#0f7c86",
             "lesson": "#6a3fb5", "w_robots": "#0f7c86", "w_steady": "#1c7f56", "w_versus": "#2b50d8", "w_change": "#e58a2d", "w_next": "#f09bb8", "m_spend": "#1c7f56", "m_compare": "#2b50d8", "m_evolve": "#6a3fb5", "s_action": "#e58a2d", "s_move": "#1c7f56", "out": "#14284f"}
    trades = ["#1c7f56", "#efae1f", "#f09bb8"]
    for i, x in enumerate(x for x in scenes if x["type"] == "trade"):
        x["color"] = trades[i % 3]
    for i, x in enumerate(x for x in scenes if x["type"] == "m_found"):
        x["color"] = ["#e58a2d", "#f09bb8", "#0f7c86"][i % 3]
    for x in scenes:
        x.setdefault("color", usual.get(x["type"]))
    for i, x in enumerate(scenes[1:], 1):
        near = {opener, scenes[i - 1]["color"]} | ({scenes[i + 1]["color"]} if i + 1 < len(scenes) else set())
        if x["color"] in (opener, scenes[i - 1]["color"]):
            x["color"] = next(c for c in OPENERS if c not in near)


# the question of the ending, painted for people who watch without sound
ASK_SIGN = {"daily": ["CAN AI", "LEARN THIS?"], "duel": ["WHICH ROBOT", "IS YOURS?"], "trade": ["WOULD YOU", "HAVE BOUGHT?"], "weekly": ["PICK YOUR", "ROBOT"],
            "changes": ["WILL IT", "WORK?"], "monthly": ["WHAT SHOULD", "WE TRY?"], "story": ["WOULD YOU", "HAVE TRADED?"]}


def build(facts: dict, s: AnyScript, opener: str = OPENERS[0]) -> dict:
    d = date.fromisoformat(facts["date"])
    sc = {"trade": _trade_of_day, "duel": _duel, "weekly": _week, "changes": _changes, "daily": _recap, "monthly": _month, "story": _story}[facts["kind"]](facts, s)
    sc.append({"type": "out", "lines": CALL_TO_ACTION[facts["kind"]], "ask": ["WOULD YOU", "HAVE DONE IT?"] if any(x.get("side") == "short" for x in sc) and facts["kind"] == "trade" else ASK_SIGN[facts["kind"]],
               "sign": os.environ.get("HANDLE") or "SEE YOU SOON", "snow": d.month == 12 or (d.month == 1 and d.day < 7),
               "hat": d.month == 12 and 10 <= d.day <= 26})
    for x in sc:  # signs are typed in capitals, and the writer sometimes drops the apostrophe
        if isinstance(x.get("sign"), list):
            x["sign"] = [re.sub(r"\b(IS|ARE|DOES|DID|DO|WAS|HAS|CA|WO|COULD|WOULD|SHOULD)NT\b", r"\1N'T", t, flags=re.I) for t in x["sign"]]
    if "story_of_the_day" in facts:
        sc[-1].update(lines=DAY_NOTES[facts["date"]]["ending"], ask=DAY_NOTES[facts["date"]]["ending_sign"],
                      announce=DAY_NOTES[facts["date"]].get("announcement_sign", ""))
    _paint(sc, opener)
    if "month_number" in facts:
        span = f"MONTH {facts['month_number']}"
        when = f"{span} ({market.short(date.fromisoformat(facts['first']))}-{market.short(d)})"
    elif "monday" in facts:
        span = f"WEEK {facts['week_number']}"
        when = f"{span} ({market.short(date.fromisoformat(facts['monday']))}-{market.short(date.fromisoformat(facts['friday']))})"
    else:
        span = f"DAY {facts['day_number']}"
        when = f"{span} ({market.short(d)})"
    sc[0]["when"] = when
    label = {"daily": "ROBOT TRADER'S DIARY", "trade": "ONE TRADE", "duel": "ROBOT FACE-OFF", "weekly": "THE WEEK IN REVIEW",
             "changes": "WHAT WE CHANGED", "monthly": "THE MONTH IN REVIEW", "story": "ONE HEADLINE"}[facts["kind"]] + f" \u00b7 {span}"
    return {"id": facts["id"], "label": label, "scenes": [x for x in sc if x["lines"]],
            "names": {t["ticker"]: t["company"] for t in facts["trades"]}}
