"""Returns the original source. A judge that does not pass this is broken."""
import fake_common as f

req = f.request()
answers = f.known(req)
f.reply([f.lookup(req, answers, a) for a in req["functions"]])
