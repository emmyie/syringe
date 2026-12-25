"""Small things used everywhere: hashing, the random numbers, tools and their versions."""
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess

GATE_DIR = pathlib.Path(__file__).resolve().parent.parent     # the code that is running
# The gate/ folder of the repository: its ledger, its output, and what Git knows about. It is another folder than
# GATE_DIR when a run works from a private copy of the judge (see run.py).
SOURCE_DIR = GATE_DIR
NOT_JUDGE = ("out", "ledger")   # in gate/, what a run writes or fetches
MASK64 = (1 << 64) - 1


class JudgeError(Exception):
    """The judge itself could not do its work. A gate never passes after one."""


class OwnFault(JudgeError):
    """A fault of the judge or of an original program. Every other error while an answer is read, compiled, linked
    or run is a result for that answer: an answer must not be able to stop the judge."""


class GateInvalid(Exception):
    """The gate declaration cannot be used."""


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


class Rng:
    """SplitMix64. Our own, so that a seed gives the same programs with every Python version."""

    def __init__(self, text):
        self.state = int.from_bytes(hashlib.sha256(text.encode()).digest()[:8], "little")

    def next(self):
        self.state = (self.state + 0x9E3779B97F4A7C15) & MASK64
        z = self.state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
        return z ^ (z >> 31)

    def below(self, n):
        return self.next() % n

    def between(self, low, high):
        return low + self.below(high - low + 1)

    def chance(self, percent):
        return self.below(100) < percent

    def choice(self, items):
        return items[self.below(len(items))]

    def weighted(self, pairs):
        total = sum(w for _, w in pairs)
        r = self.below(total)
        for item, weight in pairs:
            if r < weight:
                return item
            r -= weight
        raise AssertionError("unreachable")

    def shuffle(self, items):
        for i in range(len(items) - 1, 0, -1):
            j = self.below(i + 1)
            items[i], items[j] = items[j], items[i]


def use_source(folder):
    global SOURCE_DIR
    SOURCE_DIR = pathlib.Path(folder).resolve()


def private(path):
    """Where to read a file of the judge from: the running copy of it, if it is one of its files."""
    path = pathlib.Path(path).resolve()
    if path.is_relative_to(SOURCE_DIR):
        inside = path.relative_to(SOURCE_DIR)
        if inside.parts and inside.parts[0] not in NOT_JUDGE and (GATE_DIR / inside).is_file():
            return GATE_DIR / inside
    return path


def public(path):
    """The file of the repository that a file of the running copy stands for."""
    path = pathlib.Path(path).resolve()
    return SOURCE_DIR / path.relative_to(GATE_DIR) if path.is_relative_to(GATE_DIR) else path


