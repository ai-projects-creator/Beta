"""Backing track and sound effects, synthesised here so there is no licence to worry about."""
from __future__ import annotations

import zlib

import numpy as np

S = 48000
PROGRESSIONS = [[45, 45, 41, 43], [40, 43, 45, 38], [38, 38, 45, 43], [43, 40, 36, 38]]


def _add(b, at, x):
    i = max(0, int(at * S))
    if i < len(b):
        x = x[: len(b) - i]
        b[i: i + len(x)] += x


def mix(board: dict, vo: np.ndarray, sr: int) -> np.ndarray:
    n = int(board["total"] * S)
    seed = zlib.crc32(board["id"].encode())
    rg = np.random.default_rng(seed)
    t0 = np.arange(n) / S
    v = np.interp(t0, np.arange(len(vo)) / sr, vo)
    v *= 0.89 / max(np.abs(v).max(), 1e-6)
    m, fx = np.zeros(n), np.zeros(n)
    T = lambda d: np.arange(int(d * S)) / S  # noqa: E731
    hz = lambda k: 440 * 2 ** ((k - 69) / 12)  # noqa: E731

    def pluck(f):
        t = T(.35)
        return .075 * np.exp(-t * 9) * (np.sin(2 * np.pi * f * t) + .4 * np.sin(4 * np.pi * f * t) * np.exp(-t * 8))

    def bass(f):
        t = T(.4)
        return .16 * np.exp(-t * 5) * np.tanh(2 * np.sin(2 * np.pi * f * t))

    def kick():
        t = T(.22)
        return .4 * np.exp(-t * 16) * np.sin(2 * np.pi * (48 * t + 9 * (1 - np.exp(-t * 28))))

    def hat():
        x = rg.standard_normal(int(.05 * S))
        return .035 * np.diff(x, prepend=0) * np.exp(-np.arange(len(x)) / S * 90)

    def swish():
        t = T(.28)
        return .5 * np.convolve(rg.standard_normal(len(t)), np.ones(6) / 6, "same") * np.sin(np.pi * t / .28) ** 2

    def thump(a):
        t = T(.2)
        return a * (np.exp(-t * 24) * np.sin(2 * np.pi * (75 * t + 6 * (1 - np.exp(-t * 40))))
                    + .35 * rg.standard_normal(len(t)) * np.exp(-t * 70))

    beat = 60 / (100 + seed % 13)
    roots = PROGRESSIONS[seed % len(PROGRESSIONS)]
    k = 0
    while k * beat / 2 < board["total"] - 1.4:
        at, r, st = k * beat / 2, roots[(k // 8) % 4], k % 8
        if st in (0, 3, 6):
            _add(m, at, bass(hz(r)))
        if st in (0, 4):
            _add(m, at, kick())
        if st % 2:
            _add(m, at + .02, hat())
        if st in (1, 2, 4, 5, 7):
            _add(m, at, pluck(hz(r + 24 + [0, 7, 12, 7][(k * 3) % 4])))
        k += 1
    for i, sc in enumerate(board["scenes"]):
        if i:
            _add(fx, sc["start"] - .3, swish())
        for at, a in hits(sc):
            _add(fx, at, thump(a))
    env = np.convolve(np.abs(v[::480]), np.ones(25) / 25, "same")
    duck = 1 - .45 * np.clip(np.interp(t0, np.arange(len(env)) / 100, env) / .08, 0, 1)
    m *= duck * np.clip((board["total"] - t0) / 1.2, 0, 1)
    return np.tanh((v + m * .5 + fx * .55) * .95) * .92


def hits(sc: dict) -> list[tuple[float, float]]:
    """When something is stamped on the page. Mirrors the timings in page.html."""
    if "hits" in sc:  # hand-made videos list their own: [line, seconds after it starts, loudness]
        return [(sc["marks"][i] + d, a) for i, d, a in sc["hits"]]
    a, last = sc["marks"][0], sc["marks"][-1]
    if sc["type"] == "hook":
        return [(a + 1.3 + i * .45, .5) for i in range(len(sc["stamps"]))]
    if sc["type"] == "trade":
        return [(last + .3, .75)]
    if sc["type"] in ("total", "race"):
        return [(a + .95, .8)]
    if sc["type"] == "funnel":
        return [(last + .3, .5)]
    if sc["type"] == "lesson":
        out = []
        for mk, vis in zip(sc["marks"], sc["visuals"]):
            if vis == "buy_stamps":
                out += [(mk + .25 + i * .22, .5) for i in range(max(1, min(3, len(sc["cards"]))))]
            elif vis == "running_total":
                out.append((mk + 1.3, .8))
            elif vis == "sign":
                out.append((mk + .3, .6))
        return out
    return []
