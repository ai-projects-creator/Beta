"""Draws the whole blog as static pages from the stored posts. The same posts always give the same files."""
from __future__ import annotations

import json
import os
import re
import shutil
from datetime import date, datetime, time, timedelta, timezone
from email.utils import format_datetime
from html import escape
from pathlib import Path

from . import market, picture
from .state import SITE

HERE = Path(__file__).parent
NAME = "Project Beta"
TAGLINE = "Three AI robots trade the news with paper money. An AI writes down what happens."
TIKTOK = "https://www.tiktok.com/@projectbetaaitrading"
EMAIL = "betaaiprojects@gmail.com"
NOTICE = "Paper money for now, until the AI proves itself: no real trades. Not financial advice."
FONTS = {"bowlby.woff2": "bowlby-one-latin-400-normal.woff2", "archivo.woff2": "archivo-latin-wght-normal.woff2"}


def base() -> str:
    return (os.environ.get("PAGES_URL") or "https://ai-projects-creator.github.io/Beta").rstrip("/")


def instagram() -> str:
    return "https://www.instagram.com/" + (os.environ.get("HANDLE") or "@projectbetaaitrading").lstrip("@") + "/"


def esc(s) -> str:
    return escape(str(s), quote=True)


def rich(s: str) -> str:
    """**bold**, and [links](../inside/) to other pages of the blog."""
    s = re.sub(r"\[([^\]]+)\]\((\.\./[\w./-]+)\)", r'<a href="\2">\1</a>', esc(s))
    s = re.sub(rf"\[([^\]]+)\]\({re.escape(TIKTOK)}\)", rf'<a href="{TIKTOK}" rel="noopener">\1</a>', s)
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s).replace("**", "")


def long(d: date) -> str:
    return f"{d.strftime('%A')} {d.day} {d.strftime('%B %Y')}"


MINUS = "\u2212"


def money(v: float) -> str:
    return ("+" if v > 0 else "\u2212" if v < 0 else "") + f"${abs(v):,.2f}"


def result(v: float) -> str:
    return f'<span class="{"up" if v > 0 else "down" if v < 0 else ""}">{money(v)}</span>'


def held(m: int) -> str:
    return f"{m} min" if m < 120 else f"{m / 60:.1f} hours" if m < 2880 else f"{round(m / 1440)} days"


def address(p: dict) -> str:
    """The address of a post: its date, and more for a story next to that day's own one."""
    return p.get("key", p["date"])


def day_label(p: dict) -> str:
    if p.get("label"):
        return esc(p["label"])
    d = date.fromisoformat(p["date"])
    return f"Day {market.day_number(d)}" if p["open"] else "Before the start" if d < market.FIRST_DAY else "Market closed"


def sources(s: str) -> str:
    names = {"wsj": "WSJ", "cnbc": "CNBC", "nyt": "NYT", "ft": "FT", "sec": "SEC", "prnewswire": "PR Newswire", "marketwatch": "MarketWatch"}
    k = s.split("_")[0]
    return names.get(k, k.capitalize())


# --- tables

def _table(cls: str, caption: str, head: list[tuple[str, bool]], rows: list[str]) -> str:
    th = "".join(f'<th scope="col"{" class=n" if n else ""}>{esc(h)}</th>' for h, n in head)
    return (f'<div class="table" tabindex="0" role="region" aria-label="{esc(caption or "Table")}"><table class="{cls}">{f"<caption>{esc(caption)}</caption>" if caption else ""}'
            f"<thead><tr>{th}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>")


def _opened(t: dict) -> str:
    if not t.get("opened"):
        return f'{t["entered"]} New York time'
    d = date.fromisoformat(t["opened"])
    return f'opened on {d.day} {d.strftime("%B")}'


def trades(p: dict) -> str:
    rows = []
    for t in p["trades"]:
        link = t["link"] if t["link"].startswith("https://") else ""
        head = f'<a href="{esc(link)}" rel="nofollow noopener">{esc(t["headline"])}</a>' if link else esc(t["headline"])
        end = (f'<td data-l="Held">{held(t["minutes"])}</td><td data-l="Ended by">{esc(t["why"])}</td><td class="n" data-l="Result">{result(t["pnl"])}</td>'
               if t.get("pnl") is not None else '<td data-l="Held">Still open</td><td></td><td class="n"></td>')
        sure = f' The AI was {t["confidence"]:g}% sure.' if t["confidence"] is not None else ""
        if t.get("chance_over_5_days_pct") is not None:
            sure = f' Chance used by the robot, over 5 trading days: {t["chance_over_5_days_pct"]:g}%.{sure}'
        rows.append(f'<tr><td><strong>{esc(t["company"])}</strong><small>{esc(t["robot"])}{", bet on a fall" if t.get("side") == "short" else ""}, {_opened(t)}</small></td>'
                    f'<td>{head}<small>{esc(sources(t["source"]))}.{sure}</small></td>{end}</tr>')
    return _table("trades", "The trades of the day, in paper money after costs",
                  [("Stock", 0), ("The headline", 0), ("Held", 0), ("Ended by", 0), ("Result", 1)], rows) if rows else ""


