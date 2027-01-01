import json
import os
import time
from datetime import date
from types import SimpleNamespace as NS

import pytest

os.environ.setdefault("SHEET_ID", "x")
from paperbot import __main__ as app
from paperbot import board, instagram, market, sheet, speech, story, telegram, voice
from paperbot.net import ApiError
from paperbot.state import State


def row(key, tick, day, pnl, conf="40", v="C", t0="18:00", t1="18:38"):
    return {"Key": key, "Version": v, "Status": "closed", "Ticker": tick, "Company": f"{tick} Corp", "Side": "long",
            "Entered": f"{day} {t0}", "Exited": f"{day} {t1}", "Entry": "10", "Target": "11", "Stop": "9", "Exit": "10.5",
            "Exit reason": "time", "Realistic P&L $": pnl, "AI confidence": conf, "Headline": f"{tick} does a thing in a long headline",
            "Source": "x", "AI rationale": "r"}


RAW = {"blog": [{"Date": "2026-12-21", "Daily Blog": "Monday post 1,098 headlines"},
                {"Date": "2026-12-23", "Daily Blog": "About 1,900 headlines. Down $21.33 in total."},
                {"Date": "2026-12-24", "Daily Blog": "Quiet. 940 headlines."}],
       "trades": [row("C-4", "DDD", "2026-12-23", "-$1.80", t0="20:05", t1="20:09"), row("C-3", "CCC", "2026-12-23", "-$2.25"),
                  row("C-2", "BBB", "2026-12-23", "$1.55"), row("C-1", "AAA", "2026-12-21", "-$18.82")],
       "equity": [{"Time (local)": "2026-12-20 1:00", "A": "1000", "B": "1000", "C": "1000"},
                  {"Time (local)": "2026-12-25 1:00", "A": "10000", "B": "10000", "C": "10000"}]}


def test_facts_and_cent_differences():
    f = sheet.daily_facts(RAW, "2026-12-23")
    assert f["today"] == {"trades": 3, "wins": 1, "losses": 2, "pnl": -2.5}
    assert f["since_start"]["pnl"] == -21.33          # rows add up to 21.32, the blog says 21.33
    assert sheet.daily_facts(RAW, "2026-12-22") is None


def new_row(key, tick, day, v, closed=None, pnl="$5.00", side="long", now="10.60"):
    out = {**row(key, tick, day, pnl, v=v), "Side": side, "Target": "16", "Measured chance": "63%", "Unrealised P&L $": "", "Price now": ""}
    if closed:
        return {**out, "Exited": f"{closed} 18:38", "Exit reason": "trailing_stop"}
    return {**out, "Status": "open", "Exited": "", "Exit": "", "Realistic P&L $": "", "Unrealised P&L $": pnl, "Price now": now}


def balances(day, a, b, c):
    return {"Time (local)": f"{day} 22:00", "A": a, "B": b, "C": c}


# the rebuilt robots: Middleweight has 1 open position, Lightweight nothing, Hunter 1 open and 1 closed trade
NEW = {"blog": [{"Date": d, "Daily Blog": "x"} for d in ("2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-04", "2027-01-05")],
       "trades": [new_row("A-9", "MID", "2026-12-30", "A", pnl="$12.40"), new_row("C-20", "BIG", "2026-12-31", "C", pnl="-$31.10", side="short"),
                  new_row("C-21", "WIN", "2026-12-30", "C", closed="2027-01-04", pnl="$140.00"), *RAW["trades"]],
       "equity": [balances("2026-12-30", "10010", "10000", "9950"), balances("2026-12-31", "10005", "10000", "9990"),
                  balances("2027-01-04", "10012", "10000", "10120"), balances("2027-01-05", "10012.4", "10000", "10108.9")],
       "benchmarks": [{"Date": d, "SPY close": a, "NVDA close": b, "A": "", "B": "", "C": ""}
                      for d, a, b in (("2026-12-29", "600", "200"), ("2026-12-31", "606", "190"), ("2027-01-05", "609", "210"))]}


@pytest.fixture(autouse=True)
def no_index(monkeypatch):
    monkeypatch.setattr(market, "sp500", lambda a, b: None)


@pytest.mark.parametrize("text,said", [
    ("Up $1.55.", "Up one dollar fifty five."), ("Down $2.25", "Down two dollars twenty five"),
    ("about 1,900 headlines", "about nineteen hundred headlines"), ("$994.65", "nine hundred ninety four dollars sixty five"),
    ("54% right", "fifty four percent right"), ("in 0.6 hours", "in zero point six hours"), ("$0.26", "twenty six cents"),
    ("1,098 stories", "one thousand ninety eight stories"), ("The AI said no", "The AI said no")])
def test_spoken(text, said):
    assert speech.spoken(text) == said


def test_ai_is_said_as_two_letters():
    tokenizer = NS(phonemize=lambda text, lang: "ðɪ ˌeɪˈaɪ sˈɛd")
    assert voice.phonemes(NS(tokenizer=tokenizer), "The AI said") == "ðɪ ˈeɪ ˈaɪ sˈɛd"


def test_captions_are_short_and_complete():
    t = "It uses paper money, so nothing real is at stake."
    c = speech.chunks(t)
    assert all(6 <= len(x) <= 31 for x in c) and "".join("".join(c).split()) == "".join(t.replace(",", "").replace(".", "").split())


