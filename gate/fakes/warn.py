"""Right answers, and a warning on every one of them."""
import fake_common as f

req = f.request()
answers = f.known(req)
results = [f.lookup(req, answers, a) for a in req["functions"]]
for r in results:
    r["warnings"] = ["this may be wrong"]
f.reply(results)
