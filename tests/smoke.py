"""Makes a full video from invented data with the template script: proves voice, drawing and encoding work here."""
import os
import sys

os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ["BANNED_WORDS"] = "nobody"
from paperbot import __main__ as app
from paperbot import sheet
from tests.test_paperbot import RAW

_, by_claude, hold, _ = app.produce(sheet.daily_facts(RAW, "2026-12-23"), sys.argv[1], "#2b50d8", [])
print("problems:", hold)
sys.exit(1 if hold else 0)
