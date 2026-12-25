#!/usr/bin/env python3
"""Run the pinned Ghidra without a window on one ELF or PE program and write JSON.

Usage: ghidra.py PROGRAM -o OUT.json [--prototypes FILE] [--log FILE]

Every run gets a new folder for the project, the home folder, settings, caches and temporary
files, under $TMPDIR, and it is deleted afterwards.
"""
import argparse, hashlib, json, os, pathlib, shutil, signal, subprocess, sys, tempfile, time

import fetch

HERE = pathlib.Path(__file__).resolve().parent

# Fixed settings. They are written into every output.
SETTINGS = {
    "max_cpu": 1,
    "analysis_timeout_s": 900,
    "decompile_timeout_s": 60,
    "java_heap": "2G",
    # One decompiler process. The function it is working on then fails; the run goes on.
    "decompiler_memory_mb": 2048,
    "memory_limit_mb": 6144,
    "wall_timeout_s": 1500,
    "analyzers": "Ghidra's defaults for the file",
}


class Failed(Exception):
    pass


def group(pgid):
    """[(pid, name, resident MB)] of the processes in a group."""
    found, page = [], os.sysconf("SC_PAGE_SIZE")
    for p in pathlib.Path("/proc").iterdir():
        if not p.name.isdigit():
            continue
        try:
            if os.getpgid(int(p.name)) == pgid:
                pages = int((p / "statm").read_text().split()[1])
                found.append((int(p.name), (p / "comm").read_text().strip(), pages * page // (1 << 20)))
        except (OSError, ProcessLookupError):
            pass
    return found


RUNNING = {}  # process group of each run in progress: its temporary folder


def interrupted(number, frame):
    """An interrupted run leaves no Ghidra processes and no folders behind."""
    for pgid, folder in list(RUNNING.items()):
        try:
            os.killpg(pgid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        shutil.rmtree(folder, ignore_errors=True)
    os._exit(128 + number)


signal.signal(signal.SIGINT, interrupted)
signal.signal(signal.SIGTERM, interrupted)


def limited(cmd, env, cwd, log, wall_s, memory_mb, decompiler_mb):
    """Run cmd in its own process group. Kill the group when it takes too long or too much memory,
    and a single decompiler process when that one takes too much."""
    with open(log, "wb") as out:
        p = subprocess.Popen(cmd, env=env, cwd=cwd, stdout=out, stderr=out, start_new_session=True)
        RUNNING[p.pid] = cwd
        start, peak, kills = time.monotonic(), 0, set()
        try:
            while p.poll() is None:
                processes = group(p.pid)
                total = sum(mb for _, _, mb in processes)
                peak = max(peak, total)
                for pid, name, mb in processes:
                    if name == "decompile" and mb > decompiler_mb and pid not in kills:
                        os.kill(pid, signal.SIGKILL)
                        kills.add(pid)
                        total -= mb
                if total > memory_mb:
                    raise Failed(f"memory limit: more than {memory_mb} MB")
                if time.monotonic() - start > wall_s:
                    raise Failed(f"time limit: more than {wall_s} s")
                time.sleep(0.2)
        finally:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()
            del RUNNING[p.pid]
    return p.returncode, time.monotonic() - start, peak, len(kills)


def analyze(program, prototypes=None, keep_log=None, **override):
    """Return the result as a dict. Raises Failed with the reason."""
    s = {**SETTINGS, **override}
    program = pathlib.Path(program).resolve()
    ghidra, jdk = fetch.fetch("ghidra"), fetch.fetch("jdk")
    with tempfile.TemporaryDirectory(prefix="s8-ghidra-") as d:
        d = pathlib.Path(d)
        for sub in ("home", "config", "cache", "data", "run", "tmp", "project", "scripts", "in"):
            (d / sub).mkdir(mode=0o700)
        shutil.copy(HERE / "ghidra" / "Export.java", d / "scripts")
        shutil.copyfile(program, d / "in" / program.name)
        env = {
            "PATH": f"{jdk}/bin:/usr/bin:/bin", "JAVA_HOME": str(jdk), "LANG": "C.UTF-8", "TZ": "UTC",
            "HOME": str(d / "home"), "XDG_CONFIG_HOME": str(d / "config"), "XDG_CACHE_HOME": str(d / "cache"),
            "XDG_DATA_HOME": str(d / "data"), "XDG_RUNTIME_DIR": str(d / "run"), "TMPDIR": str(d / "tmp"),
            "GHIDRA_HEADLESS_MAXMEM": s["java_heap"],
            "GHIDRA_HEADLESS_JAVA_OPTIONS": f"-Duser.home={d}/home -Djava.io.tmpdir={d}/tmp -Duser.name=syringe",
        }
        script = ["Export.java", str(d / "result.json"), str(s["decompile_timeout_s"])]
        if prototypes:
            shutil.copyfile(prototypes, d / "in" / "prototypes.json")
            script.append(str(d / "in" / "prototypes.json"))
        cmd = [str(ghidra / "support" / "analyzeHeadless"), str(d / "project"), "p",
               "-import", str(d / "in" / program.name), "-scriptPath", str(d / "scripts"),
               "-postScript", *script, "-max-cpu", str(s["max_cpu"]),
               "-analysisTimeoutPerFile", str(s["analysis_timeout_s"]), "-deleteProject"]
        log = d / "log.txt"
        code, seconds, peak, kills = limited(cmd, env, d, log, s["wall_timeout_s"], s["memory_limit_mb"],
                                             s["decompiler_memory_mb"])
        if keep_log:
            shutil.copyfile(log, keep_log)
        # analyzeHeadless can exit with 0 after a script error, so the result file is what counts.
        if code != 0 or not (d / "result.json").exists():
            tail = "\n".join(log.read_text(errors="replace").splitlines()[-int(os.environ.get("S8_LOG_LINES", 25)):])
            raise Failed(f"Ghidra exit {code}, no result\n{tail}")
        result = json.loads((d / "result.json").read_text())
    result["settings"] = {**s, "mode": "known prototypes" if prototypes else "stripped program only",
                          "ghidra": fetch.DEPS["ghidra"]["version"], "jdk": fetch.DEPS["jdk"]["version"]}
    result["program"] = {"name": program.name, "sha256": hashlib.sha256(program.read_bytes()).hexdigest()}
    result["decompilers_killed_for_memory"] = kills
    # Kept apart from the rest: it differs from run to run.
    result["run"] = {"seconds": round(seconds, 1), "peak_rss_mb": peak}
    return result


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("program")
    a.add_argument("-o", "--output", required=True)
    a.add_argument("--prototypes")
    a.add_argument("--log", help="also keep Ghidra's own log here")
    args = a.parse_args()
    try:
        result = analyze(args.program, args.prototypes, args.log)
    except Failed as e:
        sys.exit(f"ghidra.py: {e}")
    pathlib.Path(args.output).write_text(json.dumps(result))
    fs = [f for f in result["functions"] if not f["external"]]
    print(f"{len(fs)} functions, {sum('c' in f for f in fs)} decompiled, "
          f"{len(result['instructions'])} instructions, {result['run']['seconds']} s, {result['run']['peak_rss_mb']} MB")


if __name__ == "__main__":
    main()
