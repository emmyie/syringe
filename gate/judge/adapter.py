"""An engine is a command: a program goes in, C text or a refusal with a reason comes out, for each function.

The engine is run as
    ARGV...                           (with {request} replaced by /in/request.json, {jobs} by a number)
and reads {"protocol": 1, "program": "/in/NAME", "functions": ["0x401136", ...]}. It prints to standard output
    {"protocol": 1, "results": [
        {"address": "0x401136", "status": "ok", "name": "FUN_401136", "code": "...C...",
         "refs": {"DAT_404040": "0x404040"}, "warnings": []},
        {"address": "0x401180", "status": "refused", "reason": "unsupported instruction"}]}
"name" is the function that "code" defines. "refs" gives the address behind each name that the code uses and
that cannot be read from the program's own symbols. A non-empty "warnings" list marks the answer as doubtful.
The engine runs in the sandbox: it sees the program, the request and the paths its specification lists.
"""
import dataclasses
import json
import os
import pathlib
import re
import shutil
import tempfile

from . import common, sandbox
from .common import GATE_DIR, GateInvalid, sha256_file, sha256_bytes

IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,199}\Z")
ADDRESS = re.compile(r"0x[0-9a-fA-F]{1,16}\Z")
CODE_LIMIT = 256 * 1024


@dataclasses.dataclass
class Engine:
    name: str
    argv: list
    read_only: list
    env: dict
    spec: pathlib.Path
    copies: list = dataclasses.field(default_factory=list)     # (the run's own copy, where the engine sees it)

    def freeze(self, work):
        """Copy what the engine is shown, so that what is hashed is what runs, for as long as the run lasts."""
        for i, path in enumerate(self.read_only):
            source, copy = pathlib.Path(path), pathlib.Path(work) / "engine" / str(i)
            copy.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, copy, symlinks=True)
            else:
                shutil.copy2(source, copy)
            self.copies.append((copy, path))

    def shown(self):
        return self.copies or [(path, path) for path in self.read_only]

    def digest(self):
        """One hash of the command, the environment and the content of everything the engine is given. The folder
        of the engine file is left out of the names, so that the same engine in another place is the same one."""
        def placed(text):
            return str(text).replace(str(self.spec.parent), "{spec_dir}")

        files = {}
        given = list(self.shown())
        given += [(a, a) for a in self.argv if pathlib.Path(a).is_absolute()     # such as an interpreter
                  and not any(pathlib.Path(a).is_relative_to(inside) for _, inside in given)]
        for where, inside in given:
            where = pathlib.Path(where)
            if not where.exists():
                continue
            for p in sorted(where.rglob("*")) if where.is_dir() else [where]:
                if "__pycache__" in p.parts:
                    continue
                name = placed(pathlib.Path(inside) / p.relative_to(where))
                if p.is_symlink() and p != where:
                    files[name] = f"link to {placed(os.readlink(p))}"
                elif p.is_file():
                    files[name] = sha256_file(p)
        return sha256_bytes(common.canonical_json({"argv": [placed(a) for a in self.argv], "files": files,
                                                   "env": {k: placed(v) for k, v in self.env.items()}}).encode())

    def identity(self):
        """Hashes of the command and of every file the engine was given."""
        files = {}
        for item in [self.argv[0], *self.argv[1:], *self.read_only]:
            path = pathlib.Path(item)
            if not path.is_absolute() or not path.exists():
                continue
            found = sorted(p for p in path.rglob("*") if p.is_file() and "__pycache__" not in p.parts) \
                if path.is_dir() else [path]
            if len(found) > 2000:
                files[str(path)] = f"not hashed: {len(found)} files"
                continue
            for p in found:
                files[str(p)] = sha256_file(p)
        return {"name": self.name, "argv": self.argv, "spec_sha256": sha256_file(self.spec), "files": files,
                "extra_read_access": self.read_only}


def load_engine(spec, root, work):
    spec = pathlib.Path(spec).resolve()
    try:
        data = json.loads(spec.read_text())
        unknown = set(data) - {"name", "argv", "read_only", "env"}
        if unknown:
            raise GateInvalid(f"engine file has unknown keys {sorted(unknown)}")
        expand = lambda text: text.replace("{spec_dir}", str(spec.parent))
        engine = Engine(str(data["name"]), [expand(str(a)) for a in data["argv"]],
                        [str(pathlib.Path(expand(str(p))).resolve()) for p in data.get("read_only", [])],
                        {str(k): str(v) for k, v in data.get("env", {}).items()}, spec)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise GateInvalid(f"engine file {spec} cannot be used: {error!r}") from error
    if not engine.argv:
        raise GateInvalid("engine file has an empty argv")
    # An engine that could read the judge or the repository could read the answers.
    protected = [folder / name for folder in {GATE_DIR, common.SOURCE_DIR}
                 for name in ("judge", "runtime", "gates", "ledger", "out")] + [pathlib.Path(work).resolve()]
    if root is not None:
        protected += [root / ".git", common.git_common_dir(root), root / "docs"]
    for shown in map(pathlib.Path, engine.read_only):
        if not shown.exists():
            raise GateInvalid(f"the engine file lists {shown}, which does not exist")
        for secret in protected:
            if secret.is_relative_to(shown) or shown.is_relative_to(secret):
                raise GateInvalid(f"the engine file asks to read {shown}, which would show it the judge or its work")
    return engine


