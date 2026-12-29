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


def tk():
    return State().videos["d"].get("tiktok", {})


def test_posts_once_with_the_ai_label_and_confirms(world):
    world.add("approved")
    for _ in range(3):
        app.post()
    assert len(world.posts) == 1 and world.posts[0]["metadata"] == {"tiktok": {"isAiGenerated": True}}
    assert world.posts[0]["mode"] == "shareNow" and world.posts[0]["assets"][0]["video"]["id"] == "a1"
    assert tk()["status"] == "posted" and State().videos["d"]["status"] == "posted" and not (world.tmp / "v.mp4").exists()
    assert "https://tt/1" in world.sent[-1] and "label" not in world.sent[-1]


def test_no_key_changes_nothing(world, monkeypatch):
    monkeypatch.delenv("BUFFER_API_KEY")
    world.add("approved")
    app.post()
    assert world.calls == [] and tk() == {} and not (world.tmp / "v.mp4").exists()


def test_older_videos_are_never_sent(world):
    s = State()
    s.d.pop("tiktok_since")
    s.save()
    world.add("approved")
    app.post()
    assert world.posts == [] and State().d["tiktok_since"] > time.time() - 60


def test_held_videos_are_never_sent(world):
    world.add("held")
    app.post()
    assert world.calls == []


def test_wrong_account_gets_nothing_and_instagram_goes_on(world):
    world.name = "someoneelse"
    world.add("approved")
    app.post()
    assert (world.tmp / "v.mp4").exists() and State().videos["d"]["status"] == "posted"
    for _ in range(5):
        app.post()
    assert world.posts == [] and tk()["status"] == "failed" and not (world.tmp / "v.mp4").exists()
    assert sum("TikTok" in m for m in world.sent) == 1


def test_lost_answer_is_not_repeated(world):
    world.lost = True
    world.add("approved")
    for _ in range(3):
        app.post()
    assert len(world.posts) == 1 and tk()["status"] == "failed"


def test_a_refusal_is_tried_again_without_a_new_upload(world):
    world.answer = {"message": "busy"}
    world.add("approved")
    app.post()
    world.answer = {"post": {"id": "p1"}}
    app.post()
    app.post()
    assert world.calls.count("Buffer upload") == 1 and tk()["status"] == "posted"


def test_a_crash_never_stops_instagram(world, monkeypatch):
    monkeypatch.setattr(tiktok, "run", lambda st: 1 / 0)
    world.add("approved")
    app.post()
    assert State().videos["d"]["status"] == "posted"


def test_caption_names_the_blog_without_link_in_bio(monkeypatch):
    monkeypatch.setenv("PAGES_URL", "https://x.io/r")
    out = tiktok.caption("Hook.\n\nRead the full story on our blog: link in bio, or x.io/r/posts/1/\n\nPaper money only.")
    assert out == "Hook.\n\nBlog: x.io/r/\n\nPaper money only."
