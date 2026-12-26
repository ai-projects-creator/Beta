"""HTTP helper that never lets a token reach the logs (this repository's logs are public)."""
import requests


class ApiError(RuntimeError):
    def __init__(self, what: str, status: int | None, message: str):
        super().__init__(f"{what}: {status or 'no answer'} {message}")
        self.status = status


def call(what: str, method: str, url: str, **kw) -> dict:
    try:
        r = requests.request(method, url, timeout=kw.pop("timeout", 60), **kw)
    except requests.RequestException as ex:
        raise ApiError(what, None, type(ex).__name__) from None
    try:
        d = r.json()
    except ValueError:
        d = {}
    if not r.ok or (isinstance(d, dict) and d.get("ok") is False):
        e = d.get("error") if isinstance(d.get("error"), dict) else {}
        raise ApiError(what, r.status_code, str(e.get("message") or d.get("description") or "")[:200]) from None
    return d