@pytest.mark.parametrize("facts", [sheet.daily_facts(RAW, "2026-12-23"), sheet.daily_facts(RAW, "2026-12-24")])
def test_template_passes_its_own_checks(facts):
    s = story.template(facts)
    assert story.problems(s, facts) == []
    b = board.build(facts, s)
    assert b["scenes"][0]["type"] == "hook" and b["scenes"][-1]["type"] == "out"


@pytest.mark.parametrize("facts", [sheet.daily_facts(RAW, "2026-12-23"), sheet.daily_facts(RAW, "2026-12-24")])
def test_neighbouring_scenes_never_share_a_color(facts):
    for opener in board.OPENERS:
        colors = [x["color"] for x in board.build(facts, story.template(facts), opener)["scenes"]]
        assert colors[0] == opener and opener not in colors[1:] and None not in colors
        assert all(a != b for a, b in zip(colors, colors[1:]))


PAPER = "It is paper money for now, until the AI proves itself."
WHO = dict(hook_mood="worried", caption="An AI trading bot and its first week.", hashtags=["AItrading"], paper_line=PAPER)


def trade_script(**kw):
    return story.TradeOfDay(**{**WHO, **dict(
        trade_id="C-20", hook_lines=["Why did a robot bet on a fall?"], hook_sign=["A BET", "ON A FALL"], clipping_top="BIG DOES", clipping_bottom="A THING",
        news_lines=["A headline said that BIG did a thing."], thought_lines=["The AI saw a 63% chance that it would fall."], thought_sign=["63%"],
        action_line="Hunter sold the stock short, which is a bet that it falls.", outcome_line="So far it is down $31.10, and it is still open.",
        closing_line="It gets out at its stop, on opposite news, or after 4 weeks.", lesson_lines=["A chance is not a promise, and 1 trade proves nothing."],
        lesson_sign=["NO PROMISE"]), **kw})


def test_one_trade_open_or_closed():
    f = sheet.trade_facts(NEW, "2027-01-05")
    assert f["id"] == "2027-01-05-trade" and {t["id"] for t in f["trades"]} == {"C-21"}   # a big win goes before everything else
    assert "big win" in f["trades"][0]["why_now"]
    f = sheet.trade_facts(NEW, "2027-01-05", {"C-21"})
    assert [t["id"] for t in f["trades"]] == ["C-20", "A-9"] and f["trades"][0]["trading_day_number"] == 3
    assert sheet.trade_facts(NEW, "2027-01-05", {"C-21"}, events_only=True) is None
    assert sheet.trade_facts(NEW, "2027-01-05", {"C-21", "C-20", "A-9"}) is None and sheet.trade_facts(RAW, "2026-12-23") is None
    good = trade_script()
    assert story.problems(good, f) == []

    def broken(**kw):
        return " ".join(story.problems(good.model_copy(update=kw), f))
    assert "trade_id must be" in broken(trade_id="C-1") and "still open" in broken(outcome_line="Down $31.10.")
    assert "must give the result, $31.10" in broken(outcome_line="So far down $12.40.") and "other way" in broken(outcome_line="So far up $31.10.")
    assert "until the AI proves itself" in broken(paper_line="It is all paper money.") and "until the AI proves itself" in broken(caption="Only paper money.")
    b = board.build(f, good)
    assert [x["type"] for x in b["scenes"]] == ["hook", "t_news", "t_thought", "trade", "lesson", "lesson", "out"]
    t = b["scenes"][3]
    assert t["open"] and t["target"] is None and t["exit"] == 10.6 and t["held"] == "DAY 3" and b["scenes"][2]["confidence"] == 63


def test_first_trades_and_reversals_are_events():
    f = sheet.trade_facts(NEW, "2026-12-30", events_only=True)
    assert f is None or all(t["why_now"] for t in f["trades"])
    raw = {**NEW, "blog": NEW["blog"][:4]}
    f = sheet.trade_facts(raw, "2026-12-31", events_only=True)
    assert "first trade ever of the rebuilt Middleweight" in {t["id"]: t["why_now"] for t in f["trades"]}["A-9"]
    f = sheet.trade_facts(raw, "2026-12-31", events_only=True, rows=[{"Trades": "C-20", "AI direction": "long"}])
    assert "opposite" in {t["id"]: t["why_now"] for t in f["trades"]}["C-20"]


def robots(*lines):
    return [story.RobotWeek(version=v, line=x) for v, x in zip("ABC", lines)]


LINES = ("Middleweight is up $12.40 so far.", "Lightweight has not traded yet.", "Hunter is up $108.90 so far.")


def test_face_off():
    f = sheet.duel_facts(NEW, "2027-01-05")
    assert [x["result_so_far"] for x in f["standing"]] == [12.4, 0, 108.9] and f["trading_days_so_far"] == 4
    assert [t["id"] for t in f["best_and_worst_call"]] == ["C-21", "C-20"]
    assert f["steadiness"][2] == {"trader": "Hunter", "days_up": 2, "days_down": 2, "days_flat": 0, "weeks_up": 1, "weeks_down": 1, "biggest_drop_from_a_peak_pct": 0.5}
    s = story.Duel(**WHO, hook_lines=["3 robots, 3 characters. Who stays steady?"], hook_sign=["WHO STAYS", "STEADY?"], robots=robots(*LINES),
                   moment_lines=["1 win of $140 by Hunter made the difference."], moment_sign=["1 CALL"], verdict_line="After 4 trading days it is far too early to tell, so we keep on watching.",
                   verdict_sign=["TOO EARLY"])
    assert story.problems(s, f) == []
    assert "robot A must give the result" in " ".join(story.problems(s.model_copy(update={"robots": robots("Middleweight is calm.", *LINES[1:])}), f))
    b = board.build(f, s)
    assert [x["type"] for x in b["scenes"]] == ["hook", "w_robots", "lesson", "w_steady", "lesson", "out"] and b["scenes"][0]["when"] == "DAY 15 (05.01.27)"
    assert sheet.duel_facts({**NEW, "trades": RAW["trades"]}, "2027-01-05") is None   # nothing to compare yet


