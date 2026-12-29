"""python -m paperbot.growth          collect today's numbers; on Tuesdays, report on the week before
python -m paperbot.growth --now    also send a report on the week so far
python -m paperbot.growth --check  say which numbers the Instagram token can read; stores and sends nothing

Tracks whether the account is growing and which kinds of video work. The numbers are private and this repository and
its logs are public, so they are stored encrypted (branch "growth"), sent only to Telegram, and never printed."""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import logging
import os
import re
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet, InvalidToken

from . import telegram
from .instagram import api, user_id
from .net import ApiError, call
from .state import State

log = logging.getLogger("paperbot.growth")
TZ = ZoneInfo("CET")
STORE = Path(os.environ.get("GROWTH_DIR", "growth")) / "growth.enc"
START = date(2026, 12, 26)       # first post on the account
REVIEW = START + timedelta(days=90)
SETTLE = timedelta(days=3)       # videos are compared on their first three days, so older ones have no head start
LATE = timedelta(days=5)         # a first reading later than this is not comparable
FOLLOW_DAYS = 30                 # keep updating a video's totals for this long
ENOUGH = 3                       # videos of a kind needed before comparing it
CORE = ["reach", "views", "shares", "saved", "likes", "comments"]
EXTRA = ["ig_reels_avg_watch_time", "reels_skip_rate"]   # fetched one by one: Instagram may not offer them
KINDS = {"daily": "Daily recap", "trade": "One trade", "duel": "Robot face-off", "weekly": "Weekly", "changes": "What we changed", "monthly": "Monthly", "story": "One headline",
         "special": "Hand-made", "unknown": "Not identified"}


# --- storage

def _box() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"growth:" + os.environ["TELEGRAM_BOT_TOKEN"].encode()).digest()))


def load() -> dict:
    d = {}
    if STORE.exists():
        try:
            d = json.loads(_box().decrypt(STORE.read_bytes()))
        except InvalidToken:   # never start afresh over a history we can't read
            raise RuntimeError("the stored history was locked with another TELEGRAM_BOT_TOKEN") from None
    for k in ("followers", "videos", "weeks"):
        d.setdefault(k, {})
    return d


def save(d: dict):
    STORE.parent.mkdir(parents=True, exist_ok=True)
    STORE.write_bytes(_box().encrypt(json.dumps(d).encode()))


def results() -> dict:
    """For the video maker: {video id as in state.json: {kind, at, link, early, total}}. Learn from "early", the first three
    days, because it compares like with like; it is absent or empty until a video has a usable reading.
    Run `.github/growth.sh load` first. Never print these numbers: the logs are public."""
    return {v["id"]: {"kind": v["kind"], "at": v["at"], "link": v["link"], "early": v.get("early", {}), "total": v.get("total", {})}
            for v in load()["videos"].values() if v["id"]}


# --- reading Instagram

def _token() -> str:
    """A key of its own that can only read, so that the key that posts is left alone. Without one, the posting key."""
    return os.environ.get("INSTAGRAM_INSIGHTS_TOKEN", "").strip() or State().token()


def _get(token: str, path: str, **params) -> dict:
    return call("Instagram numbers", "GET", f"{api(token)}/{path}", params={**params, "access_token": token})


def _denied(ex: ApiError) -> bool:
    return "permission" in str(ex).lower() or ex.status in (401, 403)


def media(token: str, uid: str) -> list[dict]:
    out, after = [], None
    while True:
        d = _get(token, f"{uid}/media", fields="id,caption,permalink,timestamp,like_count,comments_count", limit=50,
                 **({"after": after} if after else {}))
        out += d.get("data", [])
        paging = d.get("paging", {})
        after = paging.get("cursors", {}).get("after")
        if not after or "next" not in paging:
            return out


def video_numbers(token: str, media_id: str) -> dict:
    """Instagram leaves out a number it doesn't have yet, so a missing one stays missing instead of becoming 0."""
    out = {}

    def read(metrics):
        for m in _get(token, f"{media_id}/insights", metric=",".join(metrics)).get("data", []):
            v = m["values"][0].get("value") if m.get("values") else m.get("total_value", {}).get("value")
            if isinstance(v, (int, float)):
                out[m["name"]] = v
    read(CORE)
    for name in EXTRA:
        try:
            read([name])
        except ApiError:
            pass
    return out


