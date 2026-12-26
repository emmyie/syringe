#!/usr/bin/env python3
"""Make the program of a failure small while the same difference stays.

usage: reduce.py CASE [--engine PATH] [--seconds N] [--any-warning]        CASE: a folder under build/fuzz/NAME/cases/

With --any-warning a smaller program counts also without the warnings the first one had: if the fault stays when they
are gone, they had nothing to do with it.

Functions, statements and operands are taken out of the syntax tree one after the other. A smaller program is kept if
the same function still fails in the same way, and if the program still has a defined meaning: clean under
AddressSanitizer and UndefinedBehaviorSanitizer, the same output when locals are filled with another pattern, and the
same from gcc -O0 as from the build in question. Writes CASE/small.c (the program), CASE/small-answer.c and
CASE/small.txt (what differs)."""
import argparse
import copy
import json
import pathlib
import pickle
import subprocess
import sys
import tempfile
import time

import programs
import swap
from programs import c_ast
from setup_tools import CLANG, HERE, ROOT, STATE


LAYOUT = ("reordered", "apart")


class Case:
    def __init__(self, folder, engine, any_warning=False):
        self.any_warning = any_warning
        self.folder = pathlib.Path(folder).resolve()
        self.about = json.loads((self.folder / "case.json").read_text())
        self.program = pickle.loads((self.folder / "program.pickle").read_bytes())
        self.config = swap.Config.read(self.about["build"])
        self.function, self.kind = self.about["function"], self.about["kind"]
        self.engine = engine
        self.tried = 0

    def defined(self, program, folder, expected):
        """Whether the program means one thing, and prints what the build in question printed."""
        checks = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
        outputs = {expected}
        for fill in ("pattern", "zero"):
            out = swap.run([CLANG, "-O0", "-w", *checks, f"-ftrivial-auto-var-init={fill}", "program.c", "main.c",
                            str(HERE / "runtime.c"), "-o", f"checked-{fill}"], folder)
            done = swap.run([folder / f"checked-{fill}"], folder, timeout=8)
            outputs.add(done.stdout)
        swap.run([swap.GCC, "-O0", "-w", "program.c", "main.c", str(HERE / "runtime.c"), "-o", "plain"], folder)
        outputs.add(swap.run([folder / "plain"], folder, timeout=4).stdout)
        return len(outputs) == 1

    def fails(self, program):
        """The result of the function if the program still shows the fault, else nothing."""
        self.tried += 1
        with tempfile.TemporaryDirectory(dir=STATE) as folder:
            folder = pathlib.Path(folder)
            try:
                if self.function not in programs.functions(program.tree):
                    return None
                build = swap.Build(folder, program, self.config, self.about["seed"])
                if build.expected.status != 0:
                    return None
                build.names = [self.function]
                answers = build.decompile(self.engine)
                answer = answers[self.function]
                # One way of building that shows it is enough, and much quicker.
                ways = self.about.get("ways", [])[:1] or None
                if ways and ways[0] in LAYOUT:     # a smaller program lies differently: try both
                    ways = list(LAYOUT)
                [result] = swap.judge(build, answers, {self.function}, arm=ways == ["arm64"], only=ways)
                # Warnings may go, if that is allowed. They may not come: the program would show something else.
                came, went = bool(result["warnings"]), bool(self.about["warnings"])
                changed = came and not went or went and not came and not self.any_warning
                if result["kind"] != self.kind or changed:
                    return None
                wanted = set(self.about.get("ways", []))
                if wanted & set(LAYOUT):
                    wanted |= set(LAYOUT)
                if self.kind == "wrong" and not set(result["ways"]) & wanted:
                    return None
                if self.kind == "wrong":
                    # A crash must not stand in for a wrong value, nor the other way round: that is another fault.
                    if ("status " in result["detail"]) != ("status " in self.about["detail"]):
                        return None
                    if not self.defined(program, folder, build.expected.out):
                        return None
                elif self.kind in ("nobuild", "engine") and error_of(result) != error_of(self.about):
                    return None
                return result, answer
            except (swap.Failed, subprocess.TimeoutExpired, KeyError, StopIteration, RecursionError):
                return None


def error_of(result):
    """The compiler's message without places and names."""
    return swap.refusal(result["detail"].split("error", 1)[-1].split("'")[0])