def test_weekly_scoreboard():
    raw = {**NEW, "blog": NEW["blog"][:4], "trades": [new_row("A-9", "MID", "2026-12-30", "A", pnl="$12.40"), new_row("C-20", "BIG", "2026-12-31", "C", pnl="-$31.10")]}
    f = sheet.weekly_facts(raw, "2027-01-02")
    assert f["id"] == "week-2026-12-28" and f["versus"]["since_start_pct"] == {"Middleweight": .12, "Lightweight": 0.0, "Hunter": -.31, "S&P 500": 1.0, "Nvidia": -5.0}
    assert any("rebuilt during this week" in n for n in f["notes"]) and f["opened_this_week"] == 2
    s = story.Weekly(**WHO, hook_lines=["Week 3: 3 robots with $10,000 each. Who stays steady?"], hook_sign=["WHO STAYS", "STEADY?"],
                     robots=robots("Middleweight is up $12.40 so far.", LINES[1], "Hunter is down $31.10 so far."), steady_line="Nobody has had a big drop yet.", steady_sign=["CALM"],
                     versus_lines=["Since the start the S&P 500 is up 1%, Nvidia is down 5% and Middleweight is up 0.12%."],
                     trades=[story.TradeStory(id="A-9", clipping_top="A", clipping_bottom="B", lines=["Middleweight bought MID.", "So far up $12.40."]),
                             story.TradeStory(id="C-20", clipping_top="A", clipping_bottom="B", lines=["Hunter bought BIG.", "Still open, down $31.10."])],
                     stayed_out_lines=[], stayed_out_sign=[], next_line="Next week we watch the open positions.", next_sign=["WATCH"])
    assert story.problems(s, f) == []
    assert "Nvidia since the start" in " ".join(story.problems(s.model_copy(update={"versus_lines": ["The S&P 500 is up 1%."]}), f))
    b = board.build(f, s)
    assert [x["type"] for x in b["scenes"]] == ["hook", "w_robots", "w_steady", "w_versus", "trade", "trade", "w_next", "lesson", "out"]
    assert b["scenes"][0]["when"] == "WEEK 3 (28.12.26-01.01.27)"
    late = sheet.versus(NEW, "2027-01-05")   # the week before has no robot values in the tab, so only the long comparison is shown
    assert late["this_week_pct"] is None and late["since_start_pct"]["Nvidia"] == 5.0
    assert sheet.versus({**NEW, "benchmarks": []}, "2027-01-05") is None


def test_the_invented_sheet_gives_facts_for_every_kind():
    from paperbot import sample
    for kind in ("duel", "trade", "weekly"):
        monkey = app.find_facts.__globals__["sheet"]
        old, monkey.news_log = monkey.news_log, lambda: []
        try:
            assert app.find_facts(kind, sample.DAY.get(kind, sample.LAST), sample.RAW, set())
        finally:
            monkey.news_log = old


def test_one_set_of_numbers_for_a_robot():
    bench = lambda d, c: {"Date": d, "SPY close": "600", "NVDA close": "200", "A": "10000", "B": "10000", "C": c}
    raw = {**NEW, "blog": NEW["blog"][:4], "trades": [{**new_row("C-20", "BIG", "2026-12-31", "C", pnl="$6.16"), "Measured chance": "0.785"}],
           "benchmarks": [bench("2026-12-29", "10000"), bench("2026-12-30", "10000"), bench("2026-12-31", "9999.40")]}
    f = sheet.weekly_facts(raw, "2027-01-02")
    assert f["trades"][0]["chance_over_5_days_pct"] == 78.5
    assert f["standing"][2]["result_so_far"] == 6.16 and f["versus"]["since_start_pct"]["Hunter"] == .06
    assert sheet.steadiness(raw, "2026-12-31") == sheet.steadiness(raw, "2027-01-01") == sheet.steadiness(raw, "2027-01-03")   # no market on those days
    assert f["steadiness"][2]["days_up"] == 1 and f["steadiness"][2]["weeks_down"] == 0 and f["steadiness"][2]["days_flat"] == 1


def test_old_and_new_results_are_never_mixed():
    f = sheet.monthly_facts({**NEW, "blog": RAW["blog"] + NEW["blog"][:4], "trades": [new_row("C-20", "BIG", "2026-12-30", "C", closed="2026-12-31", pnl="$7.00"), *RAW["trades"]]}, "2026-12-31")
    assert [t["trader"] for t in f["traders"]] == ["Sniper", "Drift rider", "Hunter"] and f["traders"][2]["pnl"] == -21.32
    assert any("rebuilt robots, from 30 December on, closed 1 trades with a result of $7.00" in n for n in f["notes"])
    assert sheet.names_on("2026-12-29")["A"] == "Sniper" and sheet.names_on("2026-12-30")["A"] == "Middleweight"


