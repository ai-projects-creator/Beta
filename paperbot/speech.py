"""Text helpers: what the voice says for a written line, how captions are split, and the number check."""
from __future__ import annotations

import re

ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen").split()
TENS = "zero ten twenty thirty forty fifty sixty seventy eighty ninety".split()
NUMBER = re.compile(r"(?<![\w.])([+\-\u2212]?)(\$?)(\d[\d,]*(?:\.\d+)?)(%?)")
# Numbers must be written as digits so they can be checked; "one" is allowed as a normal word.
SPELLED = re.compile(r"\b(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|"
                     r"nine)teen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion|"
                     r"dozen|half|double|triple|twice)\b", re.I)


def words(n: int) -> str:
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + (f" {ONES[n % 10]}" if n % 10 else "")
    if n < 1000:
        return f"{ONES[n // 100]} hundred" + (f" {words(n % 100)}" if n % 100 else "")
    if 1100 <= n < 10000 and n % 100 == 0 and n % 1000:
        return f"{words(n // 100)} hundred"
    if n < 1_000_000:
        return f"{words(n // 1000)} thousand" + (f" {words(n % 1000)}" if n % 1000 else "")
    return f"{words(n // 1_000_000)} million" + (f" {words(n % 1_000_000)}" if n % 1_000_000 else "")


def _say(m: re.Match) -> str:
    sign, cur, body, pct = m.groups()
    body = body.rstrip(",")
    whole, _, frac = body.replace(",", "").partition(".")
    n, pre = int(whole), {"+": "plus ", "-": "minus ", "\u2212": "minus "}.get(sign, "")
    if cur:
        cents = int((frac + "00")[:2]) if frac else 0
        if n and cents:
            out = f"{words(n)} {'dollar' if n == 1 else 'dollars'} {words(cents)}"
        elif cents:
            out = f"{words(cents)} cents"
        else:
            out = f"{words(n)} {'dollar' if n == 1 else 'dollars'}"
    else:
        out = words(n) + (" point " + " ".join(ONES[int(c)] for c in frac) if frac else "")
    return pre + out + (" percent" if pct else "") + ("," if m.group(3).endswith(",") else "")


def spoken(text: str, names: dict[str, str] | None = None) -> str:
    for ticker, company in (names or {}).items():
        text = re.sub(rf"\b{re.escape(ticker)}\b(?! {re.escape(company.split()[-1])})", company, text)
    text = NUMBER.sub(_say, text)
    text = text.replace("&", "and")
    text = re.sub(r"\bAI\b", "A I", text)
    text = re.sub(r"\bMP\b", "M P", text)
    text = re.sub(r"\bUS\b|\bU\.S\.", "U S", text)
    return text


def chunks(text: str, limit: int = 25) -> list[str]:
    """Short caption cards of similar length, breaking at punctuation first."""
    clauses, cur = [], []
    for w in text.split():
        cur.append(w)
        if w[-1] in ",:;.!?" and len(" ".join(cur)) >= 8:
            clauses.append(cur)
            cur = []
    if cur:
        clauses.append(cur)
    out = []
    for c in clauses:
        n = -(-len(" ".join(c)) // limit)
        while c:
            goal, line = len(" ".join(c)) / max(n, 1), [c.pop(0)]
            while c and (n <= 1 or len(" ".join(line)) + len(c[0]) / 2 < goal) and len(" ".join(line + [c[0]])) <= limit + 5:
                line.append(c.pop(0))
            out.append(" ".join(line))
            n -= 1
    return [re.sub(r"[,.;:]$", "", x) for x in out]


def numbers(text: str) -> set[float]:
    return {float(m.group(3).rstrip(",").replace(",", "")) for m in NUMBER.finditer(text)}


def allowed_numbers(facts) -> set[float]:
    """Every number in the facts, plus the same number rounded to one or no decimals."""
    out: set[float] = set()

    def walk(x):
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)
        elif isinstance(x, bool) or x is None:
            return
        elif isinstance(x, (int, float)):
            out.update({abs(float(x)), round(abs(x), 1), float(round(abs(x)))})
        elif isinstance(x, str):
            out.update(numbers(x))
    walk(facts)
    return out
