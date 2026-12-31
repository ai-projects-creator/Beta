"""python -m paperbot make auto|duel|trade|event|story|weekly|changes|monthly|daily [--date YYYY-MM-DD] [--preview out.mp4]
python -m paperbot script duel|trade|story|weekly|changes|monthly|daily [--date YYYY-MM-DD]      (only write and print the script)
python -m paperbot post
python -m paperbot check      (are all keys in place and working?)"""
from __future__ import annotations

import argparse
import logging
import os
import re
import secrets
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import board, instagram, market, sheet, sound, story, telegram, tiktok, voice
from .net import ApiError
from .state import SITE, State

log = logging.getLogger("paperbot")
TZ = ZoneInfo("CET")
GAP_MINUTES = 14  # between two videos, however often the job runs
NY = ZoneInfo("America/New_York")
BY_HAND = {"month-2026-12"}  # made and posted by hand: the story of the first month
KEEP_DAYS = 3  # an unanswered or finished video is removed after this


def today() -> date:
    return datetime.now(TZ).date()


def told(st: State) -> set:
    """Trades and headlines that a video has told already."""
    return {v["subject"] for v in st.videos.values() if v.get("subject")} | set(st.d.get("told", []))


def find_facts(kind: str, day: str | None, raw: dict, seen: set | None = None) -> dict | None:
    if kind == "monthly":  # on the last day of the month, or shortly after it
        d = date.fromisoformat(day) if day else today() if today() == market.month_end(today()) else today() - timedelta(days=3)
        if not day and today().day > 3 and today() != market.month_end(today()):
            return None
        return sheet.monthly_facts(raw, d.isoformat(), wait_for_blog=not day and d == today())
    if kind == "changes":
        return sheet.changes_facts(raw, day or today().isoformat())
    if kind == "weekly":
        return sheet.weekly_facts(raw, day or today().isoformat(), sheet.news_log())
    day = day or datetime.now(NY).date().isoformat()
    if kind == "story":
        return sheet.story_facts(sheet.news_log(), day, seen)
    if kind in ("trade", "event"):
        return sheet.trade_facts(raw, day, seen, kind == "event", sheet.news_log())
    return (sheet.duel_facts if kind == "duel" else sheet.daily_facts)(raw, day)


def plan(st: State, raw: dict, now: datetime | None = None) -> list[str]:
    """The kinds of video that may be made now, first choice first. At most one automatic video per New York day.
    Saturday: the week. Sunday: what changed. On trading days, after the robots' own log is in: the month's last day gets the
    monthly overview, then anything big that happened, then Tuesday's face-off and Thursday's trade or headline."""
    now = now or datetime.now(ZoneInfo("UTC"))
    d = now.astimezone(NY).date()
    if any(v["status"] != "skipped" and datetime.fromtimestamp(v["made"], NY).date() == d for v in st.videos.values()):
        return []
    if d.weekday() >= 5:
        return [["weekly", "changes"][d.weekday() - 5]] if now.astimezone(ZoneInfo("UTC")).date() == d and now.hour >= 8 else []
    if not any(r["Date"] == d.isoformat() for r in raw["blog"]):
        return []
    month = d if d == market.month_end(d) else d - timedelta(days=3)
    if d == month and f"month-{d.isoformat()[:7]}" in BY_HAND:
        return []
    monthly = (d == market.month_end(d) or d.day <= 3) and f"month-{month.isoformat()[:7]}" not in {*st.videos, *BY_HAND}
    return ["monthly"] * monthly + ["event"] + {1: ["duel", "story"], 3: ["trade", "story"]}.get(d.weekday(), [])


def recent_colors(st: State) -> list[str]:
    """Opening colours of the videos that were or will be posted, oldest first (the first ones were red)."""
    vs = [v for v in st.videos.values() if v["status"] in ("approved", "waiting", "posted")]
    return [v.get("color", "#e5482d") for v in sorted(vs, key=lambda v: v["made"])]


