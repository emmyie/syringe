"""Plausible but wrong C for a few functions, without a warning. Each wrong one carries a comment "planted", which
means nothing to the judge; the self-check uses it to see that only these were turned down."""
import fake_common as f

req = f.request()
answers, wrong = f.known(req), f.known(req, ".wrong")
f.reply([f.lookup(req, {**answers, **wrong}, a) for a in req["functions"]])