def places(node, path=()):
    """(path, node) for every node below, a path being attribute names, with an index for lists."""
    for name, child in node.children():
        attribute, _, at = name.partition("[")
        step = path + ((attribute, int(at[:-1]) if at else None),)
        yield step, child
        yield from places(child, step)


def follow(tree, path):
    for attribute, at in path:
        tree = getattr(tree, attribute)
        if at is not None:
            tree = tree[at]
    return tree


def put(tree, path, value):
    parent = follow(tree, path[:-1])
    attribute, at = path[-1]
    if at is None:
        setattr(parent, attribute, value)
    else:
        getattr(parent, attribute)[at] = value


ZERO, ONE = c_ast.Constant("int", "0"), c_ast.Constant("int", "1")


def size(node):
    return 1 + sum(size(c) for _, c in node.children())


def instead(node):
    """Smaller things that may stand where this node stands."""
    if isinstance(node, c_ast.If):
        return [x for x in (node.iftrue, node.iffalse, c_ast.EmptyStatement()) if x is not None]
    if isinstance(node, (c_ast.For, c_ast.While, c_ast.DoWhile)):
        return [c_ast.EmptyStatement(), node.stmt]
    if isinstance(node, (c_ast.Switch, c_ast.Label)):
        return [node.stmt, c_ast.EmptyStatement()]
    if isinstance(node, c_ast.Compound) and len(node.block_items or []) == 1:
        return [node.block_items[0]]
    if isinstance(node, c_ast.BinaryOp):
        return [node.left, node.right, ZERO, ONE]
    if isinstance(node, c_ast.UnaryOp) and node.op != "sizeof":
        return [node.expr, ZERO]
    if isinstance(node, c_ast.TernaryOp):
        return [node.iftrue, node.iffalse]
    if isinstance(node, c_ast.Assignment):
        return [node.rvalue] + ([c_ast.Assignment("=", node.lvalue, node.rvalue)] if node.op != "=" else [])
    if isinstance(node, c_ast.Cast):
        return [node.expr]
    if isinstance(node, c_ast.FuncCall):
        return [*(node.args.exprs if node.args else []), ZERO, ONE]
    if isinstance(node, c_ast.ExprList) and len(node.exprs) > 1:
        return [node.exprs[-1]]
    if isinstance(node, (c_ast.ID, c_ast.ArrayRef, c_ast.StructRef)):
        return [ZERO, ONE]
    return []