def robots(p: dict) -> str:
    new = _new_team(p)   # longer names, so one column less on a phone
    rows = [f'<tr><th scope="row">{esc(r["robot"])}</th>{"" if new else f"""<td class="n">{r["today"]["trades"]}</td>"""}<td class="n">{result(r["today"]["pnl"])}</td>'
            f'<td class="n">{r["since_start"]["trades"]}</td><td class="n">{result(_since(p, r))}</td></tr>' for r in p["robots"]]
    return _table("", f"The robots since {new}, closed trades in paper money after costs" if new else "The robots so far, in paper money after costs",
                  [("Robot", 0), *([] if new else [("Trades today", 1)]), ("Result today", 1), ("All trades", 1), ("Result so far", 1)], rows)


def still_open(p: dict) -> str:
    rows = [f'<tr><td><strong>{esc(t["company"])}</strong><small>{esc(t["robot"])}{", bet on a fall" if t["side"] == "short" else ""}</small></td>'
            f'<td>{(d := date.fromisoformat(t["opened"])).day} {d.strftime("%B")}</td><td class="n">{t["trading_day_number"]}</td><td class="n">{result(t["pnl_so_far"])}</td></tr>' for t in p.get("still_open", [])]
    return _table("", "Still open, in paper money: not finished, so not a result yet",
                  [("Stock", 0), ("Since", 0), ("Trading day", 1), ("So far", 1)], rows) if rows else ""


def _new_team(p: dict) -> str:
    """The robots of today are counted from their first day on; the totals of the project go further back."""
    if not p.get("robots_since"):
        return ""
    d = date.fromisoformat(p["robots_since"])
    return f"{d.day} {d.strftime('%B')}"


def _since(p: dict, r: dict) -> float:
    """If one robot made every trade, its total is the total in the text, to the cent."""
    s = p["since_start"]
    return s["pnl"] if r["since_start"]["trades"] == s["trades"] else r["since_start"]["pnl"]


def funnel(p: dict) -> str:
    top = max((r["count"] for r in p["funnel"]), default=0) or 1
    rows = [f'<tr><th scope="row">{esc(r["label"])}</th><td class="n">{r["count"]:,}</td><td class="bar"><i style="width:{r["count"] / top * 100:.1f}%"></i></td></tr>'
            for r in p["funnel"]]
    return _table("", "What happened to the day's headlines", [("", 0), ("Headlines", 1), ("", 0)], rows) if rows else ""


def own(rows: list[list[str]]) -> str:
    """A table written in the text itself."""
    head, *body = rows
    n = [all(re.fullmatch(r"[\d,.]+", r[i]) for r in body) for i in range(len(head))]
    cells = lambda r: "".join(f'<td class="n">{esc(c)}</td>' if n[i] else f"<td>{esc(c)}</td>" for i, c in enumerate(r) if i)
    return _table("own", "", list(zip(head, n)), [f'<tr><th scope="row">{esc(r[0])}</th>{cells(r)}</tr>' for r in body])


TABLES = {"trades": trades, "open": still_open, "robots": robots, "funnel": funnel}


# --- parts of pages

def video(v: dict, title: str) -> str:
    return (f'<div class="video"><button data-video="{esc(v["link"])}" data-title="{esc(title)}">Play</button><div><strong>{esc(title)}</strong>'
            f'<small>Playing it loads Instagram, which may set cookies and sees your IP address. <a href="{esc(v["link"])}" rel="noopener">Open on Instagram</a></small></div></div>')


