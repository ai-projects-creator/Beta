import json
from datetime import date
from types import SimpleNamespace as NS

import pytest

from paperbot import blog, picture, sheet, site
from paperbot import state as st

from .test_paperbot import row

LOG = "Title\nAbout 1,900 headlines came through, 1,448 while the market was closed. Down $0.70 today. AI spend $9.99."
PIC = {"background": "blue", "mood": "happy", "arms": "up", "robot_x": 330, "robot_size": 1, "hat": False, "extra_shapes": [],
       "props": [{"name": "clock", "x": 800, "y": 300, "size": 1, "tilt": 0}], "alt": "A robot and a clock."}
WORDS = "Hunter read the news and then it did a thing that nobody had asked for. " * 8


def draft(**k):
    d = {"title": "A robot walks into a market and buys", "standfirst": "It did not go as planned, again.", "short": ["One.", "Two.", "Three."],
         "opening": WORDS, "sections": [{"heading": "What happened", "text": f"{WORDS}\n\n[[trades]]\n\n• **1,448** of them came late\n• The rest"},
                                        {"heading": "And now", "text": WORDS}],
         "takeaway": "A robot is only as wise as its rules.", "summary": "Our AI trading bot made two paper trades and lost a little money on them.",
         "funnel": [{"label": "Came late", "count": 1448}], "picture": PIC}
    return blog.Draft(**{**d, **k})


def raw():
    t = [row("C-1", "AAA", "2026-12-23", "$1.55"), row("C-2", "BBB", "2026-12-23", "-$2.25"),
         {**row("B-1", "CCC", "2026-12-23", ""), "Version": "B", "Status": "open", "Exited": "", "Exit": "", "Exit reason": ""}]
    return {"blog": [{"Date": "2026-12-23", "Daily Blog": LOG}], "trades": [{**x, "Link": "https://news.example/a?b=1&c=2"} for x in t], "equity": [],
            "spend": [{"Day (UTC)": "2026-12-23", "Total $": "$0.830"}], "news": []}


class Claude:
    """Answers with the given drafts and reviews, one after the other."""
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []
        self.beta = NS(messages=NS(parse=self.parse))

    def parse(self, **k):
        self.asked.append(k["messages"][0]["content"])
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return NS(parsed_output=a, stop_reason="end_turn", usage=NS(input_tokens=1, output_tokens=1))


@pytest.fixture
def web(tmp_path, monkeypatch):
    for m in (blog, site, st):
        monkeypatch.setattr(m, "SITE", tmp_path)
    monkeypatch.setenv("BANNED_WORDS", "Secretname, Acme")
    monkeypatch.setattr(sheet, "load", raw)
    monkeypatch.setattr(sheet, "fetch", lambda tab: raw()["spend"])
    monkeypatch.setattr(blog, "_tell", lambda text: None)
    monkeypatch.setattr(blog, "first_posts", dict)
    (tmp_path / "state.json").write_text('{"videos": {}}')
    return tmp_path


def test_facts_use_market_time_and_the_right_spend():
    f = blog.facts(raw(), "2026-12-23", LOG)
    assert [t["entered"] for t in f["trades"]] == ["12:00"] * 3 and f["ai_spend_usd"] == .83
    assert f["today"]["pnl"] == -.7 and "pnl" not in f["trades"][-1]   # one is still open


def test_draft_checks():
    f = blog.facts(raw(), "2026-12-23", LOG)
    assert blog.problems(draft(), LOG, f) == []
    assert any("777" in x for x in blog.problems(draft(takeaway="It lost $777 on a single trade."), LOG, f))
    assert any("tables" in x for x in blog.problems(draft(opening=WORDS + "[[trades]]"), LOG, f))
    assert any("funnel" in x for x in blog.problems(draft(funnel=[{"label": "x", "count": 5}]), LOG, f))
    assert any("em dash" in x for x in blog.problems(draft(standfirst="It went wrong \u2014 as always, really."), LOG, f))


def test_private_things_stop_a_post(web, capsys):
    ok = blog.build(draft().model_dump(), blog.facts(raw(), "2026-12-23", LOG), "daily")
    assert blog.unsafe(ok) == []
    for bad in ("Ask secretname about it", "Mail me at a.b@c.com", "The server is 10.1.2.3"):
        why = blog.unsafe({**ok, "standfirst": bad})
        assert why and "secretname" not in " ".join(why).lower()


