"""Posts finished videos to TikTok through Buffer's API, always with TikTok's own AI label.
Does nothing without the secret BUFFER_API_KEY. Only a selection is sent (see picked), and only videos made after the key was
first seen, never older ones.
What happened is kept per video in state.json under "tiktok", apart from the Instagram status, which is never touched."""
from __future__ import annotations

import base64
import logging
import os
import re
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import telegram
from .net import ApiError, call
from .state import SITE, State

log = logging.getLogger("paperbot")
API, UPLOADS = "https://api.buffer.com", "https://uploads.buffer.com/uploads"
TRIES = 4
GAP_MINUTES = 40
ONE_A_DAY_SINCE = "2026-12-30"
DONE = ("posted", "failed", "skipped")


def on() -> bool:
    return bool(os.environ.get("BUFFER_API_KEY", "").strip()) and os.environ.get("TIKTOK", "").strip().lower() != "false"


def _auth() -> dict:
    return {"Authorization": f"Bearer {os.environ['BUFFER_API_KEY'].strip()}"}


def ask(what: str, query: str, **variables) -> dict:
    d = call(what, "POST", API, headers=_auth(), json={"query": query, "variables": variables})
    if d.get("errors") or not d.get("data"):  # GraphQL reports problems with status 200
        raise ApiError(what, None, str((d.get("errors") or [{}])[0].get("message", "empty answer"))[:200])
    return d["data"]


