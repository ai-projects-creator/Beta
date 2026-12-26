"""Publishes a Reel with Instagram's official API. Always sets the AI label.
Meta apps created now use "Unified Login" (graph.facebook.com). Older apps use "Instagram Login"
(graph.instagram.com, tokens that start with IG). The token itself tells which one applies."""
from __future__ import annotations

import os
import time

from .net import ApiError, call


def api(token: str) -> str:
    return "https://graph.instagram.com" if token.startswith("IG") else "https://graph.facebook.com"


def refreshable(token: str) -> bool:
    return token.startswith("IG")


def refresh(token: str) -> str:
    """Instagram Login tokens last 60 days; refreshing gives another 60."""
    return call("Instagram token refresh", "GET", f"{api(token)}/refresh_access_token",
                params={"grant_type": "ig_refresh_token", "access_token": token})["access_token"]


def user_id(token: str) -> str:
    """The account to post to. If HANDLE is set it must match, so nothing lands on another account by mistake."""
    if refreshable(token):
        d = call("Instagram account", "GET", f"{api(token)}/me", params={"fields": "user_id,username", "access_token": token})
        found = [(str(d["user_id"]), d.get("username", ""))]
    else:
        d = call("Instagram account", "GET", f"{api(token)}/me/assigned_instagram_accounts",
                 params={"fields": "id,username", "access_token": token})
        found = [(str(x["id"]), x.get("username", "")) for x in d.get("data", [])]
    want = os.environ.get("HANDLE", "").lstrip("@").lower()
    match = [i for i, name in found if not want or name.lower() == want]
    if len(match) != 1:
        raise ApiError("Instagram account", None, f"the token gives access to {[n for _, n in found]}, expected {want or 'one account'}")
    return match[0]


def create(token: str, uid: str, video_url: str, caption: str, cover_ms: int = 0) -> str:
    return call("Instagram upload", "POST", f"{api(token)}/{uid}/media", data={
        "media_type": "REELS", "video_url": video_url, "caption": caption, "share_to_feed": "true",
        "is_ai_generated": "true", "thumb_offset": cover_ms, "access_token": token})["id"]


def status(token: str, container: str) -> str:
    return call("Instagram status", "GET", f"{api(token)}/{container}", params={"fields": "status_code", "access_token": token})["status_code"]


def wait_ready(token: str, container: str, tries: int = 30, pause: float = 10) -> str:
    st = ""
    for _ in range(tries):
        st = status(token, container)
        if st != "IN_PROGRESS":
            return st
        time.sleep(pause)
    return st


def publish(token: str, uid: str, container: str) -> str:
    return call("Instagram publish", "POST", f"{api(token)}/{uid}/media_publish",
                data={"creation_id": container, "access_token": token})["id"]


def labelled(token: str, media: str) -> bool:
    try:
        return bool(call("Instagram label", "GET", f"{api(token)}/{media}",
                         params={"fields": "is_ai_generated", "access_token": token}).get("is_ai_generated"))
    except ApiError:
        return False


def link(token: str, media: str) -> str:
    try:
        return call("Instagram link", "GET", f"{api(token)}/{media}", params={"fields": "permalink", "access_token": token}).get("permalink", "")
    except ApiError:
        return ""