def account_numbers(token: str, uid: str, first: date, last: date) -> dict:
    """Totals for the days first..last. Reach counts each person once, so it can't be added up from days."""
    a = int(datetime.combine(first, time(), TZ).timestamp())
    b = int(datetime.combine(last + timedelta(days=1), time(), TZ).timestamp()) - 1
    span = {"period": "day", "metric_type": "total_value", "since": a, "until": b}
    out = {}
    for m in _get(token, f"{uid}/insights", metric="reach,views,shares,saves", **span).get("data", []):
        v = m.get("total_value", {}).get("value")
        if v is not None:
            out[m["name"]] = v
    for m in _get(token, f"{uid}/insights", metric="reach", breakdown="follow_type", **span).get("data", []):
        for g in m.get("total_value", {}).get("breakdowns", []):
            for r in g.get("results", []):
                if r.get("dimension_values") == ["NON_FOLLOWER"]:
                    out["new_people"] = r["value"]
    return out


def kind_of(vid: str) -> str:
    if vid.startswith("week-"):
        return "changes" if vid.endswith("-changes") else "weekly"
    if vid.startswith("month-"):
        return "monthly"
    if re.match(r"\d{4}-\d\d-\d\d", vid):
        return "trade" if vid.endswith("-trade") else "duel" if vid.endswith("-duel") else "story" if vid.endswith("-story") else "daily"
    return "special"


def _squash(s: str | None) -> str:
    return " ".join((s or "").split())


def collect(d: dict, token: str, uid: str, now: datetime) -> bool:
    """Adds today's reading. Returns False if the token may not read reach and shares."""
    d["followers"][now.astimezone(TZ).date().isoformat()] = _get(token, uid, fields="followers_count")["followers_count"]
    ours = {_squash(v["caption"]): vid for vid, v in State().videos.items() if v.get("caption")}
    allowed = True
    for m in media(token, uid):
        at = datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
        v = d["videos"].setdefault(m["id"], {"kind": "unknown", "id": ""})
        v.update(at=at.isoformat(), link=m.get("permalink", ""), title=_squash(m.get("caption"))[:80])
        vid = ours.get(_squash(m.get("caption")))
        if vid:   # captions stay in state.json for three days, which is why this has to run daily
            v.update(kind=kind_of(vid), id=vid)
        age = now - at
        if allowed and (age <= timedelta(days=FOLLOW_DAYS) or "total" not in v):
            try:
                got = video_numbers(token, m["id"])
            except ApiError as ex:
                if _denied(ex):
                    allowed = False
                else:
                    log.warning("%s", ex)
                continue
            v["total"] = {**v.get("total", {}), **got}
            if age >= SETTLE and "early" not in v and "reach" in got:
                v["early"] = got if age <= LATE else {}
    return allowed


# --- the report

def _on(d: dict, day: date) -> int | None:
    """Followers at the start of a day: that morning's reading, or up to two days later if a run was missed."""
    for i in range(3):
        n = d["followers"].get((day + timedelta(days=i)).isoformat())
        if n is not None:
            return n
    return None


def week(d: dict, token: str, uid: str, monday: date, today: date, allowed: bool) -> dict:
    last = min(monday + timedelta(days=6), today)
    done = last < today
    w = {"to": last.isoformat(), "followers": _on(d, monday + timedelta(days=7)) if done else d["followers"][today.isoformat()],
         "before": _on(d, monday),
         "posts": sum(monday <= datetime.fromisoformat(v["at"]).astimezone(TZ).date() <= last for v in d["videos"].values())}
    return {**w, **(account_numbers(token, uid, monday, last) if allowed else {})}


def by_kind(d: dict) -> list[dict]:
    out = []
    for kind, name in KINDS.items():
        vs = [v["early"] for v in d["videos"].values() if v["kind"] == kind and v.get("early")]
        reach = sum(v["reach"] for v in vs)
        if vs:
            mid = {m: median(x) if (x := [v[m] for v in vs if m in v]) else None for m in EXTRA}
            out.append({"kind": name, "videos": len(vs), "reach": median(v["reach"] for v in vs),
                        "shares_per_1000": 1000 * sum(v.get("shares", 0) for v in vs) / reach if reach else None,
                        "watch": mid[EXTRA[0]] / 1000 if mid[EXTRA[0]] is not None else None, "skip": mid[EXTRA[1]]})
    return sorted(out, key=lambda k: -k["reach"])


def _change(now, before) -> str:
    if before is None or now is None:
        return ""
    return f" ({now - before:+,} on the week before)"