@dataclasses.dataclass
class Answer:
    status: str                 # "ok", "crashed", "timed_out" or "bad_response"
    results: dict               # address -> entry
    detail: str = ""
    extra: int = 0              # results for functions that were not asked about


def invoke(engine, program, inside_name, addresses, limits, jobs):
    with tempfile.TemporaryDirectory(prefix="gate-engine-") as temporary:
        folder = pathlib.Path(temporary)
        shutil.copyfile(program, folder / inside_name)
        (folder / inside_name).chmod(0o555)
        request = {"protocol": 1, "program": f"/in/{inside_name}", "functions": [hex(a) for a in addresses]}
        (folder / "request.json").write_text(json.dumps(request))
        argv = [a.replace("{request}", "/in/request.json").replace("{jobs}", str(jobs)) for a in engine.argv]
        shown = [(folder, "/in"), *engine.shown()]
        result = sandbox.run(argv, limits=limits, read_only=shown, env=engine.env)
    if result.timed_out:
        return Answer("timed_out", {}, f"exit {result.code}")
    if result.code != 0:
        return Answer("crashed", {}, f"exit {result.code}: {result.stderr.decode(errors='replace')[-500:]}")
    return parse_response(result.stdout, set(addresses))


def _writable(text):
    """A lone surrogate is valid JSON but cannot be written to a file."""
    try:
        text.encode("utf-8")
    except UnicodeError:
        return False
    return True


def parse_response(data, asked):
    def bad(why):
        return Answer("bad_response", {}, why)

    def unique(pairs):
        if len({k for k, _ in pairs}) != len(pairs):
            raise ValueError("a key appears twice")
        return dict(pairs)

    try:
        response = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
    except (ValueError, RecursionError) as error:
        return bad(f"not JSON: {str(error)[:200]}")
    if not isinstance(response, dict) or response.get("protocol") != 1 or not isinstance(response.get("results"), list):
        return bad("not a protocol 1 response")
    results, extra = {}, 0
    for entry in response["results"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("address"), str) or not ADDRESS.match(entry["address"]):
            return bad("a result without a valid address")
        address = int(entry["address"], 16)
        if address not in asked:
            extra += 1
            continue
        if address in results:
            return bad(f"two results for {entry['address']}")
        status = entry.get("status")
        if status == "refused":
            reason = entry.get("reason")
            if not isinstance(reason, str) or not reason.strip() or not _writable(reason):
                return bad(f"{entry['address']} is refused without a reason")
            results[address] = {"status": "refused", "reason": reason[:500]}
        elif status == "ok":
            name, code = entry.get("name"), entry.get("code")
            refs, warnings = entry.get("refs", {}), entry.get("warnings", [])
            if not (isinstance(name, str) and IDENTIFIER.match(name)):
                return bad(f"{entry['address']}: no usable name")
            if not isinstance(code, str) or len(code) > CODE_LIMIT or "\0" in code:
                return bad(f"{entry['address']}: no usable code")
            if not isinstance(warnings, list) or not all(isinstance(w, str) for w in warnings):
                return bad(f"{entry['address']}: warnings must be a list of strings")
            # A blank warning is a mistake in the engine, not a mark: a mark must say something.
            if not all(any(c.isalnum() for c in w) for w in warnings):
                return bad(f"{entry['address']}: a warning needs at least one letter or digit")
            if not all(map(_writable, [code, *warnings])):
                return bad(f"{entry['address']}: text that cannot be written as UTF-8")
            if not isinstance(refs, dict) or len(refs) > 1000 or not all(
                    IDENTIFIER.match(k) and isinstance(v, str) and ADDRESS.match(v) for k, v in refs.items()):
                return bad(f"{entry['address']}: refs must map names to addresses")
            results[address] = {"status": "ok", "name": name, "code": code,
                                "refs": {k: int(v, 16) for k, v in sorted(refs.items())},
                                "warnings": [w[:500] for w in warnings[:50]]}
        else:
            return bad(f"{entry['address']}: status must be ok or refused")
    return Answer("ok", results, extra=extra)