def test_the_plan_for_each_day():
    from datetime import datetime, timezone
    st = app.State()
    at = lambda *x: app.plan(st, raw, datetime(*x, tzinfo=timezone.utc))
    raw = {"blog": [{"Date": d} for d in ("2026-12-30", "2026-12-31", "2027-01-04", "2027-01-05", "2027-01-07", "2027-02-01")]}
    assert at(2026, 12, 30, 21, 40) == ["event"] and at(2026, 12, 30, 15, 0) == ["event"]
    assert at(2026, 12, 31, 21, 40) == []                                                  # the December overview is made by hand
    assert at(2027, 1, 4, 21, 40) == ["event"] and at(2027, 1, 5, 21, 40) == ["event", "duel", "story"] and at(2027, 1, 7, 21, 40) == ["event", "trade", "story"]
    assert at(2027, 1, 6, 21, 40) == []                                                   # the robots' log is not in yet
    assert at(2027, 1, 2, 7, 0) == [] and at(2027, 1, 2, 8, 5) == ["weekly"] and at(2027, 1, 3, 8, 5) == ["changes"] and at(2027, 1, 3, 2, 0) == []
    assert at(2027, 2, 1, 21, 40) == ["monthly", "event"]                                  # January ended on a Sunday
    st.videos["x"] = {"status": "approved", "made": datetime(2027, 1, 5, 21, 40, tzinfo=timezone.utc).timestamp()}
    assert at(2027, 1, 6, 2, 0) == []                                                     # one a day, and it is still 5 January in New York


def changes_script(n):
    c = story.Change(status="changed", sign=["NEW STOPS"], problem="The old stops were far too tight for most of the stocks.",
                     what="Every stop now fits how much its own stock normally moves.", why="That should leave a good trade some room.")
    return story.Changes(hook_lines=["Why did our robots keep getting thrown out of good trades?"], hook_sign=["THROWN OUT"],
                         hook_mood="sad", changes=[c] * n, test_line="The next weeks will show whether it helped.",
                         test_sign=["WAIT", "AND SEE"], paper_line="It is paper money for now, until the AI proves itself.",
                         caption="c", hashtags=["AI"])


def test_changes_video_only_when_something_changed(tmp_path, monkeypatch):
    f = sheet.changes_facts(RAW, "2026-12-26")
    assert f["id"] == "week-2026-12-21-changes" and f["changes"][0]["date"] == "2026-12-25"   # a day without a blog post
    assert story.problems(changes_script(2), f) == [] and story.problems(changes_script(0), f) == []
    types = [x["type"] for x in board.build(f, changes_script(2))["scenes"]]
    assert types == ["hook", "w_change", "w_change", "w_next", "lesson", "out"]
    monkeypatch.setattr("paperbot.state.SITE", tmp_path)
    monkeypatch.setattr(app, "SITE", tmp_path)
    monkeypatch.setattr(sheet, "load", lambda: RAW)
    monkeypatch.setattr(story, "write", lambda facts, earlier=None, opening="": (changes_script(0), True))
    app.make("changes", "2026-12-26", None)
    assert State().videos[f["id"]]["status"] == "skipped" and not list(tmp_path.glob("*.mp4"))


def test_opening_color_rotates():
    seen = ["#e5482d", "#e5482d"]
    for _ in range(14):
        seen.append(board.next_opener(seen))
    assert all(len(set(seen[i:i + 7])) == 7 for i in range(2, 10))


def test_bad_scripts_are_caught(monkeypatch):
    f = sheet.daily_facts(RAW, "2026-12-23")
    good = story.template(f)

    def broken(**kw):
        return " ".join(story.problems(good.model_copy(update=kw), f))
    assert "not in the facts" in broken(total_line="Down $7.77 today.")
    assert "digits" in broken(total_line="Down twenty dollars.")
    assert "in that order" in broken(trades=good.trades[::-1])
    t = good.trades[0].model_copy(update={"lines": ["Bought it.", "Up $2.25."]})
    assert "other way" in broken(trades=[t] + good.trades[1:])
    monkeypatch.setenv("BANNED_WORDS", "Acme, Zed")
    blocked = broken(caption="Built at acme.")
    assert "blocked name" in blocked and "acme" not in blocked.lower()
    assert story.hide("Built at ACME, by Zed.") == "Built at [blocked], by [blocked]."


def client(*scripts, reviews=()):
    it, seen, reviews = iter(scripts), [], list(reviews)

    def parse(**kw):
        seen.append(kw)
        if kw["output_format"] is story.Review:
            return NS(stop_reason="end_turn", parsed_output=story.Review(errors=reviews.pop(0) if reviews else []))
        x = next(it)
        if isinstance(x, Exception):
            raise x
        return NS(stop_reason="end_turn", parsed_output=x)
    return NS(beta=NS(messages=NS(parse=parse))), seen


def test_rejected_draft_goes_back_with_reasons_then_falls_back():
    f = sheet.daily_facts(RAW, "2026-12-23")
    good, bad = story.template(f), story.template(f).model_copy(update={"total_line": "Down $9.99."})
    c, seen = client(bad, good)
    assert story.write(f, c) == (good, True) and "9.99" in seen[1]["messages"][0]["content"]
    c, seen = client(good, good, reviews=[["BBB was a win, not a loss"], []])
    assert story.write(f, c) == (good, True) and "BBB was a win" in seen[2]["messages"][0]["content"]
    assert story.write(f, client(*[good] * 5, reviews=[["x"]] * 5)[0])[1] is False
    assert story.write(f, client(*[bad] * 5)[0])[1] is False
    assert story.write(f, client(RuntimeError("down"))[0])[1] is False