def page(path: str, title: str, about: str, body: str, image: str = "og.png", kind: str = "website", extra: str = "") -> None:
    up = "../" * path.count("/")
    url = f"{base()}/{path.removesuffix('index.html')}"
    full = title if title.startswith(NAME) else f"{title} | {NAME}"
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(full)}</title><meta name="description" content="{esc(about)}"><link rel="canonical" href="{url}">
<meta property="og:type" content="{kind}"><meta property="og:site_name" content="{NAME}"><meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(about)}"><meta property="og:url" content="{url}"><meta property="og:image" content="{base()}/{image}">
<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="{up}icon.svg" type="image/svg+xml"><link rel="alternate" type="application/rss+xml" title="{NAME}" href="{up}feed.xml">
<link rel="preload" href="{up}web/bowlby.woff2" as="font" type="font/woff2" crossorigin><link rel="stylesheet" href="{up}web/site.css">
<script src="{up}web/site.js" defer></script>{extra}</head><body>
<a class="skip" href="#main">Skip to the content</a>
<header class="top"><div class="wrap"><a class="logo" href="{up or './'}">{NAME}</a><nav aria-label="Main"><a href="{up or './'}#posts">Posts</a><a href="{up}about/">How it works</a><a href="{instagram()}" rel="noopener">Instagram</a><a href="{TIKTOK}" rel="noopener">TikTok</a></nav></div></header>
<main id="main">{body}</main>
<footer><div class="wrap"><p><strong>{NOTICE}</strong> One experiment with few trades proves nothing, so please don't trade on it.</p>
<p>The texts, pictures and videos are made and published by AI, without a person approving each one. Mistakes can happen: tell us in the comments on <a href="{instagram()}" rel="noopener">Instagram</a>.</p>
<p><a href="{up}about/">How it works</a> &nbsp; <a href="{up}about/#privacy">Privacy</a> &nbsp; <a href="{up}feed.xml">RSS feed</a></p></div></footer></body></html>
"""
    _write(path, html)


def _write(path: str, text: str):
    f = SITE / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)


def _img(p: dict, up: str, lazy: bool = True) -> str:
    return (f'<div class="cutout"><img src="{up}posts/{address(p)}/picture.png" alt="{esc(p["picture"]["alt"])}" width="1200" height="630"'
            f'{" loading=lazy" if lazy else ""}></div>')


def _monday(p: dict) -> date:
    d = date.fromisoformat(p["date"])
    return d - timedelta(days=d.weekday())


def chart(posts: list[dict]) -> str:
    pts = [(date.fromisoformat(p["date"]), p["since_start"]["pnl"]) for p in posts if p["open"] and "key" not in p]
    if len(pts) < 3:
        return ""
    w, h, left, right, top, bottom = 640, 260, 60, 92, 18, 40
    lo, hi = min(0, *(v for _, v in pts)), max(0, *(v for _, v in pts))
    step = next(s for s in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10 ** 9) if (hi - lo) / s <= 5)
    lo, hi = -step * -(lo // step), step * -(-hi // step)
    hi = hi if hi > lo else lo + step
    x = lambda i: left + i / (len(pts) - 1) * (w - left - right)
    y = lambda v: top + (hi - v) / (hi - lo) * (h - top - bottom)
    out, v = [], lo
    while v <= hi:
        out.append(f'<line x1="{left}" x2="{w - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{"#8b857a" if v == 0 else "#e4dccb"}"/>'
                   f'<text x="{left - 8}" y="{y(v) + 5:.1f}" text-anchor="end">{"\u2212" if v < 0 else ""}${abs(v):,.0f}</text>')
        v += step
    out.append('<path d="M' + " L".join(f"{x(i):.1f} {y(v):.1f}" for i, (_, v) in enumerate(pts)) + '" fill="none" stroke="#1c1a17" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>')
    wide = (w - left - right) / (len(pts) - 1)
    for i, (d, v) in enumerate(pts):
        last = i == len(pts) - 1
        dot = f'<circle class="dot" cx="{x(i):.1f}" cy="{y(v):.1f}" r="{5 if last or len(pts) < 25 else 0}" fill="#1c1a17" stroke="#fffdf7" stroke-width="2"/>'
        out.append(f'<g><title>{d.day} {d.strftime("%b")}: {money(v)}</title><rect class="hit" x="{x(i) - wide / 2:.1f}" y="{top}" width="{wide:.1f}" height="{h - top - bottom}"/>{dot}</g>')
    out.append(f'<text class="end" x="{x(len(pts) - 1) + 11:.1f}" y="{y(pts[-1][1]) + 5:.1f}">{money(pts[-1][1])}</text>')
    for i, a in ((0, "start"), (len(pts) - 1, "end")):
        out.append(f'<text x="{x(i):.1f}" y="{h - 8}" text-anchor="{a}">{pts[i][0].day} {pts[i][0].strftime("%b")}</text>')
    return (f'<figure class="chart"><svg viewBox="0 0 {w} {h}" role="img" aria-label="Result of all robots together since the start, now {money(pts[-1][1])}">'
            f'{"".join(out)}</svg><figcaption>All robots together, after costs, day by day. The tables in each post have the numbers.</figcaption></figure>')


# --- pages

def _text(p: dict, vids: str) -> str:
    """The sections of a story, with its videos after the first one."""
    text = []
    for i, s in enumerate(p["sections"]):
        if s["heading"]:
            text.append(f"<h2>{esc(s['heading'])}</h2>")
        for b in s["blocks"]:
            if "p" in b:
                text.append(f"<p>{rich(b['p'])}</p>")
            elif "ul" in b:
                text.append("<ul>" + "".join(f"<li>{rich(x)}</li>" for x in b["ul"]) + "</ul>")
            else:
                text.append(own(b["rows"]) if "rows" in b else TABLES[b["table"]](p))
        if not i:
            text.append(vids)
    return "".join(text)


def _short(p: dict) -> str:
    return f'<div class="short"><h2>The short version</h2><ul>{"".join(f"<li>{rich(x)}</li>" for x in p["short"])}</ul></div>'


def _sources(p: dict) -> str:
    """Where the numbers of others come from. Only stories kept as files have them."""
    links = "".join(f'<li><a href="{esc(u)}" rel="noopener">{esc(t)}</a></li>' for t, u in p.get("sources", []) if u.startswith("https://"))
    return f'<div class="text"><h2>Where the numbers come from</h2><ul>{links}</ul></div>' if links else ""


def _quote(p: dict) -> str:
    return f'<div class="cutout"><div class="quote"><p>{esc(p["takeaway"])}</p><button data-share="{esc(p["takeaway"])}">Share this story</button></div></div>'


def _ld(p: dict, path: str, **more) -> str:
    data = {"@context": "https://schema.org", "@type": "BlogPosting", "headline": p["title"], "description": p["summary"], **more,
            "image": f"{base()}/{path}picture.png", "url": f"{base()}/{path}",
            "author": {"@type": "Organization", "name": f"{NAME} AI"}, "publisher": {"@type": "Organization", "name": NAME}}
    return '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("<", "\\u003c") + "</script>"


def guide_page(g: dict, after: dict | None, videos: dict):
    path = f"start/{g['slug']}/"
    vids = video(videos[g["video"]], "The same in a short video") if g["video"] in videos else ""
    more = f'<a href="../{after["slug"]}/"><span>Read next</span>{esc(after["title"])}</a>' if after else '<a href="../../#posts"><span>Read next</span>The daily stories</a>'
    page(path + "index.html", g["title"], g["summary"], f"""<article class="wrap"><header class="read"><p class="meta"><b>Start here</b></p>
