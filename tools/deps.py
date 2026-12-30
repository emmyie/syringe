#!/usr/bin/env python3
"""Keep every pinned dependency up to date.

  deps.py check            Compare all pins with the newest releases.
                           Exit code: 0 all current, 1 something is outdated, 2 something could not be checked.
  deps.py update [NAME..]  Update outdated pins one at a time. Each update must pass the project's checks,
                           otherwise the old version comes back.

Pins live in files called deps.json: tools/deps.json for the toolchain, and one in any other folder that
downloads something. Folders that git ignores (the local-only judge, spikes and fuzzing) are walked too,
so their pins are still checked. Each entry has:
  track    "github:owner/repo" (releases), "github-tags:owner/repo" (tags) or "sqlite" (sqlite.org)
  version  the exact tag or version number
  asset    regular expression for the release file's name (only for "github:")
  url, sha256
  commit   optional, only for "github:": the commit of that tag, for scripts that also need the source
  hold     optional {"prefix", "why"}: stay on versions that start with this prefix
  notes    optional regular expression for release files that describe changes; they go to .tools/notes/

src/package.lock pins Blood's own packages. They must be of the same commit as the compiler.

An update of the Blood compiler (track github:anomalyco/blood) also runs Blood's own upgrade steps
(blood guide upgrading) once the new compiler is installed, in a scratch copy of the workspace that
tools/build.py assembles: blood pkg update moves src/package.lock to the new tag, and
blood rewrite --to NEW --from OLD --apply applies the bundled migrations. The results are copied back
into src/ only when every step has succeeded, and a rewrite that is blocked or stops at a bridge
release refuses the update. Migration .Note entries and the UPGRADE.md files kept in .tools/notes/
name changes that no tool applies or detects: read them. When the checks pass, .tools/blood-src is
checked out at the new tag, if it is clean.

After an update, the check.sh files that it can affect run with --quick. One that contains the line
"# measures time" runs alone, the others run side by side.
"""
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import build
import setup

ROOT, TOOLS = setup.ROOT, setup.TOOLS
TIMED = "# measures time"
BLOOD = "github:anomalyco/blood"
UNSTABLE = re.compile(r"(alpha|beta|rc|pre|dev|nightly|snapshot)[-._]?\d*", re.I)


class CannotCheck(Exception):
    pass


def get(url):
    # Anonymous requests to GitHub's API are strictly limited, so use the gh tool when it is logged in.
    if url.startswith("https://api.github.com/") and shutil.which("gh"):
        done = subprocess.run(["gh", "api", url.removeprefix("https://api.github.com/")], capture_output=True)
        if done.returncode == 0:
            return done.stdout
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "dependency-check"})
        with urllib.request.urlopen(request, timeout=60) as r:
            return r.read()
    except (OSError, urllib.error.URLError) as e:
        raise CannotCheck(f"{url}: {e}") from e


def number(version):
    """'v0.0.23' -> (0, 0, 23), 'Ghidra_12.2_build' -> (12, 2)"""
    found = re.search(r"\d+(?:\.\d+)*", version)
    return tuple(map(int, found.group().split("."))) if found else ()


def github_releases(repo):
    found = json.loads(get(f"https://api.github.com/repos/{repo}/releases?per_page=50"))
    return [r for r in found if not r["draft"] and not r["prerelease"] and not UNSTABLE.search(r["tag_name"])]


def candidates(item):
    """All stable versions as {version: details}. Details hold what is needed to pin that version."""
    kind, _, where = item["track"].partition(":")
    if kind == "github":
        result = {}
        for release in github_releases(where):
            files = [a for a in release["assets"] if re.fullmatch(item["asset"], a["name"])]
            result[release["tag_name"]] = {"files": files, "all": release["assets"]}
        return result
    if kind == "github-tags":
        if item["version"] not in item["url"]:
            raise CannotCheck("the url does not contain the version, so the next one cannot be derived")
        tags = json.loads(get(f"https://api.github.com/repos/{where}/tags?per_page=100"))
        return {t["name"]: {"url": item["url"].replace(item["version"], t["name"])}
                for t in tags if number(t["name"]) and not UNSTABLE.search(t["name"])}
    if kind == "sqlite":
        page = get("https://sqlite.org/download.html").decode()
        row = re.search(r"^PRODUCT,([\d.]+),(\d+/sqlite-amalgamation-\d+\.zip),\d+,([0-9a-f]{64})", page, re.M)
        if not row:
            raise CannotCheck("sqlite.org: the download page no longer has the expected table")
        return {row[1]: {"url": f"https://sqlite.org/{row[2]}", "sha3": row[3]}}
    raise CannotCheck(f"no way to check \"{item['track']}\"")