def test_publishes_reviewed_story(web):
    c = Claude(draft(), blog.Review(problems=["It sounds like advice"]), draft(), blog.Review(problems=[]))
    blog.publish(c)
    html = (web / "posts/2026-12-23/index.html").read_text()
    assert "sounds like advice" in c.asked[2] and "Day 8" in html and "[[" not in html and "Still open" in html
    assert "<strong>1,448</strong>" in html and "a?b=1&amp;c=2" in html
    assert "instagram.com/embed" not in html and "<iframe" not in html
    before = {p: p.read_bytes() for p in web.rglob("*") if p.is_file()}
    blog.publish(Claude())      # nothing new: no call to Claude, and not a byte changes, so nothing is pushed
    assert before == {p: p.read_bytes() for p in web.rglob("*") if p.is_file()}


def test_outage_waits_then_only_numbers(web):
    for i in range(blog.MAX_RUNS):
        assert not (web / "data/2026-12-23.json").exists()
        blog.publish(Claude(RuntimeError("down")))
    p = json.loads((web / "data/2026-12-23.json").read_text())
    assert p["made"] == "numbers only" and "down $0.70" in p["summary"]


def test_never_runs_on_an_unloaded_site(web):
    (web / "state.json").unlink()
    with pytest.raises(RuntimeError):
        blog.publish(Claude())
    assert not list(web.iterdir())


def test_videos_load_only_on_tap(web):
    (web / "state.json").write_text(json.dumps({"videos": {"2026-12-23": {"status": "posted", "caption": "Hook  one\n\nmore", "made": 1},
                                                           "2026-12-23-trade": {"status": "approved", "caption": "Other", "made": 2}}}))
    notes = {}
    blog.add_videos(notes, [{"caption": "Hook one\nmore", "permalink": "https://www.instagram.com/reel/AbC_1/"}, {"caption": "Other", "permalink": "https://evil.example/"}])
    assert notes["videos"] == {"2026-12-23": {"link": "https://www.instagram.com/reel/AbC_1/", "text": "Hook  one"}}
    f = blog.facts(raw(), "2026-12-23", LOG)
    site.draw([blog.build(draft().model_dump(), f, "daily")], notes["videos"], date(2026, 12, 26))
    html = (web / "posts/2026-12-23/index.html").read_text()
    assert 'data-video="https://www.instagram.com/reel/AbC_1/"' in html and "<iframe" not in html
    assert (web / "weeks/2026-12-21/index.html").exists()
    assert (web / "about" / "index.html").read_text().count(f'href="mailto:{site.EMAIL}"') == 2


def test_first_posts_are_complete(monkeypatch):
    monkeypatch.setenv("BANNED_WORDS", "Secretname")
    posts = blog.first_posts()
    assert len(posts) == 22
    for day, s in posts.items():
        p = blog.build(s, {**blog.facts({"trades": [], "blog": []}, day[:10], ""), "trades": []}, "first")
        assert all(len({len(r) for r in b["rows"]}) == 1 for x in p["sections"] for b in x["blocks"] if "rows" in b), day
        assert blog.unsafe(p) == [] and len(p["short"]) == 3 and len(p["takeaway"]) <= 125 and len(p["summary"]) <= 165
        assert picture.problems(picture.Picture(**p["picture"])) == []


def test_guides_are_pinned_with_their_videos(web, monkeypatch):
    monkeypatch.setenv("BANNED_WORDS", "Secretname")
    g, notes = blog.guides(), {}
    assert len(g) == 4 and all(len(x["short"]) == 3 and len(x["title"]) < 100 and 40 < len(x["summary"]) < 166 for x in g)
    assert not [p for x in g for p in picture.problems(picture.Picture(**x["picture"]))]
    text = json.dumps(g, ensure_ascii=False)
    assert "\u2014" not in text and all(len({len(r) for r in b["rows"]}) == 1 for x in g for s in x["sections"] for b in s["blocks"] if "rows" in b)
    blog.add_videos(notes, [{"caption": "What happens between a breaking headline and a trade?\n\nMore", "permalink": "https://www.instagram.com/reel/AbC_2/"}])
    assert notes["videos"] == {"decision": {"link": "https://www.instagram.com/reel/AbC_2/", "text": ""}}
    site.draw([blog.build(draft().model_dump(), blog.facts(raw(), "2026-12-23", LOG), "daily")], notes["videos"], date(2026, 12, 26), g)
    front = (web / "index.html").read_text()
    for x in g:
        page = (web / "start" / x["slug"] / "index.html").read_text()
        assert f'href="start/{x["slug"]}/"' in front and x["slug"] in (web / "sitemap.xml").read_text()
        assert ("reel/AbC_2" in page) == (x["video"] == "decision")
    assert "start/what-is-project-beta/" in (web / "posts" / "2026-12-23" / "index.html").read_text()