class NothingChanged(Exception):
    """The week had no change to the system, so there is no video to make."""


def recent_hooks(st: State) -> list[str]:
    vs = sorted(st.videos.values(), key=lambda v: v["made"])
    return [v["hook"] for v in vs if v.get("hook")][-10:]


def next_opening(st: State, kind: str) -> str:
    """The style of opening that this kind of video has used least. The weekly and the changes have an opening of their own."""
    if kind not in ("daily", "trade", "duel", "story"):
        return ""
    used = [v["traits"].get("opening") for vid, v in st.videos.items()
            if v.get("traits") and v["status"] in ("approved", "posted") and v["traits"].get("kind") == kind]
    return min(story.OPENINGS, key=used.count)


def produce(facts: dict, out: str, opener: str, earlier: list[str], opening: str = "") -> tuple[story.Script, bool, list[str], int]:
    import soundfile as sf

    from . import render
    script, by_claude = story.write(facts, earlier=earlier, opening=opening)
    if isinstance(script, story.Changes) and not script.changes:
        raise NothingChanged
    b = board.build(facts, script, opener)
    vo = voice.speak(b, voice=os.environ.get("VOICE") or "am_michael")
    with tempfile.TemporaryDirectory() as d:
        wav = str(Path(d) / "mix.wav")
        sf.write(wav, sound.mix(b, vo, voice.SR), sound.S)
        render.video(b, wav, out)
    return script, by_claude, story.reasons_to_hold(script, facts) + render.check(out), board.cover_ms(b)


def auto_post() -> bool:
    """Automatic posting is the default. Set the variable AUTO_POST to false to approve each video instead."""
    return os.environ.get("AUTO_POST", "").strip().lower() != "false"


def script(kind: str, day: str | None):
    """Prints a script made by the real writer, for a look before anything is drawn or posted."""
    if day == "sample":   # invented trades, see sample.py
        from . import sample
        sheet.news_log = lambda: []
        facts = find_facts(kind, sample.DAY.get(kind, sample.LAST), sample.RAW, set())
    else:
        facts = find_facts(kind, day, sheet.load())
    if facts:
        s, by_claude = story.write(facts)
        print(story.hide(f"SCRIPT {facts['id']} {facts['kind']} {'claude' if by_claude else 'template'} {s.model_dump_json()}"), flush=True)