def tag_date(item, tag):
    repo = item["track"].partition(":")[2]
    return json.loads(get(f"https://api.github.com/repos/{repo}/commits/{tag}"))["commit"]["committer"]["date"]


def newest_of(item, versions):
    """The highest version, without the trap of old numbering: r131 or v1.04 can be older than v1.3.0.

    A tag only counts as newer than the pinned one if its commit is newer too.
    """
    pinned = item["version"]
    higher = sorted((v for v in versions if number(v) > number(pinned)), key=number, reverse=True)
    if not higher or not item["track"].startswith("github"):
        return higher[0] if higher else pinned
    style = lambda v: re.match(r"\D*", v).group()
    since, old_styles = tag_date(item, pinned), set()
    for v in higher:
        if style(v) in old_styles:
            continue
        if tag_date(item, v) > since:
            return v
        if style(v) != style(pinned):
            old_styles.add(style(v))
    return pinned


def look(item):
    """Return (newest allowed version, its details, a remark or None)."""
    found = candidates(item)
    if not found:
        raise CannotCheck("no stable release found")
    if item["track"].startswith("github:") and not found.get(item["version"], {"files": 1})["files"]:
        raise CannotCheck("no file of the pinned release matches \"asset\", so an update would fail; "
                          "for source archives use \"github-tags:\"")
    newest = newest_of(item, found)
    hold, remark = item.get("hold"), None
    if hold:
        allowed = [v for v in found if v.startswith(hold["prefix"])]
        if not allowed:
            raise CannotCheck(f"no release starts with {hold['prefix']}")
        best = newest_of(item, allowed)
        if number(newest) > number(best):
            remark = f"{newest} exists, held at {hold['prefix']}* because: {hold['why']}"
        newest = best
    if newest == item["version"]:
        # A release file that changes after publication is a warning sign.
        for f in found.get(item["version"], {}).get("files", []):
            digest = (f.get("digest") or "").removeprefix("sha256:")
            if f["browser_download_url"] == item["url"] and digest and digest != item["sha256"]:
                raise CannotCheck(f"the file behind {item['version']} was replaced upstream; do not use it before finding out why")
    return newest, found.get(newest), remark


def pin_files():
    """Every deps.json in the project, including the local-only folders that git ignores."""
    skip = {".git", ".tools", "build", "docs", "out", "__pycache__"}
    found = []
    for folder, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in skip]
        if "deps.json" in files:
            found.append(pathlib.Path(folder) / "deps.json")
    return sorted(found)


def look_safely(row):
    path, name, item = row
    try:
        return (path, name, item, *look(item), None)
    except CannotCheck as e:
        return (path, name, item, None, None, None, str(e))
    except (KeyError, TypeError, AttributeError, ValueError) as e:
        return (path, name, {"version": "?"}, None, None, None, f"the entry or the answer is malformed: {e!r}")


def survey():
    """Look at every pin: rows of (file, name, item, newest, details, remark, problem)."""
    rows, items = [], []
    for path in pin_files():
        try:
            items += [(path, name, item) for name, item in json.loads(path.read_text()).items()]
        except (ValueError, AttributeError) as e:
            rows.append((path, "?", {"version": "?"}, None, None, None, f"cannot read the file: {e}"))
    with ThreadPoolExecutor(8) as pool:
        rows += pool.map(look_safely, items)
    if not rows:
        rows.append((ROOT / "deps.json", "?", {"version": "?"}, None, None, None, "no pins found"))
    return rows