def test_new_team_open_positions_and_comparison(web, monkeypatch):
    monkeypatch.setenv("PAGES_URL", "https://x.example/Beta")
    r, day = raw(), "2026-12-31"
    new = {**row("C-9", "NEW", "2026-12-30", "$4.00"), "Exited": f"{day} 18:38", "Target": "", "Measured chance": "0.785"}
    still = {**row("A-9", "MID", "2026-12-30", ""), "Version": "A", "Status": "open", "Exited": "", "Exit": "", "Exit reason": "", "Target": "", "Price now": "9.5", "Unrealised P&L $": "-$3.10"}
    r["trades"] += [new, still]
    r["blog"] += [{"Date": day, "Daily Blog": LOG}]
    f = blog.facts(r, day, "")
    assert [(x["robot"], x["since_start"]["trades"]) for x in f["robots"]] == [("Middleweight", 0), ("Lightweight", 0), ("Hunter", 1)]
    assert f["still_open"][0]["robot"] == "Middleweight" and f["still_open"][0]["trading_day_number"] == 2 and f["since_start"]["trades"] == 3
    r["benchmarks"] = [{"Date": "2026-12-29", "SPY close": "100", "NVDA close": "200"}, {"Date": day, "SPY close": "101", "NVDA close": "190"}]
    p, notes = blog.build(draft().model_dump(), f, "daily"), {}
    blog.add_versus(r, notes, [p], date(2027, 1, 2))
    site.draw([p], {}, date(2027, 1, 2), compared=notes["versus"])
    page, week, front = ((web / x).read_text() for x in (f"posts/{day}/index.html", "weeks/2026-12-28/index.html", "index.html"))
    assert "Still open, in paper money" in page and "opened on 30 December" in page and "since 30 December" in page and "\u2212$3.10" in page
    assert "What if you had just waited?" in week and "+1.00%" in week and "\u22125.00%" in week and "Middleweight" in week
    assert "1 more is still open" in front
    assert f["trades"][0]["chance_over_5_days_pct"] == 78.5 and "over 5 trading days: 78.5%" in page
    blog.add_versus({**r, "benchmarks": []}, notes, [p], date(2027, 1, 2))
    assert notes["versus"]["2026-12-28"]["since_start_pct"]["S&P 500"] == 1.0   # kept


def test_links_in_a_story_stay_with_us():
    assert site.rich(f"[a]({site.TIKTOK})") == f'<a href="{site.TIKTOK}" rel="noopener">a</a>' and "<a" not in site.rich("[a](https://evil.example/)")


def test_steady_counts_days_and_the_biggest_drop():
    day = lambda x, **k: {"date": "2026-12-23", "open": True, "today": {"pnl": x}, **k}
    out = site.steady([day(5), day(-3), day(-4), day(0), day(2), day(-99, key="extra"), day(-99, open=False)])
    assert "2 days up, 2 days down" in out and "1 day without a result" in out and "about $7<" in out
    assert site.steady([]) == "" and "drop" not in site.steady([day(1)])


def test_paper_money_is_for_now():
    f = blog.facts(raw(), "2026-12-23", LOG)
    said = lambda t: [p for p in blog.problems(draft(standfirst=t), LOG, f) if "for now" in p]
    assert said("Two trades in paper money, and both of them lost.")
    assert not said("Paper money for now, until the robots have proved that they can do this.")


