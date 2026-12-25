"""What two Ghidra results say differently. `settings` and `run` are not compared."""
import hashlib, json

# Ghidra does not give these the same value on every run, even with one analysis CPU: the text of
# the C (casts, variable types and numbering) and, rarely, which addresses belong to a function.
VARYING = ("c", "ranges")
PARTS = ("entry", "name", "thunk", "external", "noreturn", "prototype", "prototype_source",
         "decompiled", "error") + VARYING


def canonical(result):
    return {
        "functions": {str(f["entry"]): {k: ("c" in f if k == "decompiled" else f.get(k)) for k in PARTS}
                      for f in result["functions"]},
        "instructions": {str(a): n for a, n in result["instructions"]},
        "switches": {str(s["at"]): s["targets"] for s in result["switches"]},
    }


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def digest(result):
    """Of everything that has to be the same on every run."""
    c = canonical(result)
    c["functions"] = {a: {k: v for k, v in f.items() if k not in VARYING} for a, f in c["functions"].items()}
    return _hash(c)


def text_digest(result):
    """Of the parts that can vary."""
    return _hash({a: {k: f[k] for k in VARYING} for a, f in canonical(result)["functions"].items()})


def differences(a, b):
    """[(part, address, field)]"""
    a, b = canonical(a), canonical(b)
    out = []
    for part in a:
        for key in sorted(set(a[part]) | set(b[part]), key=int):
            x, y = a[part].get(key), b[part].get(key)
            if x == y:
                continue
            if part == "functions" and x and y:
                out += [(part, int(key), k) for k in PARTS if x[k] != y[k]]
            else:
                out.append((part, int(key), "changed" if x is not None and y is not None else
                            "only in the first" if y is None else "only in the second"))
    return out