def look_at_lock(rows):
    """Blood's own packages in src/package.lock belong to one release of the compiler: (current, outdated, unknown)."""
    lock = ROOT / "src" / "package.lock"
    if not lock.exists():
        return [], [], []
    pins = [item for _, _, item, *_ in rows if item.get("track") == BLOOD and item.get("commit")]
    parts = lock.read_text().split("LockedDep {")[1:]
    if len(pins) != 1 or not parts:
        return [], [], ["src/package.lock: cannot be compared with the pin of the compiler"]
    current, outdated, unknown = [], [], []
    for part in parts:
        found = {k: re.search(rf'^\s*{k}: "([^"]*)"', part, re.M) for k in ("name", "url", "commit")}
        name, url, commit = (found[k].group(1) if found[k] else "?" for k in ("name", "url", "commit"))
        where = f"{name} (src/package.lock)"
        if url.removesuffix(".git") != "https://github.com/" + BLOOD.partition(":")[2]:
            unknown.append(f"{where}: comes from {url}, which no deps.json pins")
        elif commit != pins[0]["commit"]:
            outdated.append(f"{where}: not the one of Blood {pins[0]['version']}")
        else:
            current.append(f"current   {where}")
    return current, outdated, unknown


def check():
    rows = survey()
    lines, outdated, unknown = look_at_lock(rows)
    for path, name, item, newest, _, remark, problem in rows:
        where = f"{name} {item['version']} ({path.relative_to(ROOT)})"
        if problem:
            unknown.append(f"{where}: {problem}")
        elif newest != item["version"]:
            outdated.append(f"{where}: {newest} is out")
        else:
            lines.append(f"current   {where}")
        if remark:
            lines.append(f"held      {where}: {remark}")
    print("\n".join(lines + [f"OUTDATED  {x}" for x in outdated] + [f"UNKNOWN   {x}" for x in unknown]))
    return 1 if outdated else 2 if unknown else 0


def tools_in_use():
    for p in pathlib.Path("/proc").glob("[0-9]*/exe"):
        try:
            if pathlib.Path(os.readlink(p)).is_relative_to(TOOLS):
                return p.parent.name
        except OSError:
            continue
    return None


def new_pin(item, version, details):
    """Download the new version and return its pin. The hash must match the one the publisher states, if any."""
    stated = None
    if "files" in details:
        if len(details["files"]) != 1:
            raise CannotCheck(f"{version} has {len(details['files'])} files that match \"{item['asset']}\", expected 1")
        url = details["files"][0]["browser_download_url"]
        stated = ("sha256", (details["files"][0].get("digest") or "").removeprefix("sha256:"))
    else:
        url = details["url"]
        if "sha3" in details:
            stated = ("sha3_256", details["sha3"])
    print(f"  downloading {url}")
    data = get(url)
    if stated and stated[1]:
        if hashlib.new(stated[0], data).hexdigest() != stated[1]:
            raise CannotCheck(f"{url} does not match the hash its publisher states")
    else:
        print("  warning: the publisher states no hash, so this download is taken as it is")
    pin = {**item, "version": version, "url": url, "sha256": hashlib.sha256(data).hexdigest()}
    if "commit" in item:
        repo = item["track"].partition(":")[2]
        pin["commit"] = json.loads(get(f"https://api.github.com/repos/{repo}/commits/{version}"))["sha"]
    return pin


def save_notes(name, item, newest):
    """Keep the upgrade notes of every release between the old and the new version."""
    if not item.get("notes") or not item["track"].startswith("github:"):
        return
    for release in github_releases(item["track"].partition(":")[2]):
        if not number(item["version"]) < number(release["tag_name"]) <= number(newest):
            continue
        folder = TOOLS / "notes" / f"{name}-{release['tag_name']}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "release.md").write_text(release["body"] or "")
        for f in release["assets"]:
            if re.fullmatch(item["notes"], f["name"]):
                (folder / pathlib.Path(f["name"]).name).write_bytes(get(f["browser_download_url"]))
        print(f"  notes: {folder.relative_to(ROOT)}")