def test_month_page_from_the_last_day_on(web, monkeypatch):
    monkeypatch.setenv("BANNED_WORDS", "Secretname")
    monkeypatch.setenv("PAGES_URL", "https://x.example/Beta")
    from paperbot import __main__ as app
    monkeypatch.setattr(app, "SITE", web)
    (web / "data").mkdir()
    blog.add_months(raw(), date(2026, 12, 30))
    assert not list((web / "data").glob("month-*"))
    blog.add_months(raw(), date(2026, 12, 31))
    stored = web / "data" / "month-2026-12.json"
    m = json.loads(stored.read_text())
    assert "blogs" not in m and LOG[:30] not in stored.read_text() and m["ai_spend_usd"] == .83
    blog.add_months({**raw(), "spend": []}, date(2027, 1, 2))   # the costs can't be read: keep the stored ones
    assert json.loads(stored.read_text()) == m
    earlier = {k: m[k] for k in ("month", "result", "ai_spend_usd")}
    posts = [blog.build(draft().model_dump(), blog.facts(raw(), "2026-12-23", LOG), "daily")]
    video = {"month-2026-12": {"link": "https://www.instagram.com/reel/AbC_3/", "text": "A month"}}
    site.draw(posts, video, date(2026, 12, 31), [], [{**m, "earlier_months": [earlier]}])
    page = (web / "months" / "2026-12" / "index.html").read_text()
    assert all(x in page for x in ("December 2026: 2 trades", "$0.83", "reel/AbC_3", "Compared with earlier months", "posts/2026-12-23/"))
    assert 'href="months/2026-12/"' in (web / "index.html").read_text()
    story = blog.month_story("2026-12")
    assert story and blog.month_story("2027-01") is None
    site.draw(posts, video, date(2026, 12, 31), [], [{**m, "story": story}])
    page = (web / "months" / "2026-12" / "index.html").read_text()
    assert all(x in page for x in (f"December 2026: {story['title']}", "reel/AbC_3", "What to expect in January", "Robot by robot", "$0.83"))
    assert "/Beta/months/2026-12/" in app.with_blog("Hook\n\nRest", "month-2026-12")


def test_a_story_kept_as_a_file_replaces_the_automatic_one_once(web, monkeypatch):
    d = draft(title="Written by hand, and better for it").model_dump()
    blog.add_posts(raw(), {}, Claude(draft(), blog.Review(problems=[])))
    assert blog.stored()[0]["made"] == "daily"
    monkeypatch.setattr(blog, "first_posts", lambda: {"2026-12-23": {**d, "written": "2026-12-24"}})
    blog.add_posts(raw(), {}, Claude())
    p = blog.stored()[0]
    assert p["title"] == d["title"] and p["written"] == "2026-12-24"
    blog.add_posts({**raw(), "trades": []}, {}, Claude())   # stays as it is from then on
    assert blog.stored()[0] == p


def test_an_extra_story_need_not_wait_for_the_log(web, monkeypatch):
    extra = {**draft(title="An extra story at noon").model_dump(), "label": "What comes next"}
    monkeypatch.setattr(blog, "first_posts", lambda: {"2026-12-24-early": extra, "2999-01-01-future": extra})
    blog.add_posts(raw(), {}, Claude(draft(), blog.Review(problems=[])))
    posts = blog.stored()
    assert [site.address(p) for p in posts] == ["2026-12-23", "2026-12-24-early"]
    posts[1]["since_start"] = {**posts[1]["since_start"], "trades": 777}
    site.draw(posts, {}, date(2026, 12, 26))
    html = (web / "index.html").read_text()
    assert 'class="lead" href="posts/2026-12-24-early/"' in html and "777" not in html   # the score comes from the last daily story


def test_extra_stories_keep_their_order_and_follow_their_file(web, monkeypatch):
    first = {"2026-12-23-a-second": {**draft(title="The second story of the day").model_dump(), "nr": 2}, "2026-12-23-b-first": draft(title="The first story of the day").model_dump()}
    monkeypatch.setattr(blog, "first_posts", lambda: first)
    blog.add_posts(raw(), {}, Claude(draft(), blog.Review(problems=[])))
    assert [site.address(p) for p in blog.stored()] == ["2026-12-23", "2026-12-23-b-first", "2026-12-23-a-second"]
    first["2026-12-23-b-first"] = {**first["2026-12-23-b-first"], "updated": "later", "opening": "A correction."}
    blog.add_posts(raw(), {}, Claude(draft(), blog.Review(problems=[])))
    assert "A correction." in json.dumps(blog.stored()[1])


