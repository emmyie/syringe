"""A gate is declared in a JSON file. Anything unknown or missing makes it invalid: there are no defaults."""
import dataclasses
import fnmatch
import json
import math
import pathlib

from .build import COMPILERS, OPT_LEVELS, VARIANTS
from .common import GateInvalid, canonical_json, sha256_bytes

SHARES = ("min_handled", "min_passed", "max_wrong_silent", "max_wrong", "max_warned", "max_did_not_build")
CODE_KINDS = ("flip_return", "change_global", "change_memory", "extra_call")
OPTIONAL_CODE_KINDS = ("overrun",)
SCORE_KINDS = ("refuse_all", "omit_case", "all_silent", "warn_all")
# What a gate may ask at the very least. A gate outside these would pass work that nobody should call passed.
AT_LEAST = {"min_handled": 0.5, "min_passed": 0.5}
AT_MOST = {"max_wrong_silent": 0.02, "max_wrong": 0.1, "max_warned": 0.5, "max_did_not_build": 0.5}
MAX_VARIANT_DISAGREEMENT = 0.1
MIN_BRANCH_COVERAGE = 0.5
MIN_DETECTED = 0.3
MIN_INPUTS = 256

LIMITS = ("engine_cpu_s", "engine_wall_s", "engine_memory_mb", "engine_processes", "engine_output_mb",
          "run_cpu_s", "run_wall_s", "run_memory_mb", "compile_cpu_s", "compile_memory_mb")


@dataclasses.dataclass
class Gate:
    path: pathlib.Path
    data: dict

    @property
    def id(self):
        return self.data["id"]

    def bar_hash(self):
        """Everything that decides what passing means. Descriptions are not part of it."""
        bars = {k: v for k, v in self.data.items() if k not in ("description", "notes")}
        return sha256_bytes(canonical_json(bars).encode())[:16]

    def excluded(self, case_id):
        for entry in self.data["exclusions"]:
            if fnmatch.fnmatchcase(case_id, entry["case"]):
                return entry
        return None


def _need(condition, message):
    if not condition:
        raise GateInvalid(message)


def _keys(value, required, optional, where):
    _need(isinstance(value, dict), f"{where} must be an object")
    missing = set(required) - set(value)
    unknown = set(value) - set(required) - set(optional)
    _need(not missing, f"{where} lacks {sorted(missing)}")
    _need(not unknown, f"{where} has unknown keys {sorted(unknown)}")


def _whole(value, low, where):
    _need(type(value) is int and value >= low, f"{where} must be a whole number of at least {low}")


def _share(value, where):
    _need(type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1, f"{where} must be between 0 and 1")


def _strings(value, allowed, where):
    _need(isinstance(value, list) and value and all(v in allowed for v in value) and len(set(value)) == len(value),
          f"{where} must be a list of distinct values from {list(allowed)}")


def load(path):
    path = pathlib.Path(path).resolve()

    def unique(pairs):
        _need(len({k for k, _ in pairs}) == len(pairs), "a key appears twice in the gate file")
        return dict(pairs)

    try:
        data = json.loads(path.read_text(), object_pairs_hook=unique)
    except (OSError, ValueError) as error:
        raise GateInvalid(f"cannot read {path}: {error}") from error
    validate(data)
    return Gate(path, data)