def assemble_workspace(workspace):
    """Put the workspace that tools/build.py assembles (with the window) into an empty folder and commit
    it there, so that blood rewrite --apply accepts the tree: it refuses uncommitted changes."""
    done = subprocess.run([sys.executable, str(ROOT / "tools" / "build.py"), "assemble", "--window"],
                          cwd=ROOT, capture_output=True, text=True)
    if done.returncode:
        raise CannotCheck(f"tools/build.py assemble --window failed: {(done.stdout + done.stderr).strip()[-600:]}")
    shutil.copytree(ROOT / "build" / "ws", workspace, ignore=shutil.ignore_patterns(".blood"))
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=deps.py", "-c", "user.email=deps@localhost", "-c", "commit.gpgsign=false",
                  "commit", "-q", "-m", "workspace"]):
        done = subprocess.run(["git", "-C", str(workspace), *args], capture_output=True, text=True)
        if done.returncode:
            raise CannotCheck(f"git {args[0]} failed in the scratch workspace: {done.stderr.strip()[-600:]}")


def blood_in(workspace, *args):
    """Run blood in a workspace folder with the project's own tools, as tools/build.py does."""
    command = '. "$1"; cd "$2"; shift 2; exec blood "$@"'
    environment = dict(os.environ, BLOOD_PKG_CACHE=str(build.CACHE.parent / "blood-packages"))
    if os.environ.get("SYRINGE_BLOOD_REPO"):
        environment["BLOOD_PKG_OFFICIAL_REPO"] = os.environ["SYRINGE_BLOOD_REPO"]
    return subprocess.run(["sh", "-c", command, "sh", str(TOOLS / "env.sh"), str(workspace), *args],
                          env=environment, capture_output=True, text=True)


def update_lockfile(workspace):
    """Move the scratch workspace's package.lock to the new compiler's tag."""
    done = blood_in(workspace, "pkg", "update")
    if done.returncode:
        raise CannotCheck(f"blood pkg update failed: {(done.stdout + done.stderr).strip()[-600:]}")


def check_summary(summary):
    """Refuse a rewrite summary that was blocked or stopped early; return its notes as report lines."""
    blocked = summary.get("blocked") or []
    if blocked:
        why = "; ".join(f"{b.get('path')}: {b.get('message')}" for b in blocked[:3])
        raise CannotCheck(f"blood rewrite is blocked, nothing was written: {why}")
    if summary.get("requested_to"):
        raise CannotCheck(f"blood rewrite stopped at {summary.get('to')} (asked for {summary['requested_to']}), "
                          "a bridge or .Replace boundary: pin that release first, then run deps.py update again")
    return [f"{n.get('path')}:{n.get('line')}: {n.get('symbol') or ''} {n.get('message')}".strip()
            for n in summary.get("notes") or []]


def rewrite_workspace(workspace, old, new):
    """Apply Blood's bundled migrations for (old, new] in the scratch workspace. Returns (summary, notes).
    Raises CannotCheck when the rewrite failed, was blocked, or stopped early; nothing has then been
    copied back to src/."""
    done = blood_in(workspace, "rewrite", "--to", new.removeprefix("v"), "--from", old.removeprefix("v"),
                    "--apply", "--json")
    try:
        summary = json.loads(done.stdout)
    except ValueError:
        raise CannotCheck(f"blood rewrite gave no JSON summary (exit {done.returncode}): "
                          f"{(done.stdout + done.stderr).strip()[-600:]}")
    notes = check_summary(summary)
    if done.returncode or not summary.get("ok"):
        raise CannotCheck(f"blood rewrite failed (exit {done.returncode}): "
                          f"{summary.get('message') or summary.get('error') or done.stdout.strip()[-600:]}")
    return summary, notes


def restore_sources(snapshot):
    """Put back the old bytes of every file an update changed in src/."""
    for path, old in snapshot.items():
        path.write_bytes(old)


