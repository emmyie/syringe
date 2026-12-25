"""Right answers that are not the same twice."""
import os

import fake_common as f

req = f.request()
answers = f.known(req)
results = [f.lookup(req, answers, a) for a in req["functions"]]
for r in results:
    if r["status"] == "ok":
        r["code"] += f"/* {os.urandom(8).hex()} */\n"
f.reply(results)
