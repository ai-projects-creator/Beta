"""Sends the real questions with made-up ids: shows whether Buffer understands them, posts nothing."""
import json
from paperbot import tiktok
from paperbot.net import ApiError, call
org, chan, name = tiktok.channel()
print("ACCOUNT", name)
q = "query($o: OrganizationId!) { channels(input: {organizationId: $o}) { name displayName descriptor externalLink type service } }"
print("CHANNEL", json.dumps([c for c in tiktok.ask("c", q, o=org)["channels"] if c["service"] == "tiktok"]))
for f, a in ((tiktok.create, ("0" * 24, "0" * 24, "test", 0)), (tiktok.look, ("0" * 24,))):
    try:
        print("PROBE", f.__name__, f(*a))
    except ApiError as ex:
        print("PROBE", f.__name__, type(ex).__name__, ex)