def copy_back(workspace, rels):
    """Copy rewritten files from the scratch workspace to their counterparts in src/, reading every file
    before writing any, so a failure leaves src/ untouched. Returns ({src file: old bytes}, warnings)."""
    plans, warnings = [], []
    for rel in sorted(set(rels)):
        if pathlib.PurePosixPath(rel).is_absolute() or ".." in pathlib.PurePosixPath(rel).parts:
            warnings.append(f"refused path outside the workspace: {rel}")
            continue
        if rel == "workspace.blood":
            continue                      # generated by tools/build.py, not a source
        source, target = workspace / rel, ROOT / "src" / rel
        if not source.is_file():
            continue
        if not target.is_file():
            warnings.append(f"rewritten file has no counterpart in src/: {rel}")
            continue
        old, new = target.read_bytes(), source.read_bytes()
        if old != new:
            plans.append((target, old, new))
    snapshot = {target: old for target, old, _ in plans}
    try:
        for target, _, new in plans:
            target.write_bytes(new)
    except BaseException:
        restore_sources(snapshot)
        raise
    return snapshot, warnings


def blood_steps(name, item, newest):
    """Blood's own upgrade steps for a new compiler, once it is installed: the lockfile, then the bundled
    migrations (blood guide upgrading). Runs in a scratch copy of the assembled workspace and copies the
    results into src/ only when every step has succeeded. Returns ({src file: old bytes}, report lines);
    raises CannotCheck, leaving src/ untouched, when a step fails."""
    old = item["version"]
    with tempfile.TemporaryDirectory(prefix="syringe-deps-") as temp:
        workspace = pathlib.Path(temp) / "ws"
        assemble_workspace(workspace)
        rels = []
        if (ROOT / "src" / "package.lock").is_file():
            update_lockfile(workspace)
            rels.append("package.lock")
        summary, notes = rewrite_workspace(workspace, old, newest)
        rels += [f["path"] for f in summary.get("files", [])]
        # Everything that can fail runs before copy_back, which is the last step: after it only
        # string building follows, so an exception can never lose the rollback snapshot.
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        crossed = sorted(p.name for p in (TOOLS / "notes").glob(f"{name}-*")
                         if number(p.name[len(name) + 1:]) and number(old) < number(p.name[len(name) + 1:]) <= number(newest))
        snapshot, warnings = copy_back(workspace, rels)
    report = [f"blood: migrations {old} -> {newest} run, {len(snapshot)} files changed in src/"
              + (" (including src/package.lock)" if ROOT / "src" / "package.lock" in snapshot else "")]
    report += [f"blood: note, a manual edit is needed: {line}" for line in notes]
    report += [f"blood: {line}" for line in warnings]
    if dirty:
        report.append("blood: the working tree has uncommitted changes; the migrations were applied on top of them")
    if crossed:
        report.append("blood: read " + ", ".join(f".tools/notes/{folder}/UPGRADE.md" for folder in crossed)
                      + "; silent behavior changes are not checked automatically")
    return snapshot, report


def checkout_blood_src(tag):
    """Check .tools/blood-src out at the pinned tag, so reading Blood's source matches the compiler.
    Only reports: a clone that is missing, dirty or unreachable does not fail the update."""
    folder = TOOLS / "blood-src"
    if not (folder / ".git").is_dir():
        return "blood: no .tools/blood-src clone to check out"
    if subprocess.run(["git", "-C", str(folder), "status", "--porcelain"],
                      capture_output=True, text=True).stdout.strip():
        return f"blood: .tools/blood-src has uncommitted changes; left as it is (wanted {tag})"
    fetched = subprocess.run(["git", "-C", str(folder), "fetch", "-q", "origin", f"+refs/tags/{tag}:refs/tags/{tag}"],
                             capture_output=True, text=True)
    if fetched.returncode:
        return f"blood: could not fetch {tag} in .tools/blood-src: {fetched.stderr.strip()[-300:]}"
    done = subprocess.run(["git", "-C", str(folder), "checkout", "-q", tag], capture_output=True, text=True)
    if done.returncode:
        return f"blood: could not check out {tag} in .tools/blood-src: {done.stderr.strip()[-300:]}"
    return f"blood: .tools/blood-src is now at {tag}"


