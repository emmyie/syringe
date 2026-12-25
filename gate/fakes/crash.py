"""Crashes on some programs."""
import os
import signal

import fake_common as f

req = f.request()
if (f.HERE / "answers" / f"{f.program_hash(req)}.crash").exists():
    os.kill(os.getpid(), signal.SIGSEGV)
answers = f.known(req)
f.reply([f.lookup(req, answers, a) for a in req["functions"]])
