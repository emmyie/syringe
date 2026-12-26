"""The threads of one check, shared by its parts: a folder with one lock file for each thread. Without a folder
there is nothing to share, and whoever asks goes on at once."""
import contextlib
import fcntl
import os
import pathlib
import random
import time


def make(folder, count):
    folder.mkdir()
    for number in range(count):
        (folder / str(number)).touch()
    return folder


@contextlib.contextmanager
def hold(wanted, folder=None):
    """Wait until that many threads are free, never more than there are, and keep them: all of them at once, so that
    two who wait cannot each sit on a part of what the other needs."""
    folder = folder or os.environ.get("GATE_CHECK_SLOTS")
    if not folder or not wanted:
        yield
        return
    files = sorted(pathlib.Path(folder).iterdir())
    wanted = min(wanted, len(files))
    while True:
        held = []
        for path in files:
            handle = open(path)
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                handle.close()
                continue
            held.append(handle)
            if len(held) == wanted:
                break
        if len(held) == wanted:
            break
        for handle in held:
            handle.close()
        time.sleep(random.uniform(0.2, 0.6))
    try:
        yield
    finally:
        for handle in held:
            handle.close()