def run_checks(path):
    """Run the quick checks that this pin file can affect and return those that failed."""
    if path == setup.PINS:
        scripts = sorted([*ROOT.glob("spikes/*/check.sh"), *ROOT.glob("tools/ui-patch/check.sh"), *ROOT.glob("gate/check.sh")])
    else:
        scripts = [path.parent / "check.sh"]
    if not scripts:
        return ["no checks found"]
    def run(script):
        if not script.exists():
            return script, 1, "the script is missing"
        done = subprocess.run(["sh", "-c", '. "$0"/env.sh && exec "$1" --quick', str(TOOLS), str(script)],
                              cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return script, done.returncode, done.stdout.decode(errors="replace")

    # Checks that measure time run alone, because others beside them would falsify the result.
    alone = [s for s in scripts if s.exists() and TIMED in s.read_text()]
    failed = []
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(run, [s for s in scripts if s not in alone]))
    for script, code, log in results + [run(s) for s in alone]:
        label = str(script.relative_to(ROOT))
        print(f"  {'pass' if code == 0 else 'FAIL'}  {label}")
        if code:
            print("    " + "\n    ".join(log.splitlines()[-15:]))
            failed.append(label)
    return failed


def install(path):
    if path == setup.PINS:
        return subprocess.run([sys.executable, ROOT / "tools" / "setup.py"], stdout=subprocess.DEVNULL).returncode == 0
    return True


def prune(name, keep):
    """Keep the new and the previous version of a tool, remove older ones."""
    for old in TOOLS.glob(f"{name}-[0-9]*"):
        if old.name not in keep:
            shutil.rmtree(old)


def update(names):
    rows, bad = survey(), 0
    missing = set(names) - {r[1] for r in rows}
    if missing:
        sys.exit(f"deps: not pinned anywhere: {', '.join(sorted(missing))}")
    for path, name, item, newest, details, _, problem in rows:
        if names and name not in names:
            continue
        if problem:
            print(f"{name}: could not be checked: {problem}")
            bad += 1
            continue
        if newest == item["version"]:
            continue
        print(f"{name}: {item['version']} -> {newest}")
        user = tools_in_use() if path == setup.PINS else None
        if user:
            print(f"  not updated: process {user} is using the tools in .tools/. Update when nothing is being built.")
            bad += 1
            continue
        before, snapshot = path.read_text(), {}
        try:
            save_notes(name, item, newest)
            pins = json.loads(before)
            pins[name] = new_pin(item, newest, details)
        except CannotCheck as e:
            print(f"  not updated: {e}")
            bad += 1
            continue
        try:
            path.write_text(json.dumps(pins, indent=2, ensure_ascii=False) + "\n")
            if not install(path):
                failed = ["the setup itself"]
            else:
                if item.get("track") == BLOOD:
                    snapshot, report = blood_steps(name, item, newest)
                    for line in report:
                        print("  " + line)
                failed = run_checks(path)
        except CannotCheck as e:
            path.write_text(before)
            restore_sources(snapshot)
            install(path)
            print(f"  not updated: {e}")
            bad += 1
            continue
        except BaseException:
            path.write_text(before)
            restore_sources(snapshot)
            install(path)
            raise
        if failed:
            path.write_text(before)
            restore_sources(snapshot)
            install(path)
            print(f"  back on {item['version']}, because these failed: {', '.join(failed)}. Repeating them with the old version:")
            still = run_checks(path)
            print("  they fail with the old version too, so the update may not be the cause" if still
                  else "  they pass with the old version, so the update breaks them")
            bad += 1
            continue
        if item.get("track") == BLOOD:
            print("  " + checkout_blood_src(newest))
        if path == setup.PINS:
            prune(name, {setup.folder(name, pins[name]), setup.folder(name, item)})
        print("  updated, all checks passed")
    return 1 if bad else 0


def main():
    args = sys.argv[1:]
    if args == ["check"]:
        sys.exit(check())
    if args[:1] == ["update"] and not any(a.startswith("-") for a in args[1:]):
        sys.exit(update(args[1:]))
    sys.exit(__doc__)


if __name__ == "__main__":
    main()