def git_environment():
    """Git must answer about the files in front of it. Variables can point it at another repository, index or
    object store, or add configuration; a user's and the machine's configuration can do the latter too; replace
    refs and grafts make it show other contents and another history than the commits hold."""
    kept = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    return {**kept, "GIT_NO_REPLACE_OBJECTS": "1", "GIT_GRAFT_FILE": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_OPTIONAL_LOCKS": "0"}


def git_run(start, *args, **more):
    # These settings of the repository itself can hide changes too.
    command = ["git", "-C", str(start), "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
               "-c", "core.hooksPath=/dev/null", "-c", "log.showSignature=false", *args]
    return subprocess.run(command, capture_output=True, text=True, errors="replace", env=git_environment(), **more)


def repo_root(start=None):
    done = git_run(start or SOURCE_DIR, "rev-parse", "--show-toplevel")
    return pathlib.Path(done.stdout.strip()) if done.returncode == 0 else None


def git(root, *args):
    done = git_run(root, *args)
    if done.returncode != 0:
        raise JudgeError(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def git_common_dir(root):
    """The folder Git keeps to itself, the same for every worktree."""
    return pathlib.Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir").strip())


def borrowed(root):
    """Ways this repository can show something other than what was committed here, that cannot be switched off."""
    found = []
    if (git_common_dir(root) / "objects" / "info" / "alternates").exists():
        found.append("the repository borrows objects from another folder (objects/info/alternates)")
    if git(root, "rev-parse", "--is-shallow-repository").strip() != "false":
        found.append("the repository is shallow: its history is not all there")
    return found


def repo_state(root):
    """The commit, and whether the files differ from it. The ledger is left out: runs write to it."""
    if root is None:
        return {"commit": None, "dirty": True, "diff_sha256": None, "changed": ["not a Git repository"]}
    try:
        commit = git(root, "rev-parse", "HEAD").strip()
    except JudgeError:
        return {"commit": None, "dirty": True, "diff_sha256": None, "changed": ["no commit yet"]}
    exclude = ledger_exclusion(root)
    status = git(root, "status", "--porcelain", "--untracked-files=all", "--", ".", *exclude)
    changed = sorted(line[3:] for line in status.splitlines())
    diff = git(root, "diff", "--no-ext-diff", "--no-textconv", "HEAD", "--", ".", *exclude)
    return {"commit": commit, "dirty": bool(changed),
            "diff_sha256": sha256_bytes(diff.encode()) if changed else None, "changed": changed[:50]}


def tracked(root, path):
    """Is the file in Git's index? A file that is not can be changed without the change showing anywhere."""
    path = public(path)
    if root is None or not path.is_relative_to(root):
        return False
    return git_run(root, "ls-files", "--error-unmatch", "--", str(path)).returncode == 0


def differs_from_commit(root, also=(), commit="HEAD"):
    """Files of the judge, and the files named in also, whose content is not what the commit holds. This reads the
    files that are running themselves: Git can be told to overlook a change, and it says nothing about ignored
    files, where a planted compiled module could hide. The ledger and gate/out are not part of the judge."""
    if root is None or not SOURCE_DIR.is_relative_to(root):
        return ["the judge is not in a Git repository"]
    on_disk = {}    # the file of the repository -> where the content that is used lies
    for folder, folders, files in os.walk(GATE_DIR):
        folder = pathlib.Path(folder)
        if folder == GATE_DIR:
            folders[:] = [f for f in folders if f not in NOT_JUDGE]
        for name in files + [f for f in folders if (folder / f).is_symlink()]:
            on_disk[public(folder / name)] = folder / name
    others = [public(p) for p in also]
    wanted = [SOURCE_DIR, *[p for p in others if p.is_relative_to(root)]]
    listing = git(root, "ls-tree", "-r", "-z", "--full-tree", commit, "--", *[str(p.relative_to(root)) for p in wanted])
    committed = {}
    for entry in filter(None, listing.split("\0")):
        about, name = entry.split("\t", 1)
        mode, _, digest = about.split()
        path = root / name
        if not path.is_relative_to(SOURCE_DIR / "ledger"):
            committed[path] = (mode, digest)
    for path in others:
        read = private(path)
        if read.is_file():
            on_disk[path] = read
    wrong = sorted(set(on_disk) ^ set(committed))
    both = sorted(set(on_disk) & set(committed))
    plain = [p for p in both if not on_disk[p].is_symlink() and committed[p][0] != "120000"]
    wrong += [p for p in both if p not in plain]
    if plain:
        done = git_run(root, "hash-object", "--no-filters", "--stdin-paths",
                       input="".join(f"{on_disk[p]}\n" for p in plain))
        if done.returncode != 0:
            raise JudgeError(f"git hash-object failed: {done.stderr.strip()}")
        wrong += [p for p, digest in zip(plain, done.stdout.split()) if digest != committed[p][1]]
    return [str(p.relative_to(root)) if p.is_relative_to(root) else str(p) for p in wrong]


def code_identity(root, commit="HEAD"):
    """One hash over every committed file except the ledger: committing a result does not make it new code."""
    if root is None:
        return None
    ledger = str((SOURCE_DIR / "ledger").relative_to(root)) + "/" if SOURCE_DIR.is_relative_to(root) else None
    try:
        listing = git(root, "ls-tree", "-r", "--full-tree", commit)
    except JudgeError:
        return None
    kept = [line for line in listing.splitlines() if not (ledger and line.split("\t", 1)[1].startswith(ledger))]
    return sha256_bytes("\n".join(kept).encode())


def ledger_exclusion(root):
    ledger = SOURCE_DIR / "ledger"
    return [f":(exclude){ledger.relative_to(root)}"] if ledger.is_relative_to(root) else []


def find_clang(root):
    chosen = os.environ.get("SYRINGE_CLANG")
    names = [chosen] if chosen else []
    if root is not None:
        names += sorted(map(str, root.glob(".tools/llvm/usr/lib/llvm/*/bin/clang")), reverse=True)
    names += ["clang", *(f"clang-{v}" for v in range(23, 18, -1))]
    for name in names:
        path = shutil.which(name)
        if path:
            return pathlib.Path(path).resolve()
    raise JudgeError("Clang was not found. Run tools/setup.py, or set SYRINGE_CLANG.")


def first_line(argv):
    try:
        done = subprocess.run([str(a) for a in argv], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = (done.stdout or done.stderr).strip()
    return text.splitlines()[0] if text else None


def pins(root):
    """Every pinned dependency, from every deps.json in the repository: {file: {name: {version, sha256}}}."""
    if root is None:
        return {}
    listed = git(root, "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", "deps.json", "*/deps.json")
    result = {}
    for name in sorted(filter(None, listed.split("\0"))):
        path = root / name
        if not path.exists():
            continue
        try:
            entries = json.loads(path.read_text())
            result[name] = {key: {"version": item["version"], "sha256": item["sha256"]}
                            for key, item in entries.items() if "version" in item and "sha256" in item}
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise JudgeError(f"{name} cannot be read as a list of pins: {error!r}") from error
    return result


def installed_problems(root, pinned):
    """Pinned tools that can be asked for their version must give the pinned one."""
    problems = []
    blood = pinned.get("tools/deps.json", {}).get("blood")
    if blood:
        number = blood["version"].removeprefix("v")
        binary = root / ".tools" / f"blood-{number}" / "blood"
        got = first_line([binary, "--version"]) if binary.exists() else None
        if not got or not re.match(rf"blood {re.escape(number)}(?![\w.])", got):
            problems.append(f"the pin says Blood {number}, the installed tool says {got!r}")
    return problems


def tool_versions(root, clang):
    """Versions of the tools the judge uses that are not pinned."""
    versions = {name: first_line([name, "--version"]) for name in ("gcc", "ld", "readelf", "objcopy", "bwrap", "python3")}
    versions["clang"] = first_line([clang, "--version"])
    return versions


def judge_hash():
    """One hash over the judge's own sources."""
    files = sorted([*GATE_DIR.glob("judge/*.py"), *GATE_DIR.glob("runtime/**/*"), GATE_DIR / "run.py"])
    lines = "".join(f"{p.relative_to(GATE_DIR)} {sha256_file(p)}\n" for p in files if p.is_file())
    return sha256_bytes(lines.encode())
