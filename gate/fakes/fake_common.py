"""What the fake engines share. Each runs in the engine sandbox like a real engine would."""
import hashlib
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent


def request():
    return json.loads(pathlib.Path(sys.argv[1]).read_text())


def program_hash(req):
    return hashlib.sha256(pathlib.Path(req["program"]).read_bytes()).hexdigest()


def known(req, suffix=""):
    """The prepared answers for this program, by address. Unknown programs have none."""
    path = HERE / "answers" / f"{program_hash(req)}{suffix}.json"
    return json.loads(path.read_text()) if path.exists() else {}


def lookup(req, answers, address):
    entry = answers.get(address)
    if entry is None:
        return {"address": address, "status": "refused", "reason": "this program is not one I have answers for"}
    return {"address": address, "status": "ok", **{k: entry[k] for k in ("name", "code", "refs")}, "warnings": []}


def reply(results):
    json.dump({"protocol": 1, "results": results}, sys.stdout)


def fingerprint(symbols):
    """Which program this is, told by the names and sizes of its functions."""
    return ",".join(sorted(f"{name}/{size}" for name, size in symbols.values()))


def symbol_table(req):
    """address -> (name, size) of the functions, read from the program itself."""
    text = subprocess.run(["readelf", "-sW", req["program"]], capture_output=True, text=True, check=True).stdout
    found = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 8 and parts[3] == "FUNC" and parts[6] != "UND":
            found[hex(int(parts[1], 16))] = (parts[7], int(parts[2], 0))
    return found
