#!/usr/bin/env python3
"""Build the corpus, run Ghidra on the stripped programs, score against the truth.

Usage: baseline.py [--quick] [--work DIR] [--jobs N] [--out FILE]
       baseline.py --compare STORED.json NEW.json [--subset]
--subset: NEW.json holds only some of the programs.
--quick: only the programs and configurations listed under "quick" in corpus.json.
"""
import argparse, concurrent.futures, json, pathlib, sys

import build, compare, ghidra, score

HERE = pathlib.Path(__file__).resolve().parent


def one(work, config, name, prototypes):
    program = work / config / name
    truth = json.loads(program.with_name(name + ".truth.json").read_text())
    given = None
    if prototypes:
        given = program.with_name(name + ".prototypes.json")
        given.write_text(json.dumps(truth["prototypes"]))
    row = {"config": config + ("+prototypes" if prototypes else ""), "program": name}
    try:
        r = ghidra.analyze(program, given)
    except ghidra.Failed as e:
        # Stays in the table and makes the run fail.
        return {**row, "failed": str(e).splitlines()[0]}
    (program.with_name(name + (".proto" if prototypes else "") + ".ghidra.json")).write_text(json.dumps(r))
    row.update(binary_sha256=r["program"]["sha256"], result_digest=compare.digest(r), text_digest=compare.text_digest(r),
               score=score.score(truth, r), run=r["run"])
    if prototypes:
        applied = r["prototypes_applied"]
        row["prototypes"] = {k: applied[k] for k in ("applied", "functions_created", "thunks_skipped")}
        row["prototypes"]["failed"] = len(applied["failed"])
    return row


def measure(work, only=None, jobs=2, configs=None, prototype_configs=("gcc-O2",)):
    work = pathlib.Path(work).resolve()
    built = build.build(work, *build.select(only, configs))
    plan = [(c, n, False) for c, n in built] + [(c, n, True) for c, n in built if c in prototype_configs]
    rows = []
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        futures = [pool.submit(one, work, *p) for p in plan]
        for f in concurrent.futures.as_completed(futures):
            row = f.result()
            rows.append(row)
            print(f"[{len(rows)}/{len(plan)}] {row['config']}/{row['program']}"
                  f"{' FAILED ' + row['failed'] if 'failed' in row else ''}", file=sys.stderr, flush=True)
    rows.sort(key=lambda r: (r["config"], r["program"]))
    return {"settings": ghidra.SETTINGS, "ghidra": ghidra.fetch.DEPS["ghidra"]["version"], "rows": rows}


def percent(part, whole):
    return f"{100 * part / whole:.2f}" if whole else "-"


def table(result):
    """Counts and shares per configuration, over all programs together."""
    groups = {}
    for r in result["rows"]:
        groups.setdefault(r["config"], []).append(r)
    head = ("config", "programs", "functions", "found%", "false", "insns", "found%", "false",
            "failed", "real ok%", "w/ warning")
    lines = [head]
    for config, rows in groups.items():
        t = score.add(r["score"] for r in rows if "score" in r)
        lines.append((config, len(rows), t["starts_truth"], percent(t["starts_found"], t["starts_truth"]),
                      t["starts_false"], t["insns_truth"], percent(t["insns_found"], t["insns_truth"]),
                      t["insns_false"], t["decompile_failed"],
                      percent(t["real_decompiled"], t["starts_truth"]), t["real_decompiled_with_warning"]))
    widths = [max(len(str(line[i])) for line in lines) for i in range(len(head))]
    return "\n".join("  ".join(str(v).rjust(w) for v, w in zip(line, widths)) for line in lines)


def changes(stored, new, subset=False):
    """Every way a new result disagrees with the stored one.

    subset: only some programs were measured. Otherwise a stored row that is absent counts too.
    """
    old = {(r["config"], r["program"]): r for r in stored["rows"]}
    out = []
    if stored["settings"] != new["settings"] or stored["ghidra"] != new["ghidra"]:
        out.append("settings or Ghidra version changed")
    for r in new["rows"]:
        key = f"{r['config']}/{r['program']}"
        o = old.get((r["config"], r["program"]))
        if "failed" in r:
            out.append(f"{key}: failed: {r['failed']}")
        elif o is None:
            out.append(f"{key}: not in the stored results")
        else:
            out += [f"{key}: {k} was {o['score'][k]}, now {v}" for k, v in r["score"].items() if o["score"].get(k) != v]
            for k in ("binary_sha256", "result_digest"):
                if o[k] != r[k]:
                    out.append(f"{key}: {k} differs")
    if not subset:
        measured = {(r["config"], r["program"]) for r in new["rows"]}
        out += [f"{c}/{p}: stored, but not measured now" for c, p in old if (c, p) not in measured]
    if not new["rows"]:
        out.append("nothing was measured")
    return out


def notes(stored, new):
    """Measurements whose C text or function ranges are not the stored ones. Ghidra does that."""
    old = {(r["config"], r["program"]): r.get("text_digest") for r in stored["rows"]}
    return [f"{r['config']}/{r['program']}" for r in new["rows"]
            if "failed" not in r and old.get((r["config"], r["program"]), r["text_digest"]) != r["text_digest"]]


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--quick", action="store_true")
    a.add_argument("--work", default=HERE / "out" / "corpus")
    a.add_argument("--jobs", type=int, default=2)
    a.add_argument("--out")
    a.add_argument("--compare", nargs=2, metavar="FILE")
    a.add_argument("--subset", action="store_true")
    args = a.parse_args()
    if args.compare:
        x, y = (json.loads(pathlib.Path(p).read_text()) for p in args.compare)
        found = changes(x, y, args.subset)
        for key in notes(x, y):
            print(f"note: {key}: C text or function ranges differ from the stored run")
        print("\n".join(found) or f"the same: {len(y['rows'])} results")
        sys.exit(1 if found else 0)
    quick = build.CORPUS["quick"] if args.quick else {"programs": None, "configs": None}
    result = measure(args.work, quick["programs"], args.jobs, quick["configs"])
    if args.out:
        rows = ",\n".join(json.dumps(r, sort_keys=True) for r in result["rows"])
        pathlib.Path(args.out).write_text('{"settings": %s,\n"ghidra": %s,\n"rows": [\n%s\n]}\n' % (
            json.dumps(result["settings"]), json.dumps(result["ghidra"]), rows))
    print(table(result))
    sys.exit(1 if any("failed" in r for r in result["rows"]) else 0)


if __name__ == "__main__":
    main()