def text(d: dict, monday: date, allowed: bool) -> str:
    w, prev = d["weeks"][monday.isoformat()], d["weeks"].get((monday - timedelta(days=7)).isoformat(), {})
    last = date.fromisoformat(w["to"])
    partial = last < monday + timedelta(days=6)
    lines = [f"\U0001F4C8 Instagram, {monday:%d.%m} to {last:%d.%m.%y}" + (" (week so far)" if partial else ""), ""]
    gain = f" ({w['followers'] - w['before']:+,} this week)" if None not in (w["followers"], w["before"]) else " (first reading)"
    lines.append(f"Followers: {w['followers']:,}{gain}" if w["followers"] is not None else "Followers: no reading")
    if not allowed:
        lines += ["", "\u26a0\ufe0f Reach and shares are missing. The tracker needs an Instagram key with the permission instagram_manage_insights, "
                  "saved as the secret INSTAGRAM_INSIGHTS_TOKEN."]
    else:
        old = {} if partial else prev
        if "reach" in w:
            lines.append(f"People reached: {w['reach']:,}{_change(w['reach'], old.get('reach'))}")
            if "new_people" in w and w["reach"]:
                lines.append(f"Of those, not following you: {w['new_people'] / w['reach']:.0%}")
        else:
            lines.append("People reached: Instagram has no figure yet")
        if "shares" in w:
            lines.append(f"Shares: {w['shares']:,}{_change(w['shares'], old.get('shares'))}")
    lines.append(f"Videos posted: {w['posts']}")
    kinds = by_kind(d)
    if kinds:
        lines += ["", "Which videos work (first 3 days, typical video):"]
        for k in kinds:
            s = f"\u2022 {k['kind']}: {k['reach']:,.0f} reached"
            if k["shares_per_1000"] is not None:
                s += f", {k['shares_per_1000']:.1f} shares per 1,000"
            if k["watch"] is not None:
                s += f", watched {k['watch']:.0f}s"
            lines.append(s + (f" (only {k['videos']}, too early to judge)" if k["videos"] < ENOUGH else f" ({k['videos']} videos)"))
    seen = [v for v in d["videos"].values() if v.get("total", {}).get("reach")
            and monday <= datetime.fromisoformat(v["at"]).astimezone(TZ).date() <= last]
    if seen:
        top = max(seen, key=lambda v: v["total"]["reach"])
        lines += ["", f"Most seen this week: {top['total']['reach']:,} reached, {top['total'].get('shares', 0):,} shares", top["link"]]
    left = (REVIEW - last).days
    lines += ["", f"90-day review: {REVIEW:%d.%m.%y}, {left} days to go." if left > 0 else
              "\U0001F50E The 90 days are up: time to review whether the account is gaining traction."]
    return "\n".join(lines)