<h1>{esc(g['title'])}</h1><p class="stand">{esc(g['standfirst'])}</p><p class="by">Written by AI. {NOTICE}</p></header>
<figure class="wide"><div class="cutout"><img src="picture.png" alt="{esc(g['picture']['alt'])}" width="1200" height="630"></div><figcaption>Picture made by AI.</figcaption></figure>
<div class="read">{_short(g)}<div class="text">{_text(g, vids)}</div>{_quote(g)}</div>
<nav class="read more" aria-label="Read next">{more}</nav></article>""", path + "picture.png", "article", _ld(g, path))


def post_page(p: dict, before: dict | None, after: dict | None, videos: dict, weeks: set[date], start: str = ""):
    d = date.fromisoformat(p["date"])
    vids = "".join(video(videos[k], t) for k, t in ((p["date"], "The day in a short video"), (f'{p["date"]}-trade', "Trade of the day, in a short video"),
                                                         (f'{p["date"]}-story', "The big story, in a short video"), (f'{p["date"]}-duel', "The robots face off, in a short video")) if k in videos and "key" not in p)
    if p.get("video") in videos:
        vids += video(videos[p["video"]], "The same in a short video")
    made = date.fromisoformat(p["published"])
    late = (f"This story was published later, not at the time. It covers {long(d)} and was written on {long(date.fromisoformat(p.get("written", p["published"])))} from the AI's own log of that day. "
            if made > d + timedelta(days=1) else "")
    week = f' This day is part of <a href="../../weeks/{_monday(p)}/">week {market.week_number(_monday(p))}</a>.' if _monday(p) in weeks else ""
    more = "".join(f'<a href="../{address(q)}/"><span>{t}</span>{esc(q["title"])}</a>' for q, t in ((before, "The same day" if before and before["date"] == p["date"] else "The day before"), (after, "The same day" if after and after["date"] == p["date"] else "What happened next")) if q)
    body = f"""<article class="wrap"><header class="read"><p class="meta"><b>{day_label(p)}</b> &nbsp; <time datetime="{p['date']}">{long(d)}</time></p>
