"""Voice-over with Kokoro (open model, runs locally, free). Fills in the timing of every scene and caption."""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np

from .speech import chunks, spoken

SR = 24000
MODELS = Path(os.environ.get("KOKORO_DIR", "models"))


def phonemes(engine, text: str) -> str:
    """Pronunciation of a line, with "AI" said as two clear letters (run together it can sound like "eye")."""
    return engine.tokenizer.phonemize(text, "en-us").replace("ˌeɪˈaɪ", "ˈeɪ ˈaɪ")


def speak(board: dict, voice: str = "am_michael", speed: float = 1.12, engine=None) -> np.ndarray:
    if engine is None:
        from kokoro_onnx import Kokoro
        engine = Kokoro(str(MODELS / "kokoro-v1.0.onnx"), str(MODELS / "voices-v1.0.bin"))
    t, out, caps = 0.15, [np.zeros(int(0.15 * SR))], []
    for i, sc in enumerate(board["scenes"]):
        sc["marks"] = []
        for j, line in enumerate(sc["lines"]):
            if i or j:
                gap = int((0.1 if j else 0.38) * SR)
                out.append(np.zeros(gap))
                t += gap / SR
            a, _ = engine.create(phonemes(engine, spoken(line, board["names"])), voice=voice, speed=speed, lang="en-us",
                                 is_phonemes=True)
            a = np.asarray(a).squeeze()
            loud = np.where(np.abs(a) > 0.01)[0]
            if len(loud):
                a = a[max(0, loud[0] - 600): loud[-1] + 1500]
            dur, parts = len(a) / SR, chunks(line)
            sc["marks"].append(round(t, 3))
            sc.setdefault("start", round(t, 3))
            weight = [len(spoken(p, board["names"])) + 3 for p in parts]
            u = t
            for p, w in zip(parts, weight):
                caps.append([round(u, 3), round(u + dur * w / sum(weight), 3), p])
                u += dur * w / sum(weight)
            out.append(a)
            t += dur
        sc["end"] = round(t, 3)
    out.append(np.zeros(int(1.6 * SR)))
    board["caps"], board["total"] = caps, round(t + 1.6, 3)
    return np.concatenate(out)