def workbook(d: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.chart import LineChart, Reference
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    wb = Workbook()

    def tab(name, head, rows, widths):
        ws = wb.create_sheet(name)
        ws.append(head)
        for c in ws[1]:
            c.font = Font(bold=True)
        for r in rows:
            ws.append([None if isinstance(x, str) and not x else x for x in r])
        for i, n in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = n
        ws.freeze_panes = "A2"
        return ws

    def plot(ws, title, col, n, at):
        if n < 2:
            return
        c = LineChart()
        c.title, c.legend, c.height, c.width = title, None, 7, 16
        c.add_data(Reference(ws, min_col=col, min_row=1, max_row=n + 1), titles_from_data=True)
        c.set_categories(Reference(ws, min_col=1, min_row=2, max_row=n + 1))
        c.x_axis.delete = c.y_axis.delete = False
        ws.add_chart(c, at)

    wb.remove(wb.active)
    weeks = sorted(d["weeks"].items())
    ws = tab("Weeks", ["Week from", "To", "Followers at end", "New followers", "People reached", "Not following you",
                       "Shares", "Saves", "Views", "Videos posted"],
             [[m, w["to"], w["followers"], w["followers"] - w["before"] if None not in (w["followers"], w["before"]) else None,
               w.get("reach"), w.get("new_people"), w.get("shares"), w.get("saves"), w.get("views"), w["posts"]] for m, w in weeks],
             [12, 12, 16, 14, 15, 17, 9, 9, 9, 14])
    plot(ws, "People reached per week", 5, len(weeks), "L2")
    plot(ws, "Shares per week", 7, len(weeks), "L18")
    vs = sorted(d["videos"].values(), key=lambda v: v["at"], reverse=True)

    def nums(n):
        return [n.get(k) for k in CORE] + [round(n[EXTRA[0]] / 1000, 1) if EXTRA[0] in n else None, n.get(EXTRA[1])]
    cols = ["reached", "views", "shares", "saves", "likes", "comments", "seconds watched", "skip rate"]
    tab("Videos", ["Posted", "Kind", "Title", "Link"] + [f"Total {c}" for c in cols] + [f"First 3 days: {c}" for c in cols],
        [[datetime.fromisoformat(v["at"]).astimezone(TZ).strftime("%Y-%m-%d %H:%M"), KINDS[v["kind"]], v["title"], v["link"]]
         + nums(v.get("total", {})) + nums(v.get("early", {})) for v in vs], [17, 18, 50, 40] + [16] * 8 + [26] * 8)
    # a caption that starts with "=" must stay text
    for row in wb["Videos"].iter_rows(min_row=2, min_col=3, max_col=4):
        for c in row:
            if c.value is not None:
                c.data_type = "s"
    tab("Kinds", ["Kind", "Videos compared", "Typical reach, first 3 days", "Shares per 1,000 reached", "Typical seconds watched",
                  "Typical skip rate"],
        [[k["kind"], k["videos"], k["reach"], round(k["shares_per_1000"], 1) if k["shares_per_1000"] is not None else None,
          round(k["watch"], 1) if k["watch"] is not None else None, k["skip"]] for k in by_kind(d)], [20, 17, 28, 26, 25, 19])
    days = sorted(d["followers"].items())
    plot(tab("Followers", ["Day", "Followers"], days, [12, 12]), "Followers", 2, len(days), "D2")
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def due(d: dict, today: date) -> date | None:
    """The Monday of last week, from Tuesday on, once. Instagram can take 48 hours to finish a day's numbers."""
    monday = today - timedelta(days=today.weekday() + 7)
    done = d.get("reported", "") >= monday.isoformat()
    return monday if today.weekday() >= 1 and not done and monday + timedelta(days=6) >= START else None


def run(now_too: bool, now: datetime | None = None):
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(TZ).date()
    d = load()
    token = _token()
    uid = user_id(token)
    allowed = collect(d, token, uid, now)
    save(d)
    finished = due(d, today)
    current = today - timedelta(days=today.weekday())
    for monday in ([finished] if finished else []) + ([current] if now_too else []):
        d["weeks"][monday.isoformat()] = week(d, token, uid, monday, today, allowed)
        telegram._api("sendDocument", data={"chat_id": telegram.chat(), "caption": text(d, monday, allowed)[:1024]},
                      files={"document": ("instagram-growth.xlsx", workbook(d))}, timeout=120)
        if monday == finished:
            d["reported"] = monday.isoformat()
        save(d)
    log.info("numbers stored%s", "" if allowed else ", but the token may not read reach and shares")


def check() -> bool:
    """Which numbers can the token read? Says yes or no, never the numbers."""
    token = _token()
    uid = user_id(token)
    today = datetime.now(TZ).date()
    newest = media(token, uid)
    good = True
    for name, fn in (("followers", lambda: _get(token, uid, fields="followers_count")["followers_count"] is not None),
                     ("account reach and shares", lambda: account_numbers(token, uid, today - timedelta(days=6), today)),
                     ("video reach and shares", lambda: video_numbers(token, newest[-1]["id"]))):
        try:
            got = fn()
            print(f"OK       {name}" + (": " + ", ".join(sorted(got)) if isinstance(got, dict) else ""))
        except ApiError as ex:
            good = False
            print(f"PROBLEM  {name}: {ex}")
    return good


def main():
    logging.basicConfig(level=logging.INFO, format="%(name)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(prog="paperbot.growth")
    p.add_argument("--now", action="store_true")
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    try:
        if a.check:
            sys.exit(0 if check() else 1)
        run(a.now)
    except Exception as ex:
        # KeyError and the like could quote private data, so only our own messages are printed
        why = str(ex) if isinstance(ex, (ApiError, RuntimeError)) else ""
        log.error("%s %s", type(ex).__name__, why)
        if not a.check and (a.now or datetime.now(TZ).weekday() == 1):   # tell the owner on report days, not every day
            try:
                telegram.say(f"The Instagram growth report failed ({type(ex).__name__}). {why}".strip())
            except (ApiError, KeyError):
                pass
        sys.exit(1)


if __name__ == "__main__":
    main()