<h1>{esc(p['title'])}</h1><p class="stand">{esc(p['standfirst'])}</p><p class="by">Written by AI. {NOTICE}</p></header>
<figure class="wide">{_img(p, '../../', False)}<figcaption>Picture made by AI.</figcaption></figure>
<div class="read">{_short(p)}
<div class="text">{_text(p, vids)}</div>{_quote(p)}{_sources(p)}
<p>{start}A new story appears after every trading day. <a href="{instagram()}" rel="noopener">Follow Project Beta on Instagram</a> for the short videos.</p>
<p class="note">{late}{week.strip()}</p></div>
<nav class="read more" aria-label="More posts">{more}</nav></article>"""
    if not late and not week:
        body = body.replace('<p class="note"></p>', "")
    page(f"posts/{address(p)}/index.html", p["title"], p["summary"], body, f"posts/{address(p)}/picture.png", "article",
         _ld(p, f"posts/{address(p)}/", datePublished=p["published"], about=f"Paper trading on {p['date']}"))


def steady(days: list[dict]) -> str:
    """How even the results were: trading days up and down, and the deepest fall from a high point, in closed trades."""
    r = [p["today"]["pnl"] for p in days if p["open"] and "key" not in p]
    if not r:
        return ""
    now = top = drop = 0.0
    for x in r:
        now += x
        top = max(top, now)
        drop = max(drop, top - now)
    n = lambda k, w: f"{k} {'day' if k == 1 else 'days'} {w}"
    up, down = sum(x > 0 for x in r), sum(x < 0 for x in r)
    fall = f" The biggest drop on the way was <strong>about ${drop:,.0f}</strong>." if drop >= 1 else ""   # cents could differ from the log's total by one
    return f"<h2>Was it steady?</h2><p><strong>{n(up, 'up')}, {n(down, 'down')}</strong> and {n(len(r) - up - down, 'without a result')}, counting the trades that were closed.{fall}</p>"


def versus(v: dict | None) -> str:
    """The robots next to the S&P 500 and to holding only Nvidia, in per cent."""
    if not v:
        return ""
    week, since = v.get("this_week_pct"), v["since_start_pct"]
    pct = lambda x: f'<td class="n"><span class="{"up" if x > 0 else "down" if x < 0 else ""}">{"+" if x > 0 else MINUS if x < 0 else ""}{abs(x):.2f}%</span></td>'
    rows = [f'<tr><th scope="row">{esc(k)}</th>{pct(week[k]) if week else ""}{pct(since[k])}</tr>' for k in since]
    d = date.fromisoformat(v["measured_from_the_close_of"]) + timedelta(days=1)
    return (_table("", "What if you had just waited?", [("", 0), *([("This week", 1)] if week else []), (f"Since {d.day} {d.strftime('%B')}", 1)], rows)
            + "<p>Open positions count at their last price. The S&amp;P 500 and holding only Nvidia are there to compare, not as a tip. The question here is whether a robot can be steady, not whether it wins every week.</p>")


def week_page(monday: date, posts: list[dict], videos: dict, compared: dict | None = None):
    posts = [p for p in posts if "key" not in p]
    n, days = market.week_number(monday), [p for p in posts if p["open"]]
    total, count = round(sum(p["today"]["pnl"] for p in days), 2), sum(p["today"]["trades"] for p in days)
    span = f"{monday.day} {monday.strftime('%B')} to {(monday + timedelta(days=4)).day} {(monday + timedelta(days=4)).strftime('%B %Y')}"
    rows = [f'<tr><th scope="row">{date.fromisoformat(p["date"]).strftime("%A")}</th><td><a href="../../posts/{address(p)}/">{esc(p["title"])}</a></td>'
            + (f'<td class="n">{p["today"]["trades"]}</td><td class="n">{result(p["today"]["pnl"])}</td></tr>' if p["open"] else '<td class="n" colspan="2">Market closed</td></tr>')
            for p in posts]
    names = [r["robot"] for r in posts[-1]["robots"]]
    per = [(x, [p["robots"][i]["today"] for p in days]) for i, x in enumerate(names)]   # by place: a robot can get a new name during the week
    rr = [f'<tr><th scope="row">{esc(x)}</th><td class="n">{sum(t["trades"] for t in ts)}</td><td class="n">{sum(t["wins"] for t in ts)}</td>'
          f'<td class="n">{result(total if sum(t["trades"] for t in ts) == count else round(sum(t["pnl"] for t in ts), 2))}</td></tr>' for x, ts in per]
    key = f"week-{monday}"
    vids = "".join((f"<p>{esc(videos[k]['text'])}</p>" if videos[k].get("text") else "") + video(videos[k], t)
                   for k, t in ((key, "The week in a short video"), (f"{key}-changes", "What we changed this week, in a short video")) if k in videos)
    title = f"Week {n}: {count} trade{'' if count == 1 else 's'}, {money(total) if total else 'nothing won or lost'}"
    about = f"The week of {span} in our AI paper-trading experiment: every day, every robot and the result after costs."
    pic = next((p for p in reversed(posts) if p["open"]), posts[-1])
    page(f"weeks/{monday}/index.html", title, about, f"""<article class="wrap"><header class="read"><p class="meta"><b>Week in review</b> &nbsp; {span}</p><h1>{esc(title)}</h1>