# ---- approval and posting, with a pretend Instagram and Telegram ----
def test_both_login_types_and_wrong_account(monkeypatch):
    seen = []

    def fake(what, method, url, **kw):
        seen.append(url)
        return {"user_id": "7", "username": "bot"} if "instagram.com" in url else {"data": [{"id": "8", "username": "Bot"}, {"id": "9", "username": "other"}]}
    monkeypatch.setattr(instagram, "call", fake)
    monkeypatch.setenv("HANDLE", "@bot")
    assert instagram.user_id("IGAA") == "7" and instagram.user_id("EAAG") == "8"
    assert seen == ["https://graph.instagram.com/me", "https://graph.facebook.com/me/assigned_instagram_accounts"]
    monkeypatch.setenv("HANDLE", "@nobody")
    with pytest.raises(ApiError):
        instagram.user_id("EAAG")


class World:
    def __init__(self, mp, tmp):
        self.sent, self.published, self.codes, self.tap = [], [], [], []
        self.fail_publish, self.up, self.label = False, True, True
        mp.setattr("paperbot.state.SITE", tmp)
        mp.setattr(app, "SITE", tmp)
        for k, v in {"INSTAGRAM_TOKEN": "IGsecret", "TELEGRAM_CHAT_ID": "1", "TELEGRAM_BOT_TOKEN": "t", "PAGES_URL": "https://x.io/r", "AUTO_POST": "false"}.items():
            mp.setenv(k, v)
        mp.setattr(telegram, "say", self.sent.append)
        mp.setattr(telegram, "taps", lambda o: (self.tap, o + len(self.tap)))
        mp.setattr(instagram, "refresh", lambda t: "fresh")
        mp.setattr(instagram, "user_id", lambda t: "u")
        mp.setattr(instagram, "create", lambda t, u, url, c, cover=0: self.published.append(("create", t, url)) or "c1")
        mp.setattr(instagram, "wait_ready", lambda t, c: self.codes.pop(0) if self.codes else "FINISHED")
        mp.setattr(app, "online", lambda url: self.up)
        mp.setattr(instagram, "labelled", lambda t, m: self.label)
        mp.setattr(instagram, "link", lambda t, m: "https://ig/p")
        mp.setattr(instagram, "publish", self._publish)
        self.tmp = tmp

    def _publish(self, t, u, c):
        self.published.append(("publish", c))
        if self.fail_publish:
            raise ApiError("Instagram publish", None, "Timeout")
        return "m"

    def add(self, status="waiting", age=0, vid="d"):
        s = State()
        (self.tmp / "v.mp4").write_text("x")
        s.videos[vid] = {"status": status, "file": "v.mp4", "caption": "c", "made": time.time() - age * 86400}
        s.save()


@pytest.fixture
def world(monkeypatch, tmp_path):
    return World(monkeypatch, tmp_path)


def n(world, what):
    return sum(p[0] == what for p in world.published)


def test_nothing_is_posted_without_a_tap(world):
    world.add()
    app.post()
    assert world.published == [] and State().videos["d"]["status"] == "waiting"


def test_tap_posts_once(world):
    world.add()
    world.tap = [("post", "d"), ("post", "d")]
    app.post()
    app.post()
    assert n(world, "publish") == 1 and State().videos["d"]["status"] == "posted"
    assert world.published[0] == ("create", "fresh", "https://x.io/r/v.mp4")


def test_skip_wins_and_expiry_blocks(world):
    world.add()
    world.tap = [("skip", "d")]
    app.post()
    world.tap = [("post", "d")]
    app.post()
    assert world.published == []
    world.add(age=4)
    world.tap = []
    app.post()
    world.tap = [("post", "d")]
    app.post()
    assert world.published == [] and not (world.tmp / "v.mp4").exists()


def test_lost_answer_never_posts_twice(world):
    world.add("approved")
    world.fail_publish = True
    app.post()
    assert State().videos["d"]["status"] == "approved"
    world.codes = ["PUBLISHED"]
    app.post()
    assert n(world, "publish") == 1 and n(world, "create") == 1 and State().videos["d"]["status"] == "posted"


def test_gives_up_and_says_so(world):
    world.add("approved")
    world.codes = ["ERROR"] * 9
    for _ in range(6):
        app.post()
    assert State().videos["d"]["status"] == "failed" and len(world.sent) == 1 and n(world, "publish") == 0


def test_token_is_encrypted_and_new_secret_wins(world, monkeypatch):
    s = State()
    s.keep_token("fresh-token")
    s.save()
    assert "fresh-token" not in (world.tmp / "state.json").read_text() and State().token() == "fresh-token"
    monkeypatch.setenv("INSTAGRAM_TOKEN", "new")
    assert State().token() == "new"


def test_only_the_owner_can_approve(monkeypatch):
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    ups = [{"update_id": 5, "callback_query": {"from": {"id": 2}, "data": "post:d"}},
           {"update_id": 6, "callback_query": {"from": {"id": 1}, "data": "skip:e"}}]
    monkeypatch.setattr(telegram, "_api", lambda m, **k: {"result": ups})
    assert telegram.taps(0) == ([("skip", "e")], 7)


def test_errors_hide_tokens(monkeypatch):
    import requests

    from paperbot import net

    def boom(*a, **k):
        raise requests.ConnectionError("https://api/botSECRET/x")
    monkeypatch.setattr(requests, "request", boom)
    with pytest.raises(ApiError) as e:
        net.call("Telegram", "POST", "https://api/botSECRET/x")
    assert "SECRET" not in str(e.value)