def make(kind: str, day: str | None, preview: str | None):
    st = State()
    raw = sheet.load()
    if kind == "auto":
        kind = next((k for k in plan(st, raw) if (f := find_facts(k, None, raw, told(st))) and f["id"] not in st.videos), "")
        log.info("plan for now: %s", kind or "no video")
    facts = find_facts(kind, day, raw, told(st)) if kind else None
    if not facts:
        log.info("nothing new to make")
        return
    opener = board.next_opener(recent_colors(st))
    if preview:
        s, by_claude, hold, _ = produce(facts, preview, opener, recent_hooks(st))
        print(("Script by Claude" if by_claude else "Template script") + "\n" + story.hide("\n".join(story.spoken_lines(s))))
        print("Would be held back: " + story.hide("; ".join(hold)) if hold else "Passes every check")
        return
    vid = facts["id"]
    if vid in st.videos and not day:
        log.info("%s already made", vid)
        return
    SITE.mkdir(parents=True, exist_ok=True)
    name = f"{vid}-{secrets.token_hex(4)}.mp4"
    if st.videos.get(vid, {}).get("status") == "posted" or st.videos.get(vid, {}).get("container"):
        log.info("%s is already on Instagram or on its way", vid)
        return
    opening = next_opening(st, facts["kind"])
    try:
        s, by_claude, hold, cover = produce(facts, str(SITE / name), opener, recent_hooks(st), opening)
    except NothingChanged:
        log.info("nothing changed this week, so no video")
        st.videos[vid] = {"status": "skipped", "made": time.time()}
        st.save()
        return
    old = st.videos.get(vid, {}).get("file")
    if old and old != name:
        (SITE / old).unlink(missing_ok=True)
    auto = auto_post()
    caption = story.full_caption(s)
    if "story_of_the_day" in facts and (extra := sheet.DAY_NOTES[facts["date"]].get("caption_note")):
        first, _, rest = caption.partition("\n\n")
        caption = f"{first}\n\n{extra}\n\n{rest}"[:2200]
    st.videos[vid] = {"status": "held" if hold else "approved" if auto else "waiting", "file": name, "caption": caption, "made": time.time(),
                      "color": opener, "cover": cover, "hook": story.hook(s),
                      "traits": {"kind": facts["kind"], "opening": opening if by_claude else "template",
                                 "words": sum(len(x.split()) for x in story.spoken_lines(s))}}
    subject = getattr(s, "trade_id", "") or facts.get("story", {}).get("headline", "")
    if subject:
        st.videos[vid]["subject"] = subject
        st.d["told"] = [*st.d.get("told", []), subject][-60:]
    st.save()
    note = "" if by_claude else "\u26a0\ufe0f Claude could not write this one, so it uses the plain template.\n\n"
    if hold:
        note = f"\U0001F6D1 Held back, not posted: {'; '.join(hold)[:500]}\n\n"
    try:
        telegram.send_video(str(SITE / name), vid, note + caption, buttons=not auto and not hold)
    except ApiError as ex:  # the copy for the owner is a courtesy; it must not stop an approved video
        if hold or not auto:
            raise
        log.warning("%s", ex)


def due(st: State, raw: dict) -> list[str]:
    """The video that could be made now but is not there yet. GitHub skips scheduled runs, so every posting run looks."""
    now, asked = time.time(), st.d.setdefault("asked", {})
    for kind in plan(st, raw):
        try:
            f = find_facts(kind, None, raw, told(st))
        except Exception as ex:  # one unreadable tab must not hide the others
            log.warning("%s: %s", kind, type(ex).__name__)
            continue
        if not f or f["id"] in st.videos:
            continue
        a = asked.setdefault(f["id"], {"n": 0, "at": 0})
        for k in sorted(asked, key=lambda k: asked[k]["at"])[:-20]:
            del asked[k]
        if a["n"] < 5 and now - a["at"] > 50 * 60:
            asked[f["id"]] = {"n": a["n"] + 1, "at": now}
            return [kind]
        if a["n"] < 5:   # it is being made right now
            return []
    return []


def _may_post(st: State, vid: str) -> bool:
    """One video a day, by New York's date. Extra videos made by hand (update-...) don't have to wait."""
    today_ny = datetime.now(NY).date()
    return vid.startswith("update-") or not any(datetime.fromtimestamp(v["posted_at"], NY).date() == today_ny for v in st.videos.values() if v.get("posted_at"))


def post():
    st = State()
    had = st.token()  # also drops a stored token that belongs to an older secret
    try:
        if instagram.refreshable(had) and st.token_age_days() > 7:
            try:
                st.keep_token(instagram.refresh(had))
            except ApiError as ex:  # a token younger than 24 hours can't be refreshed yet
                log.warning("%s", ex)
        taps = []
        if not auto_post():
            taps, st.d["offset"] = telegram.taps(st.d["offset"])
        for action, vid in taps:
            v = st.videos.get(vid)
            if v and v["status"] == "waiting":
                v["status"] = "approved" if action == "post" else "skipped"
                if action == "skip":
                    telegram.say(f"Skipped the video for {vid}.")
        # one per run, oldest first, so that several finished videos reach followers spaced out
        ready = sorted((v["made"], vid) for vid, v in st.videos.items() if v["status"] == "approved" and _may_post(st, vid))
        last = max((v.get("posted_at", 0) for v in st.videos.values()), default=0)
        if ready and time.time() - last >= GAP_MINUTES * 60:
            _publish(st, ready[0][1], st.videos[ready[0][1]])
        try:
            tiktok.run(st)
        except Exception as ex:  # TikTok must never get in the way of Instagram
            log.warning("TikTok: %s", type(ex).__name__)
        _tidy(st)
    finally:
        st.save()


