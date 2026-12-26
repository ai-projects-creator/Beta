import io
from datetime import date, datetime, timedelta, timezone

import pytest

from paperbot import growth, telegram
from paperbot.net import ApiError

NOW = datetime(2026, 12, 29, 6, 20, tzinfo=timezone.utc)   # a Tuesday


@pytest.fixture
def world(monkeypatch, tmp_path):
    """A made-up account: a daily and a trade video, old enough to compare, and one from this morning."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "bot")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    monkeypatch.setenv("INSTAGRAM_TOKEN", "EA")
    monkeypatch.setattr(growth, "STORE", tmp_path / "growth.enc")
    w = {"sent": [], "denied": False, "followers": 40, "media": [
        {"id": "m1", "caption": "=Day one\n\nx", "permalink": "https://i/1", "timestamp": "2026-12-25T20:00:00+0000"},
        {"id": "m2", "caption": "Trade", "permalink": "https://i/2", "timestamp": "2026-12-25T21:00:00+0000"},
        {"id": "m3", "caption": "Fresh", "permalink": "https://i/3", "timestamp": "2026-12-29T05:00:00+0000"}]}

    class FakeState:
        videos = {"2026-12-25": {"caption": "=Day one\n\n x"}, "2026-12-25-trade": {"caption": "Trade"}, "intro": {}}

        def token(self):
            return "EA"
    monkeypatch.setattr(growth, "State", FakeState)
    monkeypatch.setattr(growth, "user_id", lambda t: "u")

    def get(token, path, **p):
        if path == "u":
            return {"followers_count": w["followers"]}
        if path == "u/media":
            return {"data": w["media"]}
        if w["denied"]:
            raise ApiError("Instagram numbers", 400, "(#10) Application does not have permission for this action")
        if path == "u/insights":
            if "breakdown" in p:
                return {"data": [{"name": "reach", "total_value": {"value": 500, "breakdowns": [{"results": [
                    {"dimension_values": ["FOLLOWER"], "value": 100}, {"dimension_values": ["NON_FOLLOWER"], "value": 400}]}]}}]}
            return {"data": [{"name": n, "total_value": {"value": v}} for n, v in (("reach", 500), ("shares", 7))]}
        if p["metric"] == "reels_skip_rate":
            raise ApiError("Instagram numbers", 400, "not supported")
        if p["metric"] == "ig_reels_avg_watch_time":
            return {"data": [{"name": p["metric"], "values": [{"value": 9000}]}]}
        n = {"m1": 100, "m2": 300, "m3": 5}[path.split("/")[0]]
        return {"data": [{"name": "reach", "values": [{"value": n}]}, {"name": "shares", "values": [{"value": 3}]}]}
    monkeypatch.setattr(growth, "_get", get)
    monkeypatch.setattr(telegram, "_api", lambda m, **k: w["sent"].append((m, k)))
    return w


def test_weekly_report_goes_out_once(world):
    growth.run(False, NOW - timedelta(days=1))     # Monday: too early, Instagram is still counting Sunday
    assert not world["sent"]
    world["followers"] = 46
    growth.run(False, NOW)
    growth.run(False, NOW + timedelta(days=1))
    assert [m for m, _ in world["sent"]] == ["sendDocument"]
    t = world["sent"][0][1]["data"]["caption"]
    assert "21.12 to 27.12.26" in t and "Followers: 40 (first reading)" in t
    assert "People reached: 500" in t and "not following you: 80%" in t and "Shares: 7" in t
    assert "Trade of the day: 300 reached, 10.0 shares per 1,000, watched 9s (only 1, too early to judge)" in t
    assert t.index("Trade of the day") < t.index("Daily recap") and "https://i/2" in t


def test_follower_gain_and_missed_run(world):
    d = {"followers": {"2026-12-21": 10, "2026-12-29": 25}}   # no run on Monday 28
    assert growth._on(d, date(2026, 12, 28)) - growth._on(d, date(2026, 12, 21)) == 15
    assert growth._on(d, date(2026, 12, 24)) is None


def test_early_numbers_stay_fixed_and_young_videos_wait(world):
    growth.run(False, NOW)
    d = growth.load()
    assert d["videos"]["m1"]["early"]["reach"] == 100 and d["videos"]["m1"]["kind"] == "daily"
    assert "early" not in d["videos"]["m3"] and d["videos"]["m3"]["kind"] == "unknown"
    d["videos"]["m1"]["early"]["reach"] = 90
    growth.save(d)
    growth.run(False, NOW + timedelta(days=1))
    assert growth.load()["videos"]["m1"]["early"]["reach"] == 90


def test_without_permission_followers_still_count(world):
    world["denied"] = True
    growth.run(False, NOW)
    t = world["sent"][0][1]["data"]["caption"]
    assert "instagram_manage_insights" in t and "Followers: 40" in t and "People reached" not in t


def test_history_is_encrypted_and_never_overwritten(world, monkeypatch):
    growth.run(False, NOW)
    raw = growth.STORE.read_bytes()
    assert b"followers" not in raw
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "new")
    with pytest.raises(RuntimeError):
        growth.run(False, NOW)
    assert growth.STORE.read_bytes() == raw


def test_logs_stay_free_of_numbers(world, caplog, capsys):
    with caplog.at_level("INFO"):
        growth.run(True, NOW)
    assert growth.check()
    out = caplog.text + capsys.readouterr().out
    assert "500" not in out and "40" not in out and "300" not in out


def test_spreadsheet(world):
    from openpyxl import load_workbook
    growth.run(True, NOW)
    assert "week so far" in world["sent"][1][1]["data"]["caption"]
    wb = load_workbook(io.BytesIO(world["sent"][1][1]["files"]["document"][1]))
    assert wb.sheetnames == ["Weeks", "Videos", "Kinds", "Followers"]
    assert wb["Weeks"]["E2"].value == 500 and wb["Weeks"].max_row == 3
    titles = [c for c in wb["Videos"]["C"] if c.value == "=Day one x"]
    assert titles and titles[0].data_type == "s"


@pytest.mark.parametrize("vid,kind", [("2026-12-25", "daily"), ("2026-12-25-trade", "trade"), ("week-2026-12-21", "weekly"),
                                      ("week-2026-12-21-changes", "changes"), ("intro", "special")])
def test_kinds(vid, kind):
    assert growth.kind_of(vid) == kind


def test_caption_fits_telegram(world):
    kinds = list(growth.KINDS)
    d = {"followers": {"2026-12-29": 123456, "2026-12-21": 1, "2026-12-28": 99999}, "videos": {
        str(i): {"kind": kinds[i % 6], "at": "2026-12-25T20:00:00+00:00", "link": "https://www.instagram.com/reel/ABCDEFGHIJK/", "title": "x",
                 "total": {"reach": 1234567}, "early": {"reach": 1234567, "shares": 12345, "ig_reels_avg_watch_time": 40000}} for i in range(12)},
        "weeks": {m: {"to": "2026-12-27", "followers": 123456, "before": 99999, "reach": 1234567, "new_people": 1000000, "shares": 12345,
                      "posts": 12} for m in ("2026-12-14", "2026-12-21")}}
    assert len(growth.text(d, date(2026, 12, 21), True)) <= 1024


def test_results_for_the_video_maker(world):
    assert growth.results() == {}
    growth.run(False, NOW)
    r = growth.results()
    assert set(r) == {"2026-12-25", "2026-12-25-trade"} and r["2026-12-25-trade"]["early"]["reach"] == 300
