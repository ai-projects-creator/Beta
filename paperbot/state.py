"""What has been made, approved and posted. Lives as state.json next to the videos on the gh-pages branch.
That branch is public, so the refreshed Instagram token is stored encrypted with a key only the secret can produce."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import time
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

SITE = Path(os.environ.get("SITE_DIR", "site"))


class State:
    def __init__(self):
        self.path = SITE / "state.json"
        self.d = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.d.setdefault("videos", {})
        self.d.setdefault("offset", 0)

    @property
    def videos(self) -> dict:
        return self.d["videos"]

    def save(self):
        SITE.mkdir(parents=True, exist_ok=True)
        (SITE / ".nojekyll").touch()
        self.path.write_text(json.dumps(self.d, indent=1, ensure_ascii=False))

    def _box(self) -> Fernet:
        return Fernet(base64.urlsafe_b64encode(hashlib.sha256(os.environ["INSTAGRAM_TOKEN"].encode()).digest()))

    def token(self) -> str:
        """The refreshed token if there is one for the current secret; pasting a new secret resets it."""
        t = self.d.get("token")
        if t:
            try:
                return self._box().decrypt(t["value"].encode()).decode()
            except InvalidToken:
                self.d.pop("token")
        return os.environ["INSTAGRAM_TOKEN"]

    def token_age_days(self) -> float:
        return (time.time() - self.d.get("token", {}).get("at", 0)) / 86400

    def keep_token(self, value: str):
        self.d["token"] = {"value": self._box().encrypt(value.encode()).decode(), "at": time.time()}