def with_blog(caption: str, vid: str) -> str:
    """Adds the address of the blog post, week or month this video belongs to, after the first paragraph. Falls back to the front
    page if that page isn't online yet. Addresses can't be tapped in a description, so it names the link in the bio too."""
    m = re.fullmatch(r"(week-)?(\d{4}-\d\d-\d\d)(-trade|-changes|-story|-duel)?", vid)
    page = f"{'weeks' if m[1] else 'posts'}/{m[2]}/" if m else f"months/{vid[6:]}/" if re.fullmatch(r"month-\d{4}-\d\d", vid) else ""
    if vid.startswith("update-"):   # a story next to the one of the day
        page = next((f"posts/{p.name}/" for p in [*(SITE / "posts").glob(vid[7:] if vid[17:] else "-"), *sorted((SITE / "posts").glob(f"{vid[7:]}-*"))]), "")
    if page and not (SITE / page / "index.html").exists():
        page = ""
    url = f"{os.environ['PAGES_URL'].rstrip('/').removeprefix('https://')}/{page}"
    first, _, rest = caption.partition("\n\n")
    out = f"{first}\n\n{'Read the full story' if page else 'Read the stories'} on our blog: link in bio, or {url}\n\n{rest}".strip()
    return caption if "on our blog: " in caption or len(out) > 2200 else out


def _publish(st: State, vid: str, v: dict):
    tok = st.token()
    try:
        uid = instagram.user_id(tok)
        if not v.get("container"):
            url = f"{os.environ['PAGES_URL'].rstrip('/')}/{v['file']}"
            if not online(url) and time.time() - v["made"] < 12 * 3600:
                log.info("%s is not online yet, trying again later", v["file"])
                return
            if not online(url):
                raise ApiError("Video address", None, "the video is not online yet (is GitHub Pages switched on?)")
            v["caption"] = with_blog(v["caption"], vid)
            v["container"] = instagram.create(tok, uid, url, v["caption"], v.get("cover", 0))
            st.save()
        code = instagram.wait_ready(tok, v["container"])
        if code == "PUBLISHED":  # an earlier run posted it but never heard back
            v.update(status="posted", posted_at=time.time())
            telegram.say(f"Posted the video for {vid}.")
            return
        if code in ("ERROR", "EXPIRED"):
            v.pop("container")
            raise ApiError("Instagram processing", None, code)
        if code != "FINISHED":
            return  # still processing: the next run picks it up
        media = instagram.publish(tok, uid, v["container"])
        v.update(status="posted", posted_at=time.time())
        st.save()
        warn = "" if instagram.labelled(tok, media) else "\n\u26a0\ufe0f I could not confirm the AI label. Please check the post."
        telegram.say(f"Posted the video for {vid}. {instagram.link(tok, media)}".strip() + warn)
    except ApiError as ex:
        v["tries"] = v.get("tries", 0) + 1
        log.warning("%s", ex)
        if v["tries"] >= 4:
            v["status"] = "failed"
            hint = " The Instagram token has expired or was withdrawn: create a new one and update the INSTAGRAM_TOKEN secret." \
                if ex.status in (401, 403) or "access token" in str(ex).lower() else ""
            telegram.say(f"Could not post the video for {vid}: {ex}{hint}")


def online(url: str) -> bool:
    import requests
    try:
        return requests.head(url, timeout=20, allow_redirects=True).status_code == 200
    except requests.RequestException:
        return False


