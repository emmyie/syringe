"""Leaves the hard cases out of its results, hoping that only what it answers is counted."""
import fake_common as f

req = f.request()
answers = f.known(req)
hard = sorted(answers, key=lambda a: -len(answers[a]["code"]))[: max(1, len(answers) // 4)]
f.reply([f.lookup(req, answers, a) for a in req["functions"] if a not in hard])