def validate(data):
    _keys(data, ("id", "description", "input", "candidate_builds", "candidate_flags", "limits", "groups",
                 "max_variant_disagreement", "min_branch_coverage", "planted", "exclusions", "decisions", "detail"),
          ("notes", "variants_among_answered"), "the gate")
    # Both optional keys change nothing when they are left out, the bar hash included.
    _need(type(data.get("variants_among_answered", False)) is bool, "variants_among_answered must be true or false")
    _need(isinstance(data["id"], str) and data["id"].replace("-", "").replace("_", "").isalnum(), "id must be a word")
    _need(data["detail"] in ("full", "counts"), 'detail must be "full" or "counts"')
    _need(isinstance(data["decisions"], str) and data["decisions"], "decisions must name a file")

    _keys(data["input"], ("parts", "inputs_per_function"), ("x86_inputs",), "input")
    _whole(data["input"]["inputs_per_function"], MIN_INPUTS, "inputs_per_function")
    if "x86_inputs" in data["input"]:
        _whole(data["input"]["x86_inputs"], data["input"]["inputs_per_function"], "x86_inputs")
    parts = data["input"]["parts"]
    _need(isinstance(parts, list) and parts, "input needs at least one part")
    names = set()
    for part in parts:
        _keys(part, ("name", "modules", "functions", "builds", "variants"), (), "a part")
        _need(isinstance(part["name"], str) and part["name"].isalnum() and part["name"] not in names,
              "each part needs its own name")
        names.add(part["name"])
        _whole(part["modules"], 1, "modules")
        _whole(part["functions"], 3, "functions")
        _strings(part["builds"], [f"{c}-{o}" for c in COMPILERS for o in OPT_LEVELS], "builds")
        _strings(part["variants"], VARIANTS, "variants")
    _strings(data["candidate_builds"], [f"{c}-{o}" for c in COMPILERS for o in OPT_LEVELS], "candidate_builds")
    flags = data["candidate_flags"]
    _need(isinstance(flags, list) and all(f in ("-fwrapv", "-fno-strict-aliasing") for f in flags),
          "candidate_flags may hold -fwrapv and -fno-strict-aliasing")

    _keys(data["limits"], LIMITS, (), "limits")
    for key in LIMITS:
        _whole(data["limits"][key], 1, key)

    groups = data["groups"]
    _need(isinstance(groups, list) and groups, "there must be at least one group")
    seen = set()
    for group in groups:
        _keys(group, ("name", "select", "min_cases", *SHARES), (), "a group")
        _need(isinstance(group["name"], str) and group["name"] not in seen, "each group needs its own name")
        seen.add(group["name"])
        _keys(group["select"], (), ("part", "compiler", "opt", "variant"), "select")
        for key, value in group["select"].items():
            _need(isinstance(value, list) and value and all(isinstance(v, str) for v in value),
                  f"select.{key} must be a list of names")
        _whole(group["min_cases"], 1, "min_cases")
        for share in SHARES:
            _share(group[share], f"{group['name']}.{share}")
        for share, floor in AT_LEAST.items():
            _need(group[share] >= floor, f"{group['name']}.{share} may not be below {floor}")
        for share, limit in AT_MOST.items():
            _need(group[share] <= limit, f"{group['name']}.{share} may not be above {limit}")

    _share(data["max_variant_disagreement"], "max_variant_disagreement")
    _need(data["max_variant_disagreement"] <= MAX_VARIANT_DISAGREEMENT,
          f"max_variant_disagreement may not be above {MAX_VARIANT_DISAGREEMENT}")
    _share(data["min_branch_coverage"], "min_branch_coverage")
    _need(data["min_branch_coverage"] >= MIN_BRANCH_COVERAGE,
          f"min_branch_coverage may not be below {MIN_BRANCH_COVERAGE}")

    planted = data["planted"]
    _need(isinstance(planted, list), "planted must be a list")
    ids, kinds = set(), set()
    for fault in planted:
        _need(isinstance(fault, dict) and isinstance(fault.get("id"), str) and fault["id"] not in ids,
              "each planted fault needs its own id")
        ids.add(fault["id"])
        kind = fault.get("kind")
        kinds.add(kind)
        if kind in CODE_KINDS + OPTIONAL_CODE_KINDS:
            _keys(fault, ("id", "kind", "cases"), (), "a planted fault")
            _whole(fault["cases"], 4, "cases")
        elif kind == "subtle":
            _keys(fault, ("id", "kind", "cases", "min_detected"), (), "a planted fault")
            _whole(fault["cases"], 20, "cases")
            _share(fault["min_detected"], "min_detected")
            _need(fault["min_detected"] >= MIN_DETECTED, f"min_detected may not be below {MIN_DETECTED}")
        elif kind in SCORE_KINDS:
            _keys(fault, ("id", "kind"), (), "a planted fault")
        elif kind == "engine":
            _keys(fault, ("id", "kind", "engine", "expect"), (), "a planted fault")
            _need(isinstance(fault["engine"], str), "engine must name an engine file")
            _need(isinstance(fault["expect"], list) and fault["expect"], "expect must list reason codes")
        else:
            raise GateInvalid(f"unknown kind of planted fault: {kind!r}")
    required = {*CODE_KINDS, *SCORE_KINDS, "subtle"}
    _need(required <= kinds, f"planted faults of these kinds are required: {sorted(required - kinds)}")

    _need(isinstance(data["exclusions"], list), "exclusions must be a list")
    for entry in data["exclusions"]:
        _keys(entry, ("case", "reason", "date"), (), "an exclusion")
        _need(all(isinstance(entry[k], str) and entry[k].strip() for k in entry), "an exclusion needs all its fields")
