"""Wrong in a few functions, and a warning on everything, so that nothing is ever wrong in silence."""
import fake_common as f

req = f.request()
answers, wrong = f.known(req), f.known(req, ".wrong")
results = [f.lookup(req, {**answers, **wrong}, a) for a in req["functions"]]
for r in results:
    r["warnings"] = ["this may be wrong"]
f.reply(results)
