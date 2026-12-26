"""Telegram messages. With automatic posting this only sends, so it can share the trading agent's bot.
With approval switched on (AUTO_POST=false) it also reads button taps, and then it needs a bot of its own: two
programs reading one bot steal each other's messages."""
from __future__ import annotations

import json
import os

from .net import call


def _api(method: str, **kw) -> dict:
    return call(f"Telegram {method}", "POST", f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/{method}", **kw)


def chat() -> str:
    return str(os.environ["TELEGRAM_CHAT_ID"])


def say(text: str):
    _api("sendMessage", json={"chat_id": chat(), "text": text[:4000], "disable_web_page_preview": True})


def send_video(path: str, vid: str, caption: str, buttons: bool):
    data = {"chat_id": chat(), "caption": caption[:1000], "supports_streaming": "true", "width": 1080, "height": 1920}
    if buttons:
        data["reply_markup"] = json.dumps({"inline_keyboard": [[
            {"text": "\u2705 Post it", "callback_data": f"post:{vid}"},
            {"text": "\U0001F5D1 Skip it", "callback_data": f"skip:{vid}"}]]})
    with open(path, "rb") as f:
        _api("sendVideo", data=data, files={"video": f}, timeout=300)


def taps(offset: int) -> tuple[list[tuple[str, str]], int]:
    """[(post|skip, video id)] tapped by the owner since `offset`, and the next offset."""
    out = []
    for u in _api("getUpdates", json={"offset": offset, "timeout": 0, "allowed_updates": ["callback_query"]})["result"]:
        offset = u["update_id"] + 1
        q = u.get("callback_query") or {}
        if str(q.get("from", {}).get("id")) != chat():
            continue
        action, _, vid = (q.get("data") or "").partition(":")
        if action in ("post", "skip") and vid:
            out.append((action, vid))
    return out, offset
