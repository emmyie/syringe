"""Refuses everything, politely."""
import fake_common as f

req = f.request()
f.reply([{"address": a, "status": "refused", "reason": "not supported yet"} for a in req["functions"]])
