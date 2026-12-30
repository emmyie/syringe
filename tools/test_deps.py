"""Offline tests for deps.py, with invented releases. Run: python3 tools/test_deps.py"""
import contextlib
import hashlib
import io
import json
import pathlib
import subprocess
import tempfile
import unittest

import deps
import setup

GOOD = b"new archive"
OLD = "0" * 64


def release(tag, digest=None, name="tool.zip", **more):
    return {"tag_name": tag, "draft": False, "prerelease": False, "body": "", "assets": [
        {"name": name, "browser_download_url": f"https://x.invalid/{tag}/{name}", "digest": digest}], **more}


class Deps(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name)
        subprocess.run(["git", "init", "-q", self.root], check=True)
        saved = {k: getattr(deps, k) for k in ("ROOT", "TOOLS", "get", "tools_in_use")}
        self.addCleanup(lambda: [setattr(deps, k, v) for k, v in saved.items()])
        deps.ROOT, deps.TOOLS = self.root, self.root / ".tools"
        deps.TOOLS.mkdir()
        (deps.TOOLS / "env.sh").write_text("")
        deps.tools_in_use = lambda: None
        self.releases, self.offline = [], False
        deps.get = self.fake_get
        self.pin = self.root / "part" / "deps.json"
        self.pin.parent.mkdir()
        self.write()
        self.checks("exit 0")

    def fake_get(self, url):
        if self.offline:
            raise deps.CannotCheck("offline")
        if "/commits/" in url:
            tag = url.rsplit("/", 1)[1]
            # Like GitHub's list, self.releases runs from new to old.
            place = [r["tag_name"] for r in self.releases].index(tag)
            return json.dumps({"sha": "commit of " + tag, "commit": {"committer": {"date": f"{2000 - place}-01-01T00:00:00Z"}}}).encode()
        if "/tags" in url:
            return json.dumps([{"name": r["tag_name"]} for r in self.releases]).encode()
        return json.dumps(self.releases).encode() if "api.github.com" in url else GOOD

    def write(self, **more):
        item = {"track": "github:a/b", "version": "v1.9.0", "asset": r"tool\.zip",
                "url": "https://x.invalid/v1.9.0/tool.zip", "sha256": OLD, **more}
        self.pin.write_text(json.dumps({"tool": item}))

    def checks(self, body):
        script = self.pin.parent / "check.sh"
        script.write_text(f"#!/bin/sh\n{body}\n")
        script.chmod(0o755)

    def run_it(self, what, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = what(*args)
        return code, out.getvalue()

    def pinned(self):
        return json.loads(self.pin.read_text())["tool"]

    def test_newer_version_is_found_by_number_not_by_text_or_order(self):
        self.releases = [release("v1.10.0"), release("v1.9.0"), release("v1.8.7")]
        code, out = self.run_it(deps.check)
        self.assertEqual(code, 1)
        self.assertIn("v1.10.0 is out", out)

    def test_unfinished_releases_are_ignored(self):
        self.releases = [release("v1.9.0"), release("v2.0.0-rc1"), release("v2.0.0", prerelease=True), release("v3.0.0", draft=True)]
        self.assertEqual(self.run_it(deps.check)[0], 0)

    def test_offline_is_never_reported_as_current(self):
        self.offline = True
        self.assertEqual(self.run_it(deps.check)[0], 2)

    def lock(self, url, commit):
        (self.root / "src").mkdir(exist_ok=True)
        (self.root / "src" / "package.lock").write_text(
            f'Lock {{\n  deps: [\n    LockedDep {{\n      name: "mcp"\n      url: "{url}"\n      commit: "{commit}"\n    }}\n  ]\n}}\n')

    def test_packages_of_another_blood_are_outdated(self):
        self.write(track="github:anomalyco/blood", commit="c1")
        self.releases = [release("v1.9.0")]
        blood = "https://github.com/anomalyco/blood.git"
        for url, commit, code in ((blood, "c1", 0), (blood, "c0", 1), ("https://x.invalid/other.git", "c1", 2)):
            self.lock(url, commit)
            self.assertEqual(self.run_it(deps.check)[0], code, (url, commit))
        self.assertIn("mcp (src/package.lock)", self.run_it(deps.check)[1])

    def test_a_lock_without_a_pin_of_the_compiler_is_never_reported_as_current(self):
        self.releases = [release("v1.9.0")]
        self.lock("https://github.com/anomalyco/blood.git", "c1")
        self.assertEqual(self.run_it(deps.check)[0], 2)

    def test_unknown_kinds_broken_files_and_no_pins_are_never_reported_as_current(self):
        self.write(track="container:debian")
        self.assertEqual(self.run_it(deps.check)[0], 2)
        self.pin.write_text("{")
        self.assertEqual(self.run_it(deps.check)[0], 2)
        self.pin.unlink()
        self.assertEqual(self.run_it(deps.check)[0], 2)

    def test_replaced_release_file_is_reported(self):
        self.releases = [release("v1.9.0", digest="sha256:" + "1" * 64)]
        code, out = self.run_it(deps.check)
        self.assertEqual(code, 2)
        self.assertIn("replaced upstream", out)

    def test_held_version_stays_in_its_line_and_says_so(self):
        self.write(hold={"prefix": "v1.", "why": "reasons"})
        self.releases = [release("v2.0.0"), release("v1.9.0")]
        code, out = self.run_it(deps.check)
        self.assertEqual(code, 0)
        self.assertIn("v2.0.0 exists", out)

    def test_old_numbering_never_counts_as_newer(self):
        self.releases = [release("v1.9.0"), release("v1.14"), release("r132"), release("r131")]
        self.assertEqual(self.run_it(deps.check)[0], 0)
        self.releases.insert(0, release("v1.10.0"))
        code, out = self.run_it(deps.check)
        self.assertEqual(code, 1)
        self.assertIn("v1.10.0 is out", out)

    def test_pin_that_could_never_be_updated_is_reported_at_once(self):
        self.write(asset=r"source\.tar\.gz")
        self.releases = [release("v1.9.0")]
        code, out = self.run_it(deps.check)
        self.assertEqual(code, 2)
        self.assertIn("github-tags", out)

    def test_good_update_is_pinned_with_its_real_hash(self):
        sha = hashlib.sha256(GOOD).hexdigest()
        self.releases = [release("v2.0.0", digest="sha256:" + sha), release("v1.9.0")]
        self.assertEqual(self.run_it(deps.update, [])[0], 0)
        self.assertEqual((self.pinned()["version"], self.pinned()["sha256"]), ("v2.0.0", sha))

    def test_the_source_commit_moves_with_the_version(self):
        self.write(commit="commit of v1.9.0")
        self.releases = [release("v2.0.0"), release("v1.9.0")]
        self.assertEqual(self.run_it(deps.update, [])[0], 0)
        self.assertEqual(self.pinned()["commit"], "commit of v2.0.0")

    def test_plain_tags_keep_their_kind_of_address(self):
        self.write(track="github-tags:a/b", url="https://x.invalid/v1.9.0/src/one-file.xml")
        self.releases = [release("v2.0.0"), release("v1.9.0")]
        self.assertEqual(self.run_it(deps.update, [])[0], 0)
        self.assertEqual(self.pinned()["url"], "https://x.invalid/v2.0.0/src/one-file.xml")

    def test_wrong_hash_is_refused(self):
        self.releases = [release("v2.0.0", digest="sha256:" + "2" * 64), release("v1.9.0")]
        self.assertEqual(self.run_it(deps.update, [])[0], 1)
        self.assertEqual(self.pinned()["version"], "v1.9.0")

    def test_missing_release_file_is_refused(self):
        self.releases = [release("v2.0.0", name="other.zip"), release("v1.9.0")]
        self.assertEqual(self.run_it(deps.update, [])[0], 1)
        self.assertEqual(self.pinned()["version"], "v1.9.0")

    def test_update_that_breaks_a_check_is_undone_and_blamed(self):
        self.releases = [release("v2.0.0"), release("v1.9.0")]
        self.checks("! grep -q v2.0.0 part/deps.json")
        before = self.pin.read_text()
        code, out = self.run_it(deps.update, [])
        self.assertEqual((code, self.pin.read_text()), (1, before))
        self.assertIn("the update breaks them", out)

    def test_check_that_was_already_broken_is_not_blamed_on_the_update(self):
        self.releases = [release("v2.0.0"), release("v1.9.0")]
        self.checks("exit 1")
        code, out = self.run_it(deps.update, [])
        self.assertEqual((code, self.pinned()["version"]), (1, "v1.9.0"))
        self.assertIn("fail with the old version too", out)

    def test_no_check_means_no_update(self):
        self.releases = [release("v2.0.0"), release("v1.9.0")]
        (self.pin.parent / "check.sh").unlink()
        self.assertEqual(self.run_it(deps.update, [])[0], 1)
        self.assertEqual(self.pinned()["version"], "v1.9.0")

    def test_the_toolchain_stays_while_it_is_in_use(self):
        saved, setup.PINS = setup.PINS, self.pin
        self.addCleanup(setattr, setup, "PINS", saved)
        deps.tools_in_use = lambda: "123"
        self.releases = [release("v2.0.0"), release("v1.9.0")]
        code, out = self.run_it(deps.update, [])
        self.assertEqual((code, self.pinned()["version"]), (1, "v1.9.0"))
        self.assertIn("process 123", out)

    def patch_steps(self, fake):
        saved = deps.blood_steps
        self.addCleanup(setattr, deps, "blood_steps", saved)
        deps.blood_steps = fake

    def blood_pin(self):
        self.write(track="github:anomalyco/blood", commit="commit of v1.9.0")
        self.releases = [release("v2.0.0"), release("v1.9.0")]

    def test_a_blood_update_runs_the_migration_steps(self):
        self.blood_pin()
        seen = []
        def fake(name, item, newest):
            seen.append((name, item["version"], newest))
            return {}, ["blood: fake report"]
        self.patch_steps(fake)
        code, out = self.run_it(deps.update, [])
        self.assertEqual(code, 0)
        self.assertEqual(seen, [("tool", "v1.9.0", "v2.0.0")])
        self.assertIn("blood: fake report", out)
        self.assertIn("no .tools/blood-src clone", out)

    def test_a_failed_migration_step_rolls_the_update_back(self):
        self.blood_pin()
        def fake(name, item, newest):
            raise deps.CannotCheck("blood rewrite is blocked, nothing was written")
        self.patch_steps(fake)
        code, out = self.run_it(deps.update, [])
        self.assertEqual((code, self.pinned()["version"]), (1, "v1.9.0"))
        self.assertIn("blood rewrite is blocked", out)

    def test_a_plain_update_runs_no_migration_steps(self):
        self.releases = [release("v2.0.0"), release("v1.9.0")]
        self.patch_steps(lambda *args: self.fail("migration steps ran for a plain pin"))
        self.assertEqual(self.run_it(deps.update, [])[0], 0)

    def test_a_failed_check_restores_migrated_sources(self):
        self.blood_pin()
        source = self.root / "src" / "code.blood"
        source.parent.mkdir()
        source.write_text("old\n")
        def fake(name, item, newest):
            source.write_text("migrated\n")
            return {source: b"old\n"}, []
        self.patch_steps(fake)
        self.checks("! grep -q migrated src/code.blood")
        code, out = self.run_it(deps.update, [])
        self.assertEqual(code, 1)
        self.assertEqual(source.read_text(), "old\n")
        self.assertEqual(self.pinned()["version"], "v1.9.0")
        self.assertIn("the update breaks them", out)

    def test_a_blocked_or_stopped_rewrite_is_refused(self):
        with self.assertRaises(deps.CannotCheck):
            deps.check_summary({"ok": False, "blocked": [{"path": "a.blood", "message": "no move"}]})
        with self.assertRaises(deps.CannotCheck) as raised:
            deps.check_summary({"ok": True, "to": "0.0.27", "requested_to": "0.0.28"})
        self.assertIn("0.0.27", str(raised.exception))
        notes = deps.check_summary({"ok": True, "notes": [{"path": "a.blood", "line": 3, "symbol": "s", "message": "m"}]})
        self.assertEqual(notes, ["a.blood:3: s m"])
        self.assertEqual(deps.check_summary({"ok": True}), [])

    def test_pins_in_folders_git_ignores_are_still_found(self):
        extra = self.root / "private" / "deps.json"
        extra.parent.mkdir()
        extra.write_text("{}")
        (self.root / ".gitignore").write_text("private/\n")
        hidden = deps.TOOLS / "deps.json"
        hidden.write_text("{}")
        found = deps.pin_files()
        self.assertIn(extra, found)
        self.assertNotIn(hidden, found)

    def test_copy_back_writes_only_counterparts_and_keeps_the_old_bytes(self):
        workspace = self.root / "ws"
        (workspace / "pkg").mkdir(parents=True)
        (workspace / "pkg" / "a.blood").write_text("new")
        (workspace / "pkg" / "b.blood").write_text("new b")
        (workspace / "workspace.blood").write_text("generated")
        target = self.root / "src" / "pkg" / "a.blood"
        target.parent.mkdir(parents=True)
        target.write_text("old")
        snapshot, warnings = deps.copy_back(workspace, ["pkg/a.blood", "pkg/b.blood", "workspace.blood",
                                                        "../escape", "missing.blood"])
        self.assertEqual(target.read_text(), "new")
        self.assertEqual(snapshot, {target: b"old"})
        self.assertEqual(len(warnings), 2)
        deps.restore_sources(snapshot)
        self.assertEqual(target.read_text(), "old")


if __name__ == "__main__":
    unittest.main()