def setup_make(monkeypatch, hold=()):
    seen = []
    monkeypatch.setattr(sheet, "load", lambda: RAW)
    monkeypatch.setattr(app, "produce", lambda f, out, opener, earlier, opening="": (open(out, "w").close(), (story.template(f), True, list(hold), 2000))[1])
    monkeypatch.setattr(telegram, "send_video", lambda p, v, c, buttons: seen.append((v, buttons, c)))
    return seen


def test_auto_posting_is_the_default_and_reads_no_taps(world, monkeypatch):
    seen = setup_make(monkeypatch)
    monkeypatch.setenv("AUTO_POST", "")
    monkeypatch.setattr(telegram, "taps", lambda o: pytest.fail("must not read a shared bot"))
    app.make("daily", "2026-12-23", None)
    app.post()
    app.post()
    assert n(world, "publish") == 1 and seen[0][:2] == ("2026-12-23", False)
    app.make("daily", "2026-12-23", None)      # asking again never posts a second copy
    app.post()
    assert n(world, "publish") == 1 and len(seen) == 1


def test_approval_mode_still_works(world, monkeypatch):
    seen = setup_make(monkeypatch)
    app.make("daily", "2026-12-23", None)
    app.post()
    assert seen[0][1] is True and world.published == []


def test_failed_check_holds_the_video_and_says_why(world, monkeypatch):
    seen = setup_make(monkeypatch, hold=["numbers do not match"])
    monkeypatch.setenv("AUTO_POST", "true")
    app.make("daily", "2026-12-23", None)
    app.post()
    assert world.published == [] and "Held back" in seen[0][2] and "numbers do not match" in seen[0][2]


def test_hold_reasons(monkeypatch):
    f = sheet.daily_facts(RAW, "2026-12-23")
    s = story.template(f)
    monkeypatch.delenv("BANNED_WORDS", raising=False)
    assert "BANNED_WORDS" in story.reasons_to_hold(s, f)[0]
    monkeypatch.setenv("BANNED_WORDS", "acme")
    assert story.reasons_to_hold(s, f) == []
    assert "other way" in " ".join(story.reasons_to_hold(s.model_copy(update={"total_line": "Up $2.50 today."}), f))


def test_waits_for_the_video_address_and_reports_missing_label(world):
    world.add("approved")
    world.up = False
    app.post()
    assert world.published == [] and "tries" not in State().videos["d"]
    world.up, world.label = True, False
    app.post()
    assert n(world, "publish") == 1 and "AI label" in world.sent[-1]


def test_check_names_every_missing_key(monkeypatch, capsys):
    for k in ("SHEET_ID", "BANNED_WORDS", "ANTHROPIC_API_KEY", "TELEGRAM_BOT_TOKEN", "INSTAGRAM_TOKEN", "GITHUB_STEP_SUMMARY"):
        monkeypatch.delenv(k, raising=False)
    assert app.check() is False and capsys.readouterr().out.count("MISSING") == 5


def test_market_calendar():
    from datetime import date
    closed = ["2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05",
              "2027-09-06", "2027-11-25", "2027-12-24", "2027-01-02"]
    assert not any(market.is_open(date.fromisoformat(d)) for d in closed)
    assert all(market.is_open(date.fromisoformat(d)) for d in ("2026-12-24", "2026-12-28", "2027-07-02", "2027-12-31", "2028-01-03"))
    assert [market.day_number(date(2026, 12, d)) for d in (14, 18, 21, 24, 28)] == [1, 5, 6, 9, 10]


def test_openings_show_day_and_week():
    def when(f, s):
        return board.build(f, s)["scenes"][0]["when"]
    d = sheet.daily_facts(RAW, "2026-12-23")
    assert when(d, story.template(d)) == "DAY 8 (23.12.26)"
    raw = {**RAW, "blog": RAW["blog"] + [{"Date": "2026-12-25", "Daily Blog": "x"}, {"Date": "2026-12-13", "Daily Blog": "x"}]}
    assert sheet.daily_facts(raw, "2026-12-25") is None and sheet.daily_facts(raw, "2026-12-13") is None


def test_pots_match_the_results_and_the_reset():
    done = [{"version": "C", "pnl": -7.5, "exited": "2026-12-16 17:00"}, {"version": "C", "pnl": 20.0, "exited": "2026-12-28 17:00"}]
    assert sheet.pots_at(done, "2026-12-24") == {"A": 1000.0, "B": 1000.0, "C": 992.5}
    assert sheet.pots_at(done, "2026-12-28") == {"A": 10000.0, "B": 10000.0, "C": 10020.0}


def test_a_posted_video_loses_its_file_but_keeps_its_caption(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "SITE", tmp_path)
    (tmp_path / "a.mp4").write_bytes(b"x")
    (tmp_path / "b.mp4").write_bytes(b"x")
    st = app.State()
    st.videos.update(a={"status": "posted", "file": "a.mp4", "caption": "c", "made": 1.0},
                     b={"status": "approved", "file": "b.mp4", "caption": "d", "made": 1.0})
    app._tidy(st)
    assert st.videos["a"] == {"status": "posted", "caption": "c", "made": 1.0}
    assert (tmp_path / "b.mp4").exists() and not (tmp_path / "a.mp4").exists()


def test_openings_take_turns_per_series():
    st = app.State()
    seen = []
    for i in range(6):
        seen.append(app.next_opening(st, "daily"))
        st.videos[str(i)] = {"status": "posted", "made": i, "traits": {"kind": "daily", "opening": seen[-1]}}
    assert sorted(seen) == sorted(list(story.OPENINGS) * 2)
    assert app.next_opening(st, "weekly") == ""