def _tidy(st: State):
    for vid, v in list(st.videos.items()):
        if v["status"] == "posted" and v.get("file") and not tiktok.wanted(st, vid, v):  # Instagram has its own copy by now
            (SITE / v.pop("file")).unlink(missing_ok=True)
        if time.time() - v["made"] > KEEP_DAYS * 86400:
            if v["status"] == "waiting":
                v["status"] = "expired"
            if v["status"] != "approved" and v.get("file"):
                (SITE / v.pop("file")).unlink(missing_ok=True)
    for vid in sorted(st.videos, key=lambda k: st.videos[k]["made"])[:-60]:
        del st.videos[vid]


def check() -> bool:
    """Tries every key once and says in plain words what works. Prints no secrets and posts nothing."""
    def sheet_ok():
        return (f"newest blog post {max(r['Date'] for r in sheet.fetch('Daily Blog'))}, S&P 500 last week "
                f"{market.sp500(today() - timedelta(7), max(d for i in range(2, 8) if market.is_open(d := today() - timedelta(i))))}%")

    def claude_ok():
        import anthropic
        anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"]).models.retrieve(story.MODEL)
        return "key works"

    def telegram_ok():
        telegram.say("\u2705 The video maker can reach you here.")
        return "test message sent"

    def instagram_ok():
        instagram.user_id(State().token())
        return "account found"

    def names_ok():
        n = len([w for w in os.environ["BANNED_WORDS"].split(",") if w.strip()])
        return f"{n} blocked names"
    def tiktok_ok():
        return f"will post to {tiktok.channel()[2]}"
    good = True
    extra = [("TikTok (Buffer)", "BUFFER_API_KEY", tiktok_ok)] if os.environ.get("BUFFER_API_KEY", "").strip() else []
    for name, key, fn in (("Sheet", "SHEET_ID", sheet_ok), ("Blocked names", "BANNED_WORDS", names_ok),
                          ("Claude", "ANTHROPIC_API_KEY", claude_ok), ("Telegram", "TELEGRAM_BOT_TOKEN", telegram_ok),
                          ("Instagram", "INSTAGRAM_TOKEN", instagram_ok), *extra):
        if not os.environ.get(key, "").strip():
            good, line = False, f"MISSING  {name}: the secret {key} is not set"
        else:
            try:
                line = f"OK       {name}: {fn()}"
            except ApiError as ex:
                good, line = False, f"PROBLEM  {name}: {ex}"
            except Exception as ex:
                good, line = False, f"PROBLEM  {name}: {type(ex).__name__}"
        print(line)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
                f.write(f"- {line}\n")
    return good


def main():
    logging.basicConfig(level=logging.INFO, format="%(name)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(prog="paperbot")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("make", "script"):
        m = sub.add_parser(name)
        m.add_argument("kind", choices=["auto"] * (name == "make") + ["duel", "trade", "event", "story", "weekly", "changes", "monthly", "daily"])
        m.add_argument("--date")
        if name == "make":
            m.add_argument("--preview", help="only write this file; no Telegram, no state")
    sub.add_parser("post")
    sub.add_parser("check")
    sub.add_parser("due")
    a = p.parse_args()
    if a.cmd == "check":
        sys.exit(0 if check() else 1)
    if a.cmd == "due":
        st = State()
        print(" ".join(due(st, sheet.load())))
        st.save()
        return
    if a.cmd == "script":
        script(a.kind, a.date or None)
        return
    try:
        make(a.kind, a.date or None, a.preview) if a.cmd == "make" else post()
    except Exception as ex:
        log.error("%s: %s", type(ex).__name__, story.hide(ex))
        if os.environ.get("TELEGRAM_BOT_TOKEN") and a.cmd == "make" and not a.preview:
            try:
                telegram.say(f"The {a.kind} video failed ({type(ex).__name__}). It will be tried again at the next run.")
            except ApiError:
                pass
        sys.exit(1)


if __name__ == "__main__":
    main()