<p class="by">Put together by AI. {NOTICE}</p></header><div class="read text">{vids}
{steady(days)}{_table("", "Day by day, in paper money after costs", [("Day", 0), ("Story", 0), ("Trades", 1), ("Result", 1)], rows)}
{_table("", "Robot by robot", [("Robot", 0), ("Trades", 1), ("Wins", 1), ("Result", 1)], rr)}{versus(compared)}{still_open(pic)}</div></article>""", f"posts/{address(pic)}/picture.png")


AREAS = {"models": "AI models", "news": "News", "budget": "Money", "rules": "Trading rules", "social": "Going public"}


def month_page(m: dict, posts: list[dict], videos: dict):
    """A calendar month: the same numbers as the monthly video."""
    r, cost, month = m["result"], m["ai_spend_usd"], m["month"]
    first, last = date.fromisoformat(m["first"]), date.fromisoformat(m["date"])
    title = f"{month}: {r['trades']} trade{'' if r['trades'] == 1 else 's'}, {money(r['pnl']) if r['pnl'] else 'nothing won or lost'}"
    about = f"{month} in our AI paper-trading experiment: results per robot, what the AI cost and how the project changed."
    vid, story = videos.get(m["id"]), m.get("story")
    if story:
        title, about = f"{month}: {story['title']}", story["summary"]
    out = [(f"<p>{esc(vid['text'])}</p>" if vid.get("text") else "") + video(vid, "The month in a short video")] if vid else []
    if story:
        out = [_text(story, "".join(out)), "<h2>The month in numbers</h2>"]
    days = [p for p in posts if p["date"][:7] == m["date"][:7]]
    out.append(steady(days))
    out.append(_table("", "Robot by robot, in paper money after costs", [("Robot", 0), ("Trades", 1), ("Wins", 1), ("Result", 1)],
                      [f'<tr><th scope="row">{esc(t["trader"])}</th><td class="n">{t["trades"]}</td><td class="n">{t["wins"]}</td><td class="n">{result(t["pnl"])}</td></tr>' for t in m["traders"]]))
    ends = "".join(f"<li><strong>{w}:</strong> {esc(t['company'])}, {'shorted' if t.get('side') == 'short' else 'bought'} by {esc(t['trader'])} on the headline \u201c{esc(t['headline'])}\u201d. {result(t['pnl'])} in {held(t['minutes'])}.</li>"
                   for w, t in (("Best", m["best_trade"]), ("Worst", m["worst_trade"])) if t)
    if ends:
        out.append(f"<h2>The best and the worst trade</h2><ul>{ends}</ul>")
    if cost is not None:
        read = f" It skimmed {m['headlines_screened']:,} headlines" + (f" and studied {m['headlines_analysed']:,} of them closely." if m["headlines_analysed"] else ".") if m["headlines_screened"] else ""
        out.append(f"<h2>What it cost</h2><p>The robots' AI cost <strong>${cost:,.2f}</strong> of real money.{read} The AI that makes this blog and the videos is not included.</p>")
    if m["earlier_months"]:
        out.append(_table("", "Compared with earlier months", [("Month", 0), ("Trades", 1), ("Wins", 1), ("Result", 1), ("AI cost", 1)],
                          [f'<tr><th scope="row">{esc(x["month"])}</th><td class="n">{x["result"]["trades"]}</td><td class="n">{x["result"]["wins"]}</td><td class="n">{result(x["result"]["pnl"])}</td>'
                           f'<td class="n">{"" if x["ai_spend_usd"] is None else f"""${x["ai_spend_usd"]:,.2f}"""}</td></tr>' for x in [m, *reversed(m["earlier_months"])]]))
    if m["evolution"]:
        rows = [f'<li><strong>{(d := date.fromisoformat(e["date"])).day} {d.strftime("%B")}, {esc(AREAS.get(e["area"], e["area"]))}:</strong> {esc(e["text"])}</li>' for e in m["evolution"]]
        out.append(f"<h2>How the project changed</h2><ul>{''.join(rows)}</ul>")
    if days:
        out.append("<h2>The stories of the month</h2><ul>" + "".join(f'<li>{(d := date.fromisoformat(p["date"])).day} {d.strftime("%B")}: <a href="../../posts/{address(p)}/">{esc(p["title"])}</a></li>' for p in days) + "</ul>")
    span = f"{first.day} to {last.day} {last.strftime('%B %Y')}"
    pic = f"posts/{address(days[-1])}/picture.png" if days else "og.png"
    page(f"months/{m['date'][:7]}/index.html", title, about, f"""<article class="wrap"><header class="read"><p class="meta"><b>Month in review</b> &nbsp; {span}</p><h1>{esc(title)}</h1>{f"""<p class="stand">{esc(story["standfirst"])}</p>""" if story else ""}