def test_videos_keep_a_gap_however_often_the_job_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "SITE", tmp_path)
    monkeypatch.setattr("paperbot.state.SITE", tmp_path)
    monkeypatch.setenv("INSTAGRAM_TOKEN", "t")
    monkeypatch.setattr(instagram, "refreshable", lambda t: False)
    sent = []
    monkeypatch.setattr(app, "_publish", lambda st, vid, v: sent.append(vid))
    st = app.State()
    now = app.time.time()
    st.videos.update(a={"status": "posted", "made": now - 99, "posted_at": now - 300}, b={"status": "approved", "made": now})
    st.save()
    app.post()
    assert sent == []
    monkeypatch.setattr(app, "_may_post", lambda st, vid: vid != "a")
    st.videos["a"]["posted_at"] = now - 3600
    st.save()
    app.post()
    assert sent == ["b"]


def test_one_video_a_day():
    st = app.State()
    now = app.time.time()
    st.videos["a"] = {"status": "posted", "posted_at": now - 60}
    assert not app._may_post(st, "b") and app._may_post(st, "update-2026-12-30")
    st.videos["a"]["posted_at"] = now - 25 * 3600
    assert app._may_post(st, "b")


def month_raw():
    spend = lambda d, total, a, b: {"Day (UTC)": d, "Total $": total, "Haiku $": a, "Sonnet $": b, "Opus $": "$0.000", "Other $": "$0.000",
                                    "Haiku calls (screening)": "100", "Sonnet calls (deep analysis)": "10"}
    return {**RAW, "spend": [spend("2026-12-22", "$1.004", "$0.334", "$0.670"), spend("2026-12-23", "$0.504", "$0.334", "$0.170")]}


def test_monthly_overview_adds_up_and_passes_its_own_checks(monkeypatch):
    f = sheet.monthly_facts(month_raw(), "2026-12-31")
    assert f["id"] == "month-2026-12" and f["month_number"] == 1 and f["earlier_months"] == []
    assert f["ai_spend_usd"] == 1.51 and round(sum(f["ai_spend_parts_usd"].values()), 2) == 1.51
    assert any("no earlier month" in n for n in f["notes"]) and any("reset" in n for n in f["notes"])
    assert {e["area"] for e in f["evolution"]} == {"models", "news", "budget", "rules", "social"}
    s = story.template(f)
    assert story.problems(s, f) == []
    b = board.build(f, s)
    assert b["scenes"][0]["when"] == "MONTH 1 (14.12.26-31.12.26)"
    assert [x["type"] for x in b["scenes"]][-1] == "out" and "m_evolve" in [x["type"] for x in b["scenes"]]
    assert "AI cost" in " ".join(story.problems(s.model_copy(update={"spend_lines": ["It was cheap."]}), f))


def test_monthly_overview_waits_for_the_last_day_and_runs_only_at_the_end(monkeypatch):
    raw = month_raw()
    assert sheet.monthly_facts(raw, "2026-12-31", wait_for_blog=True) is None  # an open day without its blog post yet
    for day, made in (("2026-12-30", False), ("2027-01-01", True), ("2027-01-04", False)):
        monkeypatch.setattr(app, "today", lambda d=day: date.fromisoformat(d))
        assert bool(app.find_facts("monthly", None, raw)) is made


def test_january_is_compared_with_december():
    raw = month_raw()
    raw["blog"] = raw["blog"] + [{"Date": "2027-01-29", "Daily Blog": "A quiet day."}]
    f = sheet.monthly_facts(raw, "2027-01-31")
    assert [m["month"] for m in f["earlier_months"]] == ["December 2026"] and f["ai_spend_usd"] is None
    assert f["result"]["trades"] == 0 and story.problems(story.template(f), f) == []
    assert board.build(f, story.template(f))


def log_row(**kw):
    return {**{"Seen (local)": "2026-12-23 16:12", "Ticker": "AAA", "Headline": "Alpha wins", "Category": "Product", "Price at news": "10.00",
               "AI direction": "none", "AI confidence": "35", "Expected move %": "+0.30", "AI rationale": "Priced in.", "Screen reason": "Minor.",
               "Trades": "", "Move after 1h % (AI direction)": "+5.56"}, **kw}


def big_story():
    return story.BigStory(
        company="Alpha", hook_lines=["Can an AI read the news and miss the point?"], hook_sign=["MISSED", "IT?"], hook_mood="worried",
        clipping_top="ALPHA WINS", clipping_bottom="A CONTRACT", news_lines=["Alpha won a contract."], thought_lines=["The AI was 35% sure.", "It called the news priced in."],
        thought_sign=["PRICED IN"], action_line="All 3 robots passed.", paper_line="It is paper money for now, until the AI proves itself.", move_line="1 hour later, the stock was up 5.56%.",
        lesson_lines=["Reading a headline is not the same as knowing what people do with it."], lesson_sign=["READING", "ISN'T KNOWING"],
        caption="An AI trading bot passed on this one.", hashtags=["AItrading"])


def test_big_story_needs_a_big_move_in_market_hours():
    f = sheet.story_facts([log_row(), log_row(**{"Move after 1h % (AI direction)": "+6.00", "AI direction": "short", "Trades": "C-9"})], "2026-12-23")
    assert f["story"]["move_pct"] == -6.0 and f["story"]["robots_that_sold_short"] == ["Hunter"]
    assert not sheet.story_facts([log_row(**{"Move after 1h % (AI direction)": "+4.90"})], "2026-12-23")
    assert not sheet.story_facts([log_row(**{"Seen (local)": "2026-12-23 21:30"})], "2026-12-23")  # the hour ends after the close
    assert not sheet.story_facts([log_row()], "2026-12-25") and not sheet.story_facts([], "2026-12-23")