def test_an_extra_story_stands_next_to_the_one_of_the_day(web, monkeypatch):
    monkeypatch.setenv("PAGES_URL", "https://x.example/Beta")
    from paperbot import __main__ as app
    monkeypatch.setattr(app, "SITE", web)
    extra = {**draft(title="Why we changed the robots at last").model_dump(), "label": "What we changed", "video": "update-2026-12-23",
             "sources": [["A study & more", "https://study.example/a"], ["Not a link", "javascript:x"]]}
    monkeypatch.setattr(blog, "first_posts", lambda: {"2026-12-23-why": extra})
    blog.add_posts(raw(), {}, Claude(draft(), blog.Review(problems=[])))
    posts = blog.stored()
    assert [site.address(p) for p in posts] == ["2026-12-23", "2026-12-23-why"]
    site.draw(posts, {"update-2026-12-23": {"link": "https://www.instagram.com/reel/AbC_4/"}}, date(2026, 12, 26))
    day, page, week = ((web / x / "index.html").read_text() for x in ("posts/2026-12-23", "posts/2026-12-23-why", "weeks/2026-12-21"))
    assert '<a href="https://study.example/a" rel="noopener">A study &amp; more</a>' in page and "javascript:x" not in page and "Where the numbers" not in day
    assert "AbC_4" in page and "What we changed" in page and "AbC_4" not in day and "Week 2: 2 trades" in week
    assert 'class="lead" href="posts/2026-12-23-why/"' in (web / "index.html").read_text()
    assert "/Beta/posts/2026-12-23-why/" in app.with_blog("Hook\n\nRest", "update-2026-12-23")


def test_the_story_of_the_day_reaches_the_writer_but_not_the_stored_post(monkeypatch):
    monkeypatch.setitem(sheet.DAY_NOTES, "2026-12-23", {"facts": ["A source refused us with error 403."]})
    f = blog.facts(raw(), "2026-12-23", LOG)
    assert f["story_of_the_day"] and "story_of_the_day" not in blog.facts(raw(), "2026-12-22", LOG)
    assert not [x for x in blog.problems(draft(standfirst="A door closed with error 403, and we stayed polite."), LOG, f) if "403" in x]
    assert "403" not in json.dumps(blog.build(draft().model_dump(), f, "daily"))


def test_a_short_is_shown_as_a_bet_on_a_fall(web):
    r = raw()
    r["trades"][0]["Side"], r["trades"][1]["Side"] = "short", "long"
    f = blog.facts(r, "2026-12-23", LOG)
    table = site.trades(f)
    assert [t["side"] for t in f["trades"]][:2] == ["short", "long"] and table.count("bet on a fall") == 1


def test_picture_is_marked_as_ai_and_has_no_text():
    data = picture.png(picture.Picture(**PIC), "x")
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and b"trainedAlgorithmicMedia" in data and data == picture.png(picture.Picture(**PIC), "x")
    assert "<text" not in picture.svg(picture.Picture(**PIC), "x")


def test_descriptions_point_to_the_right_page(web, monkeypatch):
    from paperbot import __main__ as app
    monkeypatch.setattr(app, "SITE", web)
    monkeypatch.setenv("PAGES_URL", "https://x.github.io/Beta/")
    for p in ("posts/2026-12-23", "weeks/2026-12-21"):
        (web / p).mkdir(parents=True)
        (web / p / "index.html").touch()
    end = "Hook.\n\nPaper money only.\n\n#a"
    for vid, page in (("2026-12-23", "posts/2026-12-23/"), ("2026-12-23-trade", "posts/2026-12-23/"), ("week-2026-12-21-changes", "weeks/2026-12-21/"),
                      ("2026-12-28", ""), ("vision", "")):
        c = app.with_blog(end, vid)
        assert c.startswith("Hook.\n\nRead the") and f"link in bio, or x.github.io/Beta/{page}\n\nPaper money" in c
        assert app.with_blog(c, vid) == c and len(app.with_blog("a" * 2190, vid)) == 2190


def test_the_writer_hears_about_trades_that_did_not_happen(web):
    r = raw()
    line = {"Seen (x)": "2026-12-23 21:13", "Ticker": "XYZ", "Headline": "Big order", "AI direction": "long", "Trades": ""}
    r["news"] = [{**line, "Decision per version": "A: not a mid company | B: no | C: trade decided, but skipped at entry: spread 8.04% too wide"},
                 {**line, "Decision per version": "A: analyst recommends no trade | B: no | C: no"},
                 {**line, "Decision per version": "A: no | B: no | C: trade", "Trades": "C-1"}, {**line, "Decision per version": "C: trade"}]
    c = Claude(draft(), blog.Review(problems=[]))
    blog.add_posts(r, {}, c)
    assert "decided_but_not_traded" in str(c.asked[0]) and "skipped at entry: spread 8.04% too wide" in str(c.asked[0])
    got = sheet.decided_not_traded(r["news"], "2026-12-23")
    assert [(x["robot"], x["why_no_trade_followed"]) for x in got] == [("Hunter", "skipped at entry: spread 8.04% too wide"), ("Hunter", "not known")]