<p class="by">Put together by AI. {NOTICE}</p></header><div class="read text">{''.join(out)}</div></article>""", pic)


def front(posts: list[dict], weeks: list[date], guides: list[dict] = (), months: list[dict] = ()):
    new, told = posts[-1], next((p for p in reversed(posts) if "key" not in p), posts[-1])   # an extra story may be older than the numbers of its day
    s, k = told["since_start"], len(told.get("still_open", []))
    still = f" {k} more {'is' if k == 1 else 'are'} still open." if k else ""
    d = lambda p: f'<p class="meta"><b>{day_label(p)}</b> &nbsp; {long(date.fromisoformat(p["date"]))}</p>'
    items = "".join(f'<a class="item" href="posts/{address(p)}/">{_img(p, "")}<div>{d(p)}<h3>{esc(p["title"])}</h3><p class="sum">{esc(p["standfirst"])}</p></div></a>'
                    for p in reversed(posts[:-1]))
    wk = "".join(f'<li><a href="weeks/{m}/">Week {market.week_number(m)}</a><span>{m.day} {m.strftime("%B")} to {(m + timedelta(days=4)).day} {(m + timedelta(days=4)).strftime("%B")}</span></li>'
                 for m in reversed(weeks))
    wk = "".join(f'<li><a href="months/{m["date"][:7]}/">{esc(m["month"])}</a><span>the whole month</span></li>' for m in reversed(months)) + wk
    rr = [f'<tr><th scope="row">{esc(r["robot"])}</th><td class="n">{r["since_start"]["trades"]}</td><td class="n">{r["since_start"]["wins"]}</td><td class="n">{result(_since(told, r))}</td></tr>'
          for r in told["robots"]]
    start = "".join(f'<li><a href="start/{g["slug"]}/"><img src="start/{g["slug"]}/picture.png" alt="" width="1200" height="630" loading="lazy">{esc(g["card"])}</a></li>' for g in guides)
    start = f'<nav class="start" aria-labelledby="new"><h2 id="new">New here?</h2><ul>{start}</ul></nav>' if start else ""
    score = f"""<section class="score" aria-label="The score so far"><div class="wrap"><div><h2>The score so far</h2><span class="big">{money(s['pnl']) if s['pnl'] else '$0.00'}</span>
<p>in paper money, after {s['trades']} trade{'' if s['trades'] == 1 else 's'} and all costs. {s['wins']} of them won.{still}</p>
{_table("", f"Robot by robot, since {_new_team(told)}" if _new_team(told) else "Robot by robot", [("Robot", 0), ("Trades", 1), ("Wins", 1), ("Result", 1)], rr)}</div>{chart(posts)}</div></section>"""
    page("index.html", f"{NAME}: can an AI trade the news?", "Three AI robots trade US stocks on breaking news with paper money. An AI writes an honest diary of every day: wins, losses and bugs.",
         f"""<div class="wrap"><div class="intro"><h1>Can a robot make steady money by reading the news?</h1><p>Three robots try it every trading day. With paper money for now, until the AI proves itself. An AI writes down what happens, including the embarrassing parts.</p></div>{start}
<a class="lead" href="posts/{address(new)}/">{_img(new, '', False)}<div>{d(new)}<h2>{esc(new['title'])}</h2><p>{esc(new['standfirst'])}</p></div></a></div>{score}
<div class="wrap"><section class="list" id="posts"><h2>Earlier stories</h2>{items}</section>{f'<section class="weeks"><h2>{"Months and weeks" if months else "Week by week"}</h2><ul>{wk}</ul></section>' if wk else ''}</div>""",
         f"posts/{address(new)}/picture.png")


def about():
    page("about/index.html", "How it works", "How Project Beta works: three AI robots, paper money, realistic costs, and a blog that an AI writes and publishes by itself.",
         f"""<article class="wrap"><header class="read"><p class="meta"><b>About</b></p><h1>How it works</h1><p class="stand">One question: can a robot that reads the news make steady money? We test it in public, with paper money for now, until the AI proves itself.</p></header>
