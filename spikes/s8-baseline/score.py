"""Compare one Ghidra result with the truth of the same program. All counts, no percentages."""


def score(truth, result):
    lo, hi = truth["text"]
    starts = {f["start"] for f in truth["functions"] if not f["cold"]}
    cold = {f["start"] for f in truth["functions"] if f["cold"]}
    functions = {f["entry"]: f for f in result["functions"] if not f["external"] and lo <= f["entry"] < hi}
    found = set(functions)

    real, nops, padding = set(truth["instructions"]), set(truth["nops"]), set(truth["padding"])
    got = {a for a, _ in result["instructions"] if lo <= a < hi}

    decompiled = [f for f in functions.values() if "c" in f]
    good = [f for f in decompiled if f["entry"] in starts]
    return {
        "starts_truth": len(starts),
        "starts_found": len(starts & found),
        "starts_false": len(found - starts),
        "starts_false_at_cold_part": len((found - starts) & cold),
        "insns_truth": len(real),
        "insns_found": len(real & got),
        "insns_missed_nops": len(nops - got),
        "insns_false": len(got - real - padding),
        "insns_padding_decoded": len(got & padding),
        # Of everything Ghidra called a function in .text:
        "functions": len(functions),
        "decompile_failed": len(functions) - len(decompiled),
        "decompile_timed_out": sum(f.get("error") == "timed out" for f in functions.values()),
        "decompilers_killed": result.get("decompilers_killed_for_memory", 0),
        # Of the functions that really exist (a missed one counts against this):
        "real_decompiled": len(good),
        "real_decompiled_with_warning": sum("WARNING:" in f["c"] for f in good),
        "real_decompiled_bad_data": sum("halt_baddata" in f["c"] or "Bad instruction" in f["c"] for f in good),
    }


def add(rows):
    total = {}
    for r in rows:
        for k, v in r.items():
            total[k] = total.get(k, 0) + v
    return total