def test_big_story_checks_and_scenes():
    f, s = sheet.story_facts([log_row()], "2026-12-23"), big_story()
    assert story.problems(s, f) == []
    assert "other way" in " ".join(story.problems(s.model_copy(update={"move_line": "It went down 5.56%."}), f))
    assert [x["type"] for x in board.build(f, s)["scenes"]] == ["hook", "t_news", "t_thought", "s_action", "s_move", "lesson", "lesson", "out"]


def test_missing_videos_are_noticed_but_not_forever(monkeypatch):
    st = app.State()
    monkeypatch.setattr(app, "plan", lambda st, raw: ["event", "duel", "story"])
    monkeypatch.setattr(app, "find_facts", lambda kind, day, raw, seen: {"id": kind} if kind != "event" else None)
    assert app.due(st, {}) == ["duel"] and app.due(st, {}) == []      # being made right now
    for _ in range(4):
        st.d["asked"]["duel"]["at"] = 0
        app.due(st, {})
    assert st.d["asked"]["duel"]["n"] == 5 and app.due(st, {}) == ["story"]   # gives up on the first and takes the next


def test_signs_get_their_apostrophe_back():
    f, s = sheet.story_facts([log_row()], "2026-12-23"), big_story().model_copy(update={"lesson_sign": ["ROUTINE ISNT", "IMPORTANT"]})
    assert board.build(f, s)["scenes"][5]["sign"] == ["ROUTINE ISN'T", "IMPORTANT"]


def test_no_short_selling_before_it_is_live(monkeypatch):
    f, s = sheet.story_facts([log_row()], "2026-12-23"), big_story()
    for x in ("Soon the robots can sell short.", "They will bet on falling prices, so shorting it is.", "It bet against Alpha."):
        assert "leave out short selling" in " ".join(story.problems(s.model_copy(update={"caption": x}), f))
    for x in ("A short video about a short trading week.", "In short, nobody bought."):
        assert story.problems(s.model_copy(update={"caption": x}), f) == []
    assert "could only buy" in sheet.short_selling(f)
    monkeypatch.setattr(sheet, "SHORTS_SINCE", "2026-12-23")
    assert story.problems(s.model_copy(update={"caption": "Now they can sell short."}), f) == []
    assert "Do not mention" in sheet.short_selling({**f, "date": "2026-12-22"})
    assert "bet that the price falls" in sheet.short_selling(f)


def test_a_short_trade_looks_like_one():
    f = sheet.story_facts([log_row(**{"Move after 1h % (AI direction)": "+6.00", "AI direction": "short", "Trades": "C-9"})], "2026-12-23")
    assert f["story"]["robots_that_sold_short"] == ["Hunter"] and not f["story"]["robots_that_bought"]
    assert board.build(f, big_story())["scenes"][3]["did"] == ["PASSED", "PASSED", "SHORTED"]
    assert sheet.can_short({"date": "2026-12-23", "trades": [{"side": "short"}]})


def test_sunday_video_gets_every_change_of_its_week(monkeypatch):
    week = {"id": "week-2026-12-28", "monday": "2026-12-28", "date": "2026-12-31", "changes": []}
    monkeypatch.setattr(sheet, "_week", lambda raw, day: dict(week))
    monkeypatch.setattr(sheet, "CHANGES", {"2026-12-26": ["old"], "2026-12-28": ["shorts"], "2027-01-02": ["new feed"], "2027-01-03": ["next"]})
    monkeypatch.setattr(sheet, "EVOLUTION", {"2026-12-27": [{"area": "social", "text": "Big story."}]})
    f = sheet.changes_facts({}, "2027-01-03")
    assert [c["date"] for c in f["changes"]] == ["2026-12-28", "2027-01-02"]
    assert f["project_changes"] == [{"date": "2026-12-27", "area": "social", "text": "Big story."}]


def test_story_of_the_day_leads_the_daily_video_and_nothing_else(monkeypatch):
    day = "2026-12-23"
    monkeypatch.setattr(sheet, "DAY_NOTES", {day: {"facts": ["The feed went silent."], "ending": ["Would you?", "Follow."], "ending_sign": ["WOULD", "YOU?"]}})
    monkeypatch.setattr(board, "DAY_NOTES", sheet.DAY_NOTES)
    raw = {"blog": [{"Date": day, "Daily Blog": "Quiet."}], "trades": [], "equity": []}
    f = sheet.daily_facts(raw, day)
    s = story.template({k: v for k, v in f.items() if k != "story_of_the_day"})
    assert "moments needs 2 to 2 entries" in story.problems(s, f)
    m = story.Moment(title="Silence", problem="The news stopped.", sign=["NO NEWS"], what="We asked again.", why="It said yes.")
    s = s.model_copy(update={"moments": [m, m]})
    assert not [x for x in story.problems(s, f) if "moment" in x] and "The news stopped." in story.spoken_lines(s)
    assert [x["type"] for x in board.build(f, s)["scenes"]][:4] == ["hook", "w_change", "w_change", "funnel"]
    assert board.build(f, s)["scenes"][-1]["ask"] == ["WOULD", "YOU?"]
    with pytest.raises(RuntimeError):  # better late than without the story
        monkeypatch.setattr(story, "ask_claude", lambda *a: None)
        story.write(f)