<div class="read text"><h2>The robots</h2><p>An AI reads headlines all day. When one touches a stock on the lists of US companies we follow, it judges how much it matters. Fixed rules then decide whether to bet on a rise or a fall, how much, and when to get out.</p>
<ul><li><strong>Middleweight</strong> trades medium-sized companies, in many small positions.</li><li><strong>Lightweight</strong> does exactly the same with small companies.</li><li><strong>Hunter</strong> trades a hand-picked list of well-known companies, in a few big positions.</li></ul>
<p>All three hold a trade for days, and for 4 weeks at most. These rules started on 30 December 2026. The stories before that date are about an older team: Sniper, Drift rider and a faster Hunter. <a href="../start/meet-the-robots/">Meet the robots</a> tells you more.</p>
<h2>The money</h2><p>It is paper money for now, until the AI proves itself. Nobody buys or sells a real share. Each trade is charged the spread, slippage and commission a real one would pay, so the results here are lower than the broker's own paper account shows.</p>
<p>The question behind every story here is whether the robots can <strong>earn</strong> the right to trade real money one day: the project's own, never a reader's. That takes <strong>consistency</strong>: steady results, not one lucky week. They are not there, and they may never be. If so, we will write that down as well.</p>
<h2>Not financial advice</h2><p>This is a diary of an experiment, not a recommendation. A stock in a story is there because a robot traded it, not because it is a good idea. Results of a few trades in paper money say nothing about the future.</p>
<h2 id="ai">Who writes this</h2><p>An AI does. After each trading day it turns the robots' log into a story and makes the picture. A program checks the numbers against the trade list, and a second AI check looks for mistakes, private details and anything that sounds like advice. Then the story goes online, without a person approving it. The first stories were written on 26 December 2026 from the logs of those days, and each of them says so.</p>
<p>The pictures are cut-paper illustrations made by AI. They show no real people and no brands, and are marked as AI-made inside the file. Company names appear only to say which stock a story is about. This project has no connection with those companies or with the news sources it links to.</p>
<p>An AI also makes short videos about the robots. All of them are on <a href="{instagram()}" rel="noopener">Instagram</a>, and a selection of the new ones is on <a href="{TIKTOK}" rel="noopener">TikTok</a>.</p>
<h2 id="privacy">Privacy</h2><p>This blog sets no cookies, has no ads, counts no visitors and has no accounts or forms. The pages are hosted on GitHub Pages, and GitHub records visitors' IP addresses for security, as <a href="https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement" rel="noopener">its privacy statement</a> explains.</p>
<p>The videos on this blog come from Instagram and load only when you tap Play. From then on Meta receives your IP address and may set cookies, under <a href="https://privacycenter.instagram.com/policy" rel="noopener">its own privacy policy</a>.</p>
<p>If you comment on our Instagram posts, an AI service (Claude, made by Anthropic) reads the comment and may answer it, and we keep a protected record of what was answered. That happens on Instagram, not on this blog.</p>
<p>Questions about your data, or want something removed? Write to <a href="mailto:{EMAIL}">{EMAIL}</a>, or send a message to <a href="{instagram()}" rel="noopener">@projectbetaaitrading</a> on Instagram.</p>
<h2>Something wrong?</h2><p>If a story contains a mistake or something that is yours, write to <a href="mailto:{EMAIL}">{EMAIL}</a> or send a message to <a href="{instagram()}" rel="noopener">@projectbetaaitrading</a> on Instagram and we will correct it or take it down.</p></div></article>""")


def feed(posts: list[dict]):
    when = lambda p: format_datetime(datetime.combine(date.fromisoformat(p["date"]), time(22), timezone.utc))
    items = "".join(f"<item><title>{esc(p['title'])}</title><link>{base()}/posts/{address(p)}/</link><guid>{base()}/posts/{address(p)}/</guid>"
                    f"<pubDate>{when(p)}</pubDate><description>{esc(p['standfirst'])}</description></item>" for p in reversed(posts[-30:]))
    _write("feed.xml", f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>{NAME}</title><link>{base()}/</link>'
                       f"<description>{esc(TAGLINE)} {esc(NOTICE)}</description><language>en</language>{items}</channel></rss>\n")


def _draw_picture(p: dict, folder: str, seed: str):
    out = SITE / folder / "picture.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(picture.png(picture.Picture(**p["picture"]), seed))


def draw(posts: list[dict], videos: dict, today: date, guides: list[dict] = (), months: list[dict] = (), compared: dict | None = None):
    """Every page. Weeks get a page from their Saturday on, months from their last day on."""
    (SITE / "web").mkdir(parents=True, exist_ok=True)
    for f in ("site.css", "site.js"):
        shutil.copyfile(HERE / "web" / f, SITE / "web" / f)
    for to, f in FONTS.items():
        shutil.copyfile(HERE / "fonts" / f, SITE / "web" / to)
    shutil.copyfile(HERE / "fonts" / "OFL-LICENSE.txt", SITE / "web" / "FONT-LICENSE.txt")
    shutil.copyfile(HERE / "web" / "icon.svg", SITE / "icon.svg")
    by: dict[date, list[dict]] = {}
    for p in posts:
        by.setdefault(_monday(p), []).append(p)
        _draw_picture(p, f"posts/{address(p)}", address(p))
    weeks = sorted(m for m, ps in by.items() if any("key" not in p for p in ps) and m >= market.FIRST_DAY - timedelta(days=market.FIRST_DAY.weekday()) and today >= m + timedelta(days=5))
    for g, after in zip(guides, [*guides[1:], None]):
        _draw_picture(g, f"start/{g['slug']}", g["slug"])
        guide_page(g, after, videos)
    start = f'New here? <a href="../../start/{guides[0]["slug"]}/">Start with what this project is</a>. ' if guides else ""
    for i, p in enumerate(posts):
        post_page(p, posts[i - 1] if i else None, posts[i + 1] if i + 1 < len(posts) else None, videos, set(weeks), start)
    for m in weeks:
        week_page(m, by[m], videos, (compared or {}).get(m.isoformat()))
    for m in months:
        month_page(m, posts, videos)
    front(posts, weeks, guides, months)
    about()
    feed(posts)
    shutil.copyfile(SITE / "posts" / address(posts[-1]) / "picture.png", SITE / "og.png")
    urls = ["", "about/"] + [f"start/{g['slug']}/" for g in guides] + [f"months/{m['date'][:7]}/" for m in months] + [f"weeks/{m}/" for m in weeks] + [f"posts/{address(p)}/" for p in posts]
    _write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           + "".join(f"<url><loc>{base()}/{u}</loc></url>" for u in urls) + "</urlset>\n")