def _plain(name: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def channel() -> tuple[str, str, str]:
    """(organization, channel, name) of the one TikTok account to post to. The name must match, so nothing lands on another account."""
    want = _plain(os.environ.get("TIKTOK_HANDLE") or os.environ.get("HANDLE") or "projectbetaaitrading")
    found, names = [], []
    for org in ask("Buffer account", "query { account { organizations { id } } }")["account"]["organizations"]:
        q = "query($o: OrganizationId!) { channels(input: {organizationId: $o}) { id name displayName service isDisconnected isLocked } }"
        for c in ask("Buffer channels", q, o=org["id"])["channels"]:
            if c["service"] != "tiktok":
                continue
            names.append(c["name"])
            if want in (_plain(c["name"]), _plain(c.get("displayName"))):
                if c["isDisconnected"] or c["isLocked"]:
                    raise ApiError("Buffer channels", None, "TikTok has to be connected again in Buffer")
                found.append((org["id"], c["id"], c["name"]))
    if len(found) != 1:
        raise ApiError("Buffer channels", None, f"found the TikTok accounts {names}, expected {want}")
    return found[0]


def upload(org: str, path: Path) -> str:
    b64 = lambda s: base64.b64encode(s.encode()).decode()
    data = path.read_bytes()
    return call("Buffer upload", "POST", UPLOADS, timeout=300, data=data, headers=_auth() | {
        "Tus-Resumable": "1.0.0", "Content-Type": "application/offset+octet-stream", "Upload-Length": str(len(data)),
        "Upload-Metadata": f"filename {b64(path.name)},organizationId {b64(org)}"})["id"]


def create(chan: str, asset: str, text: str, cover_ms: int) -> str:
    q = """mutation($i: CreatePostInput!) { createPost(input: $i) {
             ... on PostActionSuccess { post { id } } ... on MutationError { message } } }"""
    r = ask("Buffer post", q, i={
        "channelId": chan, "text": text, "schedulingType": "automatic", "mode": "shareNow", "needsApproval": False,
        "assets": [{"video": {"id": asset, "metadata": {"thumbnailOffset": cover_ms}}}],
        "metadata": {"tiktok": {"isAiGenerated": True}}})["createPost"]
    if not r.get("post"):
        raise Refused("Buffer post", None, str(r.get("message") or "refused")[:200])
    return r["post"]["id"]


class Refused(ApiError):
    """Buffer clearly said no, so nothing was posted and trying again is safe."""


def look(post: str) -> dict:
    q = """query($p: PostId!) { post(input: {id: $p}) { status externalLink error { message }
             metadata { ... on TiktokPostMetadata { isAiGenerated } } } }"""
    return ask("Buffer status", q, p=post)["post"]


def picked(vid: str) -> bool:
    """TikTok gets every video except the plain recap of a day (an id that is only a date) and the monthly overview."""
    return not vid.startswith("month-") and not re.fullmatch(r"\d{4}-\d\d-\d\d", vid)



ABOUT = ("AI trading bot experiment: 3 AI robots trade US stocks on the news. It's paper money only for now, until the AI proves itself. "
         "Not financial advice. Script, voice and animation are made with AI.")


def caption(text: str) -> str:
    """Shorter than on Instagram: the hook, what this is in words people search for, and the hashtags."""
    parts = text.split("\n\n")
    hook = ""
    for s in re.split(r"(?<=[.!?])\s+", parts[0].strip()):
        if hook and len(hook) + len(s) > 150:
            break
        hook = f"{hook} {s}".strip()
    tags = next((p for p in parts if p.startswith("#")), "")
    return "\n\n".join(p for p in (hook, ABOUT, tags) if p)[:2200]


def wanted(st: State, vid: str, v: dict) -> bool:
    """Does TikTok still need this video's file?"""
    t = v.get("tiktok", {})
    return (on() and picked(vid) and v["made"] >= st.d.get("tiktok_since", float("inf"))
            and not t.get("asset") and t.get("status") not in DONE)


def _day(t: float) -> str:
    return datetime.fromtimestamp(t, ZoneInfo("CET")).date().isoformat()


def run(st: State):
    """One step per run: ask how the posts under way are doing, then send the next video, at least GAP_MINUTES after the last
    and at most one a day; a second one waits for the next day.
    New videos go first. "tiktok_extra" in state.json holds hand-picked videos for TikTok only, with a caption of their own."""
    if not on():
        return
    since, extra = st.d.setdefault("tiktok_since", time.time()), st.d.get("tiktok_extra", {})
    everything = [*st.videos.items(), *extra.items()]
    for vid, v in everything:
        if v.get("tiktok", {}).get("status") == "sending":
            _follow_up(vid, v["tiktok"])
        if vid in extra and v.get("file") and (v.get("tiktok", {}).get("asset") or v.get("tiktok", {}).get("status") in DONE):
            (SITE / v.pop("file")).unlink(missing_ok=True)
    last = max((v.get("tiktok", {}).get("at", 0) for _, v in everything), default=0)
    if time.time() - last < GAP_MINUTES * 60 or (_day(last) == _day(time.time()) >= ONE_A_DAY_SINCE):
        return
    waiting = lambda v: v.get("tiktok", {}).get("status") not in (*DONE, "sending")
    ready = sorted((v["made"], vid) for vid, v in st.videos.items() if v["status"] in ("posted", "failed") and picked(vid)
                   and v["made"] >= since and waiting(v))
    more = [vid for vid, v in extra.items() if waiting(v)]
    if ready:
        v = st.videos[ready[0][1]]
        _send(st, ready[0][1], v, caption(v["caption"]))
    elif more:
        _send(st, more[0], extra[more[0]], extra[more[0]]["caption"])


def _send(st: State, vid: str, v: dict, text: str):
    t = v.setdefault("tiktok", {"status": "waiting"})
    path = SITE / v["file"] if v.get("file") else None
    if not t.get("asset") and not (path and path.exists()):
        t["status"] = "skipped"
        return
    try:
        org, chan, _ = channel()
        if not t.get("asset"):
            t["asset"] = upload(org, path)
            st.save()
    except ApiError as ex:
        return _again(vid, t, ex)
    t.update(status="sending", at=time.time())  # written first: if the answer gets lost, it must not be posted twice
    st.save()
    try:
        t["post"] = create(chan, t["asset"], text, v.get("cover", 0))
    except Refused as ex:
        t["status"] = "waiting"
        _again(vid, t, ex)
    except ApiError as ex:
        if ex.status in (400, 401, 403, 429):
            t["status"] = "waiting"
            return _again(vid, t, ex)
        t["status"] = "failed"
        _say(f"I can't tell whether the video for {vid} reached TikTok ({ex}). I won't try again, to avoid posting it twice.")


def _again(vid: str, t: dict, ex: ApiError):
    t["tries"] = t.get("tries", 0) + 1
    t.pop("at", None)  # nothing was posted, so the gap to the next video doesn't start
    log.warning("%s", ex)
    if t["tries"] >= TRIES:
        t["status"] = "failed"
        hint = " The Buffer key has expired or was withdrawn: create a new one and update the BUFFER_API_KEY secret." if ex.status in (401, 403) else ""
        _say(f"Could not post the video for {vid} to TikTok: {ex}{hint}")


def _follow_up(vid: str, t: dict):
    if not t.get("post"):  # the run stopped halfway
        t["status"] = "failed"
        return _say(f"I can't tell whether the video for {vid} reached TikTok. I won't try again, to avoid posting it twice.")
    try:
        p = look(t["post"])
    except ApiError as ex:
        log.warning("%s", ex)
        p = {}
    if p.get("status") == "sent":
        t.update(status="posted", link=p.get("externalLink") or "")
        label = (p.get("metadata") or {}).get("isAiGenerated")
        _say(f"Posted the video for {vid} on TikTok. {t['link']}".strip()
             + ("" if label else "\n\u26a0\ufe0f I could not confirm the AI label. Please check the post."))
    elif p.get("status") == "error":
        t["status"] = "failed"
        _say(f"TikTok did not take the video for {vid}: {(p.get('error') or {}).get('message', 'no reason given')[:200]}")
    elif time.time() - t["at"] > 86400:
        t["status"] = "failed"
        _say(f"The video for {vid} has been stuck on its way to TikTok for a day. Buffer shows what happened.")


def _say(text: str):
    try:
        telegram.say(text)
    except ApiError as ex:
        log.warning("%s", ex)
