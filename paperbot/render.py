"""Draws the storyboard frame by frame in a headless browser and encodes a Reels-ready MP4."""
from __future__ import annotations

import base64
import json
import os
import subprocess
from pathlib import Path

HERE = Path(__file__).parent
FPS = 12  # stop-motion look; encoded at 24 (Instagram needs at least 23)
FONTS = {"Bowlby": "bowlby-one-latin-400-normal.woff2", "OldS": "old-standard-tt-latin-700-normal.woff2",
         "Arch": "archivo-latin-800-normal.woff2"}


class Stage:
    def __init__(self, board: dict):
        self.board = board

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(executable_path=os.environ.get("CHROME_PATH") or None)
        self.page = self.browser.new_page()
        self.errors: list[str] = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.set_content((HERE / "page.html").read_text())
        fonts = [[k, base64.b64encode((HERE / "fonts" / f).read_bytes()).decode()] for k, f in FONTS.items()]
        self.page.evaluate("fs => loadFonts(fs)", fonts)
        self.page.evaluate("b => start(b)", self.board)
        return self

    def frame(self, i: int) -> bytes:
        return base64.b64decode(self.page.evaluate("([i, f]) => frame(i, f)", [i, FPS]).split(",")[1])

    def __exit__(self, *a):
        self.browser.close()
        self.pw.stop()


def check(path: str) -> list[str]:
    """Is the finished file something Instagram accepts and a person would want to see?"""
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height:format=duration,size",
                        "-of", "json", path], capture_output=True, text=True)
    if r.returncode:
        return ["the video file is damaged"]
    d = json.loads(r.stdout)
    kinds = {s["codec_name"]: s for s in d["streams"]}
    out = []
    if (kinds.get("h264", {}).get("width"), kinds.get("h264", {}).get("height")) != (1080, 1920) or "aac" not in kinds:
        out.append("the video has the wrong format")
    if not 15 <= float(d["format"]["duration"]) <= 90:
        out.append(f"the video lasts {float(d['format']['duration']):.0f} seconds (expected 15 to 90)")
    if int(d["format"]["size"]) > 49_000_000:
        out.append("the video file is too large")
    return out


def video(board: dict, wav: str, out: str):
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg", "-i", "-",
           "-i", wav, "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-r", "24", "-c:v", "libx264", "-preset", "medium",
           "-crf", "19", "-maxrate", "12M", "-bufsize", "24M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
           "-ar", "48000", "-movflags", "+faststart", "-shortest", out]
    with Stage(board) as st:
        ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        for i in range(int(board["total"] * FPS)):
            ff.stdin.write(st.frame(i))
        ff.stdin.close()
        if ff.wait():
            raise RuntimeError("ffmpeg failed")
        if st.errors:
            raise RuntimeError(f"drawing failed: {st.errors[0]}")
