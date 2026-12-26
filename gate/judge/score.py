"""Turn the outcome of every case into counts, shares and reasons for failing."""
OUTCOMES = ("passed", "wrong_silent", "wrong_marked", "refused", "did_not_build", "crashed", "timed_out", "skipped",
            "missing")


def reason(code, text, group=None):
    return {"code": code, "group": group, "text": text}


def selects(select, case):
    return all(case[key] in wanted for key, wanted in select.items())


def count(cases, outcomes):
    """The total comes from the cases, which come from the input set. A case without an outcome is missing."""
    counts = dict.fromkeys(OUTCOMES, 0)
    warned = 0
    for case in cases:
        outcome = outcomes.get(case["id"])
        counts[outcome["outcome"] if outcome else "missing"] += 1
        warned += bool(outcome and outcome.get("warned"))
    total = len(cases)
    handled = counts["passed"] + counts["wrong_silent"] + counts["wrong_marked"]
    share = lambda n: n / total if total else 0.0
    return {"total": total, **counts, "handled": handled, "warned": warned,
            "shares": {"handled": share(handled), "passed": share(counts["passed"]),
                       "wrong_silent": share(counts["wrong_silent"]),
                       "wrong": share(counts["wrong_silent"] + counts["wrong_marked"]),
                       "warned": share(warned), "did_not_build": share(counts["did_not_build"])}}


def score(groups, cases, outcomes):
    """(per group counts, reasons)"""
    results, reasons = {}, []
    for group in groups:
        mine = [c for c in cases if selects(group["select"], c)]
        result = results[group["name"]] = count(mine, outcomes)
        name, shares = group["name"], result["shares"]
        evaluated = result["total"] - result["skipped"]
        if evaluated < group["min_cases"]:
            reasons.append(reason("too_few_cases", f"{evaluated} cases, at least {group['min_cases']} needed", name))
        for bar, key, code in (("min_handled", "handled", "too_few_handled"), ("min_passed", "passed", "too_few_passed")):
            if shares[key] < group[bar]:
                reasons.append(reason(code, f"{key} {shares[key]:.4f} is below {group[bar]}", name))
        for bar, key, code in (("max_wrong_silent", "wrong_silent", "too_many_wrong_silent"),
                               ("max_wrong", "wrong", "too_many_wrong"),
                               ("max_warned", "warned", "too_many_warned"),
                               ("max_did_not_build", "did_not_build", "too_many_did_not_build")):
            if shares[key] > group[bar]:
                reasons.append(reason(code, f"{key} {shares[key]:.4f} is above {group[bar]}", name))

    unbarred = [c["id"] for c in cases if not any(selects(g["select"], c) for g in groups)]
    if unbarred:
        reasons.append(reason("case_without_bar", f"{len(unbarred)} cases are in no group, for example {unbarred[0]}"))
    everything = count(cases, outcomes)
    for key, code, what in (("missing", "missing_results", "have no result"),
                            ("crashed", "engine_crashed", "were lost to a crash or a bad response of the engine"),
                            ("timed_out", "engine_timed_out", "were lost to an engine that ran too long")):
        if everything[key]:
            reasons.append(reason(code, f"{everything[key]} of {everything['total']} cases {what}"))
    return results, everything, reasons


# Outcomes without a text to compare: the engine gave none for the case.
UNANSWERED = ("refused", "crashed", "timed_out", "missing")


def variant_agreement(cases, outcomes, limit, among_answered=False):
    """A renamed, stripped, reordered or moved copy of a program must be judged like the original one."""
    by_key = {}
    for case in cases:
        key = (case["part"], case["module"], case["compiler"], case["opt"], case["function"])
        by_key.setdefault(key, {})[case["variant"]] = outcomes.get(case["id"], {}).get("outcome", "missing")
    compared, differing = 0, []
    for key, variants in by_key.items():
        if "plain" not in variants:
            continue
        for variant, outcome in variants.items():
            left_out = ("skipped", *UNANSWERED) if among_answered else ("skipped",)
            if variant == "plain" or {outcome, variants["plain"]} & set(left_out):
                continue
            compared += 1
            if outcome != variants["plain"]:
                differing.append(f"{'/'.join(map(str, key))}: plain {variants['plain']}, {variant} {outcome}")
    share = len(differing) / compared if compared else 0.0
    reasons = [reason("variant_disagreement",
                      f"{len(differing)} of {compared} variants are judged unlike their plain program, "
                      f"above {limit}: special treatment of test programs, or a dependence on names or layout")] \
        if share > limit else []
    return {"compared": compared, "differing": len(differing), "examples": differing[:10]}, reasons