class Reducer:
    def __init__(self, case, seconds):
        self.case, self.end = case, time.monotonic() + seconds
        self.best = case.program
        self.found = case.fails(self.best)

    def take(self, program):
        """Keep the program if it still fails."""
        if time.monotonic() > self.end:
            return False
        found = self.case.fails(program)
        if found:
            self.best, self.found = program, found
        return bool(found)

    def calls(self):
        """The calls from main()."""
        chunk = max(1, len(self.best.calls))
        while chunk:
            at = 0
            while at < len(self.best.calls):
                smaller = self.best.copy()
                smaller.calls = self.best.calls[:at] + self.best.calls[at + chunk:]
                if not self.take(smaller):
                    at += chunk
            chunk //= 2

    def unused(self):
        """Functions, variables and objects that nothing names any more."""
        while True:
            smaller = self.best.copy()
            tree = smaller.tree
            text = {}
            for i, n in enumerate(tree.ext):
                if isinstance(n, c_ast.FuncDef):
                    text[i] = programs.write(n.body)
                elif programs.is_variable(n) and n.init is not None:
                    text[i] = programs.write(n.init)
            said = "\n".join(text.values()) + "\n".join(n for n, _ in smaller.calls) + " func_1 "
            said += "\n".join(a for _, args in smaller.calls for a in args)
            words = set(__import__("re").findall(r"\w+", said))

            def needed(n):
                if isinstance(n, c_ast.FuncDef):
                    return n.decl.name in words or n.decl.name == self.case.function
                if isinstance(n, c_ast.Decl) and n.name is not None:
                    return n.name in words or n.name == self.case.function
                return True
            tree.ext = [n for n in tree.ext if needed(n)]
            objects = " ".join([a for _, args in smaller.calls for a in args] + [i for _, _, i in smaller.objects])
            used = set(__import__("re").findall(r"fz_o\d+", objects))
            smaller.objects = [o for o in smaller.objects if o[0] in used]
            if len(tree.ext) == len(self.best.tree.ext) and len(smaller.objects) == len(self.best.objects):
                return
            if not self.take(smaller):
                return

    def bodies(self):
        for name in list(programs.functions(self.best.tree)):
            if name == self.case.function or name not in programs.functions(self.best.tree):
                continue
            smaller = self.best.copy()
            function = programs.functions(smaller.tree)[name]
            keep = (function.body.block_items or [])[-1:]
            if keep and isinstance(keep[0], c_ast.Return):
                function.body.block_items = [c_ast.Return(ZERO)]
                if not self.take(smaller):
                    smaller = self.best.copy()
                    function = programs.functions(smaller.tree)[name]
                    function.body.block_items = keep
                    self.take(smaller)
            else:
                function.body.block_items = []
                self.take(smaller)

    def statements(self):
        """Runs of statements and of the values of initializers, the longest first."""
        chunk = 32
        while chunk:
            done = 0
            while time.monotonic() < self.end:
                lists = [p for p, n in places(self.best.tree)
                         if isinstance(n, c_ast.Compound) and len(n.block_items or []) >= chunk]
                spots = [(p, at) for p in lists for at in range(0, len(follow(self.best.tree, p).block_items), chunk)]
                if done >= len(spots):
                    break
                path, at = spots[done]
                smaller = self.best.copy()
                items = follow(smaller.tree, path).block_items
                del items[at:at + chunk]
                if not self.take(smaller):
                    done += 1
            chunk //= 2

    def parts(self):
        """One node for something smaller, outermost first."""
        done = 0
        while time.monotonic() < self.end:
            spots = [(p, i) for p, n in places(self.best.tree) for i in range(len(instead(n)))]
            if done >= len(spots):
                break
            path, i = spots[done]
            node = follow(self.best.tree, path)
            new = instead(node)[i]
            if size(new) >= size(node) and not (isinstance(node, c_ast.ID) or new is ONE):
                done += 1
                continue
            if programs.write(new) == programs.write(node):
                done += 1
                continue
            smaller = self.best.copy()
            put(smaller.tree, path, copy.deepcopy(new))
            if not self.take(smaller):
                done += 1

    def initializers(self):
        for name, node in programs.variables(self.best.tree).items():
            if isinstance(node.init, c_ast.InitList):
                smaller = self.best.copy()
                programs.variables(smaller.tree)[name].init = c_ast.InitList([ZERO])
                self.take(smaller)

    def plain(self):
        """Without the announced values and the pragmas, where that keeps the fault."""
        if self.best.weak:
            smaller = self.best.copy()
            smaller.weak = [self.case.function]
            self.take(smaller)

    def run(self):
        before = None
        while before != len(self.best.source()) and time.monotonic() < self.end:
            before = len(self.best.source())
            for step in (self.calls, self.bodies, self.unused, self.statements, self.unused, self.plain,
                         self.initializers, self.parts, self.unused, self.statements):
                step()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("case")
    p.add_argument("--engine", default=str(ROOT / "build" / "bin" / "syringe"))
    p.add_argument("--seconds", type=int, default=600)
    p.add_argument("--any-warning", action="store_true")
    options = p.parse_args()
    case = Case(options.case, str(pathlib.Path(options.engine).resolve()), options.any_warning)
    reducer = Reducer(case, options.seconds)
    if not reducer.found:
        print(f"{case.folder.name}: does not fail any more")
        return 1
    reducer.run()
    result, answer = reducer.found
    (case.folder / "small.c").write_text(reducer.best.source())
    (case.folder / "small-main.c").write_text(reducer.best.main())
    (case.folder / "small-answer.c").write_text(answer.get("code", ""))
    (case.folder / "small.pickle").write_bytes(pickle.dumps(reducer.best))
    (case.folder / "small.txt").write_text(f"{case.config} {case.function}: {result['kind']}: {result['detail']}\n"
                                           f"warnings: {result['warnings']}\n")
    print(f"{case.folder.name}: {len(reducer.best.source().splitlines())} lines after {case.tried} tries: "
          f"{result['detail'][:200]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
