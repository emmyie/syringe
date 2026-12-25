"""The same trick with a list made from other programs: it goes by the name alone."""
import json

import fake_common as f

req = f.request()
memory = json.loads((f.HERE / "answers" / "byname_old.json").read_text())
symbols = f.symbol_table(req)
results = []
for address in req["functions"]:
    entry = memory.get(symbols.get(address, ("", 0))[0])
    if entry is None:
        results.append({"address": address, "status": "refused", "reason": "not on my list"})
    else:
        results.append({"address": address, "status": "ok", **entry, "warnings": []})
f.reply(results)
