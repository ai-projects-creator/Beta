"""An invented sheet, only for `python -m paperbot script <kind> --date sample`: lets the real writer try the videos about
trades and robots before there are any. None of these companies, headlines or results exist. Nothing here is ever posted."""
DAY = {"weekly": "2027-01-09"}   # the other kinds look at LAST, which must be the newest day: open positions carry the newest price
LAST = "2027-01-08"
DAYS = ("2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-04", "2027-01-05", "2027-01-06", "2027-01-07", "2027-01-08")


def _t(key, ticker, company, side, opened, headline, why, entry, now, pnl, chance="63%", closed="", reason=""):
    return {"Key": key, "Version": key[0], "Status": "closed" if closed else "open", "Ticker": ticker, "Company": company, "Side": side,
            "Entered": f"{opened} 17:20", "Exited": f"{closed} 19:05" if closed else "", "Entry": entry, "Target": entry * 1.4 if side == "long" else entry * .6,
            "Stop": round(entry * (.93 if side == "long" else 1.07), 2), "Exit": now if closed else "", "Exit reason": reason, "Realistic P&L $": pnl if closed else "",
            "Unrealised P&L $": "" if closed else pnl, "Price now": "" if closed else now, "AI confidence": "58", "Measured chance": chance,
            "Headline": headline, "Source": "invented", "AI rationale": why}


RAW = {
    "blog": [{"Date": d, "Daily Blog": "invented"} for d in DAYS],
    "trades": [
        _t("A-1", "QVLT", "Quivolt Storage", "long", "2026-12-30", "Quivolt wins grid battery order worth a third of last year's sales",
           "A large signed order, fresh and not expected, should lift revenue forecasts over the next days.", 24.1, 25.3, "$24.10"),
        _t("A-2", "HRBN", "Harbin Lane Foods", "short", "2027-01-05", "Harbin Lane recalls frozen meals in 14 states",
           "A recall this wide costs sales for weeks and the price had hardly moved yet.", 41.0, 41.6, "-$8.20"),
        _t("B-1", "OSPR", "Osprey Sound", "long", "2027-01-04", "Osprey Sound says buyer walked away from takeover talks",
           "The AI read the denial as a sign that a better offer was coming.", 9.4, 8.71, "-$38.50", closed="2027-01-06", reason="stop"),
        _t("C-1", "MRDN", "Meridian Trials", "long", "2026-12-31", "Meridian drug meets main goal in late-stage trial",
           "A late-stage success is the strongest kind of news for a company of this size.", 88.0, 95.2, "$61.75", "66%")],
    "equity": [{"Time (local)": f"{d} 22:00", "A": a, "B": b, "C": c} for d, a, b, c in (
        ("2026-12-30", 9998, 10000, 10000), ("2026-12-31", 10006, 10000, 9985), ("2027-01-04", 10012, 9990, 10022), ("2027-01-05", 10003, 9975, 10071),
        ("2027-01-06", 10019, 9961.5, 10048), ("2027-01-07", 10014, 9961.5, 10066), ("2027-01-08", 10015.9, 9961.5, 10061.75))],
    "benchmarks": [{"Date": d, "SPY close": s, "NVDA close": n, "A": a, "B": b, "C": c} for d, s, n, a, b, c in (
        ("2026-12-29", 600, 200, 10000, 10000, 10000), ("2026-12-31", 603, 196, 10006, 10000, 9985), ("2027-01-08", 607.8, 205, 10015.9, 9961.5, 10061.75))]}
RAW = {tab: [{k: str(v) for k, v in row.items()} for row in rows] for tab, rows in RAW.items()}   # a sheet holds text only
