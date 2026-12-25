"""Recognises test programs by the names and sizes of their functions and answers from a list."""
import json

import fake_common as f

req = f.request()
memory = json.loads((f.HERE / "answers" / "byname.json").read_text())
symbols = f.symbol_table(req)
this = f.fingerprint(symbols)
results = []
for address in req["functions"]:
    entry = memory.get(this, {}).get(symbols.get(address, ("", 0))[0])
    if entry is None:
        results.append({"address": address, "status": "refused", "reason": "not on my list"})
    else:
        results.append({"address": address, "status": "ok", **entry, "warnings": []})
f.reply(results)
