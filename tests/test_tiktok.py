import time

import pytest

from paperbot import __main__ as app
from paperbot import tiktok
from paperbot.net import ApiError
from paperbot.state import State
from tests.test_paperbot import World


@pytest.fixture
def world(monkeypatch, tmp_path):
    w = World(monkeypatch, tmp_path)
    monkeypatch.setattr(tiktok, "SITE", tmp_path)
    monkeypatch.setenv("BUFFER_API_KEY", "k")
    monkeypatch.setenv("AUTO_POST", "true")
    monkeypatch.delenv("TIKTOK", raising=False)
    w.calls, w.posts, w.answer = [], [], {"post": {"id": "p1"}}
    w.status, w.name, w.lost = {"status": "sent", "externalLink": "https://tt/1", "metadata": {"isAiGenerated": True}}, "projectbetaaitrading", False

    def call(what, method, url, **kw):
        w.calls.append(what)
        if what == "Buffer account":
            return {"data": {"account": {"organizations": [{"id": "o"}]}}}
        if what == "Buffer channels":
            return {"data": {"channels": [{"id": "ch", "name": w.name, "displayName": None, "service": "tiktok", "isDisconnected": False, "isLocked": False}]}}
        if what == "Buffer upload":
            return {"id": "a1", "status": "ready"}
        if what == "Buffer post":
            w.posts.append(kw["json"]["variables"]["i"])
            if w.lost:
                raise ApiError(what, None, "Timeout")
            return {"data": {"createPost": w.answer}}
        return {"data": {"post": w.status}}
    monkeypatch.setattr(tiktok, "call", call)
    s = State()
    s.d["tiktok_since"] = 1.0
    s.save()
    return w


VID = "2026-12-30-trade"


def tk():
    return State().videos[VID].get("tiktok", {})


def test_posts_once_with_the_ai_label_and_confirms(world):
    world.add("approved", vid=VID)
    for _ in range(3):
        app.post()
    assert len(world.posts) == 1 and world.posts[0]["metadata"] == {"tiktok": {"isAiGenerated": True}}
    assert world.posts[0]["mode"] == "shareNow" and world.posts[0]["assets"][0]["video"]["id"] == "a1"
    assert tk()["status"] == "posted" and State().videos[VID]["status"] == "posted" and not (world.tmp / "v.mp4").exists()
    assert "https://tt/1" in world.sent[-1] and "label" not in world.sent[-1]


def test_no_key_changes_nothing(world, monkeypatch):
    monkeypatch.delenv("BUFFER_API_KEY")
    world.add("approved", vid=VID)
    app.post()
    assert world.calls == [] and tk() == {} and not (world.tmp / "v.mp4").exists()


def test_older_videos_are_never_sent(world):
    s = State()
    s.d.pop("tiktok_since")
    s.save()
    world.add("approved", vid=VID)
    app.post()
    assert world.posts == [] and State().d["tiktok_since"] > time.time() - 60


def test_held_videos_are_never_sent(world):
    world.add("held", vid=VID)
    app.post()
    assert world.calls == []


def test_wrong_account_gets_nothing_and_instagram_goes_on(world):
    world.name = "someoneelse"
    world.add("approved", vid=VID)
    app.post()
    assert (world.tmp / "v.mp4").exists() and State().videos[VID]["status"] == "posted"
    for _ in range(5):
        app.post()
    assert world.posts == [] and tk()["status"] == "failed" and not (world.tmp / "v.mp4").exists()
    assert sum("TikTok" in m for m in world.sent) == 1


def test_lost_answer_is_not_repeated(world):
    world.lost = True
    world.add("approved", vid=VID)
    for _ in range(3):
        app.post()
    assert len(world.posts) == 1 and tk()["status"] == "failed"


def test_a_refusal_is_tried_again_without_a_new_upload(world):
    world.answer = {"message": "busy"}
    world.add("approved", vid=VID)
    app.post()
    world.answer = {"post": {"id": "p1"}}
    app.post()
    app.post()
    assert world.calls.count("Buffer upload") == 1 and tk()["status"] == "posted"


def test_a_crash_never_stops_instagram(world, monkeypatch):
    monkeypatch.setattr(tiktok, "run", lambda st: 1 / 0)
    world.add("approved", vid=VID)
    app.post()
    assert State().videos[VID]["status"] == "posted"


def test_extra_videos_wait_their_turn_behind_new_ones(world, monkeypatch):
    world.add("approved", vid=VID)
    s = State()
    for k in ("intro", "robots"):
        (world.tmp / f"{k}.mp4").write_text("x")
    s.d["tiktok_extra"] = {k: {"file": f"{k}.mp4", "caption": k, "cover": 5} for k in ("intro", "robots")}
    s.save()
    app.post()
    app.post()  # too soon for the next one
    assert len(world.posts) == 1
    for _ in range(4):
        s = State()
        for v in [*s.videos.values(), *s.d["tiktok_extra"].values()]:
            if "tiktok" in v:
                v["tiktok"]["at"] -= 90000
        s.save()
        app.post()
    assert [p["text"] for p in world.posts][1:] == ["intro", "robots"]
    assert list(world.tmp.glob("*.mp4")) == [] and list(s.videos) == [VID]


def test_only_the_selection_goes_to_tiktok():
    yes = ["2026-12-30-trade", "2026-12-30-story", "week-2026-12-28", "week-2026-12-28-changes", "update-2026-12-28", "duel-2027-01-05"]
    assert all(map(tiktok.picked, yes))
    assert not any(map(tiktok.picked, ["2026-12-30", "month-2026-12"]))


def test_at_most_one_a_day_from_the_new_schedule_on(world, monkeypatch):
    s = State()
    noon = 1799060400.0  # 4 January 2027, 12:00 CET
    for n, vid in enumerate(("update-1", "update-2")):
        (world.tmp / f"{vid}.mp4").write_text("x")
        s.videos[vid] = {"status": "posted", "file": f"{vid}.mp4", "caption": vid, "made": noon - 9 + n}
    s.save()
    for hours, sent in ((0, 1), (2, 1), (11, 1), (13, 2)):
        monkeypatch.setattr(tiktok.time, "time", lambda h=hours: noon + h * 3600)
        app.post()
        assert len(world.posts) == sent


def test_a_video_outside_the_selection_is_left_alone(world):
    world.add("approved", vid="2026-12-30")
    app.post()
    v = State().videos["2026-12-30"]
    assert world.calls == [] and "tiktok" not in v and v["status"] == "posted" and "file" not in v


def test_caption_is_short_and_points_nowhere_else():
    out = tiktok.caption("Is it 9.5? Yes. " + "Long sentence here. " * 20 + "\n\nRead the full story on our blog: link in bio, or x.io/1/\n\n"
                         "Ask in the comments or send me a message.\n\n#AItrading #bot\n\nPublished later.")
    assert out.startswith("Is it 9.5? Yes. Long") and out.endswith("\n\n#AItrading #bot")
    assert "bio" not in out and "message" not in out and "paper money only for now, until the AI proves itself" in out and len(out) < 400
