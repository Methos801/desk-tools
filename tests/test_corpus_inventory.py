"""Tests for the corpus-inventory census scripts (census.py and census.ps1).

Run from the repository root:

    python -m unittest discover -s tests -v

PowerShell tests use every executable named in DESK_PS (comma separated), or
else whichever of `pwsh` and Windows `powershell` are on PATH. Set
DESK_REQUIRE_PS=1 to fail, instead of skip, when none is available.
Standard library only; Python 3.8+.
"""

from __future__ import annotations

import csv
import functools
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(REPO, "plugins", "desk-tools", "skills", "corpus-inventory", "scripts")
CENSUS_PY = os.path.join(SCRIPTS, "census.py")
CENSUS_PS1 = os.path.join(SCRIPTS, "census.ps1")

COMPARED_OUTPUTS = (
    "CORPUS_CENSUS.csv", "DIRECTORY_LEDGER.jsonl", "RELATIONSHIPS.jsonl",
    "QUEUE.jsonl", "ARTIFACT_RECORDS.jsonl",
)
ALL_OUTPUTS = COMPARED_OUTPUTS + ("PROCESS_STATE.json",)


def find_powershells():
    named = os.environ.get("DESK_PS", "")
    if named:
        return [n.strip() for n in named.split(",") if n.strip()]
    names = ["pwsh"] + (["powershell"] if os.name == "nt" else [])
    return [n for n in names if shutil.which(n)]


POWERSHELLS = find_powershells()


def run(command):
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")


def run_py(args, cwd=None):
    return subprocess.run([sys.executable, CENSUS_PY] + args, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=cwd)


def run_ps_file(exe, args):
    """Start the script with -File, as SKILL.md recommends when execution is restricted."""
    return run([exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", CENSUS_PS1] + args)


def per_shell(test):
    """Run one PowerShell test once per available shell, each with its own source and workspace."""
    @functools.wraps(test)
    def wrapper(self):
        self.assertTrue(POWERSHELLS, "DESK_REQUIRE_PS is set but no PowerShell was found")
        for number, exe in enumerate(POWERSHELLS):
            with self.subTest(shell=exe):
                self.root = os.path.join(self.tmp, "src%d" % number)
                self.out = os.path.join(self.tmp, "ws%d" % number)
                os.makedirs(self.root)
                test(self, exe)
    return wrapper


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def census_rows(out):
    with open(os.path.join(out, "CORPUS_CENSUS.csv"), encoding="utf-8", newline="") as f:
        return {r["path"]: r for r in csv.DictReader(f)}


def state(out):
    with open(os.path.join(out, "PROCESS_STATE.json"), encoding="utf-8") as f:
        return json.load(f)


def listing(top):
    found = []
    for base, dirs, files in os.walk(top):
        for name in dirs + files:
            found.append(os.path.relpath(os.path.join(base, name), top))
    return sorted(found)


def load_census_module():
    spec = importlib.util.spec_from_file_location("census_under_test", CENSUS_PY)
    module = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(module)
    return module


def case_sensitive(folder):
    probe = os.path.join(folder, "case-probe")
    with open(probe, "wb"):
        pass
    try:
        return not os.path.exists(probe.upper())
    finally:
        os.remove(probe)


class TreeCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="desk-inv-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, "src")
        self.out = os.path.join(self.tmp, "ws")
        os.makedirs(self.root)

    def file(self, relative, data=b"hello\n"):
        write(os.path.join(self.root, *relative.split("/")), data)

    def assert_ok(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def link(self, target, name):
        """Make a directory link, or skip the test where links are not allowed."""
        try:
            os.symlink(target, name, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("cannot create a symlink here")
        return name

    def assert_workspace_excluded(self, out, path="ws"):
        rows = census_rows(out)
        self.assertEqual(rows[path]["census_status"], "EXCLUDED_BY_RULE")
        self.assertEqual([p for p in rows if p.startswith(path + "/")], [])
        self.assertIn("a.txt", rows)


class PythonTests(TreeCase):
    """Behavior of census.py."""

    def census(self, *extra, **kwargs):
        out = kwargs.get("out", self.out)
        return run_py([self.root, "--out", out] + list(extra))

    # Finding 1: a comma-separated list must not be silently ignored.
    def test_comma_list_excludes_each_name(self):
        self.file(".git/config")
        self.file("node_modules/a.js")
        self.file("keep.txt")
        self.assert_ok(self.census("--exclude", ".git,node_modules"))
        rows = census_rows(self.out)
        self.assertEqual(rows[".git"]["census_status"], "EXCLUDED_BY_RULE")
        self.assertEqual(rows["node_modules"]["census_status"], "EXCLUDED_BY_RULE")
        self.assertNotIn("node_modules/a.js", rows)
        self.assertEqual(state(self.out)["config"]["exclude"], [".git", "node_modules"])

    def test_comma_list_marks_each_metadata_only_pattern(self):
        self.file("a.pdf")
        self.file("b.docx")
        self.assert_ok(self.census("--metadata-only", "*.pdf,*.docx"))
        rows = census_rows(self.out)
        self.assertEqual(rows["a.pdf"]["census_status"], "METADATA_ONLY")
        self.assertEqual(rows["b.docx"]["census_status"], "METADATA_ONLY")

    def test_comma_followed_by_space_stays_one_pattern(self):
        self.file("Smith, John - notes.txt")
        self.file("John's list.txt")
        self.assert_ok(self.census("--exclude", "Smith, John*"))
        rows = census_rows(self.out)
        self.assertEqual(rows["Smith, John - notes.txt"]["census_status"], "EXCLUDED_BY_RULE")
        self.assertEqual(rows["John's list.txt"]["census_status"], "UNSEEN")

    def test_bracketed_comma_is_a_literal_comma(self):
        self.file("a,b.txt")
        self.file("a")
        self.assert_ok(self.census("--exclude", "a[,]b.txt"))
        rows = census_rows(self.out)
        self.assertEqual(rows["a,b.txt"]["census_status"], "EXCLUDED_BY_RULE")
        self.assertEqual(rows["a"]["census_status"], "UNSEEN")

    def test_comma_inside_brackets_is_not_split(self):
        for name in ("a.txt", "b.txt", "c.txt", "d.txt"):
            self.file(name)
        self.assert_ok(self.census("--exclude", "[a,b].txt,c.txt"))
        rows = census_rows(self.out)
        excluded = sorted(p for p, r in rows.items() if r["census_status"] == "EXCLUDED_BY_RULE")
        self.assertEqual(excluded, ["a.txt", "b.txt", "c.txt"])

    def test_comma_in_a_class_that_starts_with_a_bracket_is_not_split(self):
        self.file("a,b.txt")
        self.file("ab.txt")
        self.assert_ok(self.census("--exclude", "a[],]b.txt"))
        rows = census_rows(self.out)
        self.assertEqual(rows["a,b.txt"]["census_status"], "EXCLUDED_BY_RULE")
        self.assertEqual(rows["ab.txt"]["census_status"], "UNSEEN")

    # A workspace inside the source stays excluded however the two paths are spelled.
    def test_workspace_is_excluded_when_root_is_given_through_a_link(self):
        self.file("a.txt")
        alias = self.link(self.root, os.path.join(self.tmp, "alias"))
        inside = os.path.join(self.root, "ws")
        self.assert_ok(run_py([alias, "--out", inside]))
        self.assert_ok(run_py([alias, "--out", inside, "--force"]))
        self.assert_workspace_excluded(inside)

    def test_workspace_is_excluded_when_out_is_given_through_a_link(self):
        self.file("a.txt")
        alias = self.link(self.root, os.path.join(self.tmp, "alias"))
        inside = os.path.join(alias, "ws")
        self.assert_ok(self.census(out=inside))
        self.assert_ok(self.census("--force", out=inside))
        self.assert_workspace_excluded(inside)

    def test_workspace_whose_name_starts_with_two_dots_is_excluded(self):
        self.file("a.txt")
        inside = os.path.join(self.root, "..ws")
        self.assert_ok(self.census(out=inside))
        self.assert_workspace_excluded(inside, "..ws")

    def test_folder_differing_only_in_case_from_the_workspace_is_kept(self):
        if not case_sensitive(self.tmp):
            self.skipTest("file system ignores case")
        self.file("a.txt")
        self.file("WS/keep.txt")
        inside = os.path.join(self.root, "ws")
        self.assert_ok(self.census(out=inside))
        self.assertIn("WS/keep.txt", census_rows(inside))

    # Finding 2: source and workspace on different Windows drives.
    def test_workspace_on_another_drive_does_not_crash(self):
        self.file("a.txt")
        census = load_census_module()
        argv = ["census.py", self.root, "--out", self.out]
        # On Windows os.path.relpath raises ValueError across drives, which stopped the census.
        # It is no longer called; this guards against that returning. WindowsDriveTests
        # exercises two drives for real.
        with mock.patch.object(census.os.path, "relpath", side_effect=ValueError("path is on mount")), \
                mock.patch.object(sys, "argv", argv), mock.patch("builtins.print"):
            self.assertEqual(census.main(), 0)
        self.assertIn("a.txt", census_rows(self.out))

    # Finding 6: UTF-16 text with a byte-order mark is text, not binary.
    def test_utf16_text_with_bom_is_not_binary(self):
        text = "Deposition notes.\r\n" * 20
        self.file("le.txt", b"\xff\xfe" + text.encode("utf-16-le"))
        self.file("be.txt", b"\xfe\xff" + text.encode("utf-16-be"))
        self.assert_ok(self.census())
        rows = census_rows(self.out)
        self.assertEqual(rows["le.txt"]["likely_binary"], "false")
        self.assertEqual(rows["be.txt"]["likely_binary"], "false")

    def test_binary_files_are_still_binary(self):
        self.file("nul.bin", b"MZ\x00\x00\x01\x02" * 100)
        self.file("bom-then-zeros.bin", b"\xff\xfe" + b"\x00" * 100)
        self.assert_ok(self.census())
        rows = census_rows(self.out)
        self.assertEqual(rows["nul.bin"]["likely_binary"], "true")
        self.assertEqual(rows["bom-then-zeros.bin"]["likely_binary"], "true")

    # Finding 8: --force must not destroy review records.
    def backups(self):
        top = os.path.join(self.out, "backup")
        return [os.path.join(top, n) for n in sorted(os.listdir(top))] if os.path.isdir(top) else []

    def add_record(self, line):
        with open(os.path.join(self.out, "ARTIFACT_RECORDS.jsonl"), "ab") as f:
            f.write(line)

    def test_first_run_makes_no_backup(self):
        self.file("a.txt")
        self.assert_ok(self.census())
        self.assertEqual(self.backups(), [])

    def test_force_backs_up_previous_files_each_time(self):
        self.file("a.txt")
        self.assert_ok(self.census())
        first = b'{"item_id":"F000001","status":"REVIEWED"}\n'
        self.add_record(first)
        write(os.path.join(self.out, "MANIFEST.md"), b"# first manifest\n")
        self.assert_ok(self.census("--force"))
        self.assertEqual(read_bytes(os.path.join(self.out, "ARTIFACT_RECORDS.jsonl")), b"")
        second = b'{"item_id":"F000001","status":"FAILED"}\n'
        self.add_record(second)
        self.assert_ok(self.census("--force"))
        saved = [read_bytes(os.path.join(b, "ARTIFACT_RECORDS.jsonl")) for b in self.backups()]
        self.assertEqual(sorted(saved), sorted([first, second]))
        self.assertEqual(read_bytes(os.path.join(self.backups()[0], "MANIFEST.md")), b"# first manifest\n")

    def test_leftover_records_without_a_census_are_backed_up(self):
        self.file("a.txt")
        record = b'{"item_id":"F000001","status":"REVIEWED"}\n'
        write(os.path.join(self.out, "ARTIFACT_RECORDS.jsonl"), record)
        self.assert_ok(self.census())
        self.assertEqual([read_bytes(os.path.join(b, "ARTIFACT_RECORDS.jsonl")) for b in self.backups()], [record])

    # Finding 9: the workspace must not be the source root.
    def assert_refused_without_writing(self, out):
        before = listing(self.root)
        result = self.census(out=out)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("source root", result.stderr)
        self.assertEqual(listing(self.root), before)

    def test_out_equal_to_root_is_refused(self):
        self.file("a.txt")
        self.assert_refused_without_writing(self.root)
        self.assert_refused_without_writing(self.root + os.sep)
        self.assert_refused_without_writing(os.path.join(self.root, "."))

    def test_out_linked_to_root_is_refused(self):
        self.file("a.txt")
        alias = os.path.join(self.tmp, "alias")
        try:
            os.symlink(self.root, alias, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("cannot create a symlink here")
        self.assert_refused_without_writing(alias)

    def test_workspace_inside_root_is_still_allowed_and_excluded(self):
        self.file("a.txt")
        inside = os.path.join(self.root, ".inventory-manifest")
        self.assert_ok(self.census(out=inside))
        rows = census_rows(inside)
        self.assertEqual(rows[".inventory-manifest"]["census_status"], "EXCLUDED_BY_RULE")
        self.assertIn("a.txt", rows)


@unittest.skipUnless(POWERSHELLS or os.environ.get("DESK_REQUIRE_PS"), "no PowerShell available")
class PowerShellTests(TreeCase):
    """Behavior of census.ps1 under every available PowerShell."""

    def census(self, exe, *extra, **kwargs):
        out = kwargs.get("out", self.out)
        return run_ps_file(exe, ["-Root", self.root, "-Out", out] + list(extra))

    @per_shell
    def test_file_invocation_comma_list_excludes_each_name(self, exe):
        self.file(".git/config")
        self.file("node_modules/a.js")
        self.file("keep.txt")
        self.assert_ok(self.census(exe, "-Exclude", ".git,node_modules"))
        rows = census_rows(self.out)
        self.assertEqual(rows[".git"]["census_status"], "EXCLUDED_BY_RULE")
        self.assertEqual(rows["node_modules"]["census_status"], "EXCLUDED_BY_RULE")
        self.assertNotIn("node_modules/a.js", rows)
        self.assertEqual(state(self.out)["config"]["exclude"], [".git", "node_modules"])

    @per_shell
    def test_file_invocation_comma_list_marks_each_metadata_only_pattern(self, exe):
        self.file("a.pdf")
        self.file("b.docx")
        self.assert_ok(self.census(exe, "-MetadataOnly", "*.pdf,*.docx"))
        rows = census_rows(self.out)
        self.assertEqual(rows["a.pdf"]["census_status"], "METADATA_ONLY")
        self.assertEqual(rows["b.docx"]["census_status"], "METADATA_ONLY")

    @per_shell
    def test_direct_invocation_array_still_works(self, exe):
        self.file(".git/config")
        self.file("node_modules/a.js")
        command = "& '%s' -Root '%s' -Out '%s' -Exclude .git,node_modules" % (CENSUS_PS1, self.root, self.out)
        self.assert_ok(run([exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command]))
        self.assertEqual(state(self.out)["config"]["exclude"], [".git", "node_modules"])

    @per_shell
    def test_comma_followed_by_space_stays_one_pattern(self, exe):
        self.file("Smith, John - notes.txt")
        self.file("John's list.txt")
        self.assert_ok(self.census(exe, "-Exclude", "Smith, John*"))
        rows = census_rows(self.out)
        self.assertEqual(rows["Smith, John - notes.txt"]["census_status"], "EXCLUDED_BY_RULE")
        self.assertEqual(rows["John's list.txt"]["census_status"], "UNSEEN")

    @per_shell
    def test_bracketed_comma_is_a_literal_comma(self, exe):
        self.file("a,b.txt")
        self.file("a")
        self.assert_ok(self.census(exe, "-Exclude", "a[,]b.txt"))
        rows = census_rows(self.out)
        self.assertEqual(rows["a,b.txt"]["census_status"], "EXCLUDED_BY_RULE")
        self.assertEqual(rows["a"]["census_status"], "UNSEEN")

    @per_shell
    def test_comma_inside_brackets_is_not_split(self, exe):
        for name in ("a.txt", "b.txt", "c.txt", "d.txt"):
            self.file(name)
        self.assert_ok(self.census(exe, "-Exclude", "[a,b].txt,c.txt"))
        rows = census_rows(self.out)
        excluded = sorted(p for p, r in rows.items() if r["census_status"] == "EXCLUDED_BY_RULE")
        self.assertEqual(excluded, ["a.txt", "b.txt", "c.txt"])

    @per_shell
    def test_workspace_is_excluded_when_root_is_given_through_a_link(self, exe):
        self.file("a.txt")
        alias = self.link(self.root, self.out + "-alias")
        inside = os.path.join(self.root, "ws")
        self.assert_ok(run_ps_file(exe, ["-Root", alias, "-Out", inside]))
        self.assert_ok(run_ps_file(exe, ["-Root", alias, "-Out", inside, "-Force"]))
        self.assert_workspace_excluded(inside)

    @per_shell
    def test_workspace_is_excluded_when_out_is_given_through_a_link(self, exe):
        self.file("a.txt")
        alias = self.link(self.root, self.out + "-alias")
        inside = os.path.join(alias, "ws")
        self.assert_ok(self.census(exe, out=inside))
        self.assert_ok(self.census(exe, "-Force", out=inside))
        self.assert_workspace_excluded(inside)

    @per_shell
    def test_workspace_whose_name_starts_with_two_dots_is_excluded(self, exe):
        self.file("a.txt")
        inside = os.path.join(self.root, "..ws")
        self.assert_ok(self.census(exe, out=inside))
        self.assert_workspace_excluded(inside, "..ws")

    @per_shell
    def test_folder_differing_only_in_case_from_the_workspace_is_kept(self, exe):
        if not case_sensitive(self.tmp):
            self.skipTest("file system ignores case")
        self.file("a.txt")
        self.file("WS/keep.txt")
        inside = os.path.join(self.root, "ws")
        self.assert_ok(self.census(exe, out=inside))
        self.assertIn("WS/keep.txt", census_rows(inside))

    @per_shell
    def test_folder_that_only_looks_like_the_workspace_is_kept(self, exe):
        # A soft hyphen is invisible to language-aware comparison, so these two names "match" there.
        self.file("a.txt")
        self.file("i\u00adnv/keep.txt")
        inside = os.path.join(self.root, "inv")
        self.assert_ok(self.census(exe, out=inside))
        rows = census_rows(inside)
        self.assertEqual(rows["inv"]["census_status"], "EXCLUDED_BY_RULE")
        self.assertIn("i\u00adnv/keep.txt", rows)

    @per_shell
    def test_utf16_text_with_bom_is_not_binary(self, exe):
        text = "Deposition notes.\r\n" * 20
        self.file("le.txt", b"\xff\xfe" + text.encode("utf-16-le"))
        self.file("be.txt", b"\xfe\xff" + text.encode("utf-16-be"))
        self.file("nul.bin", b"MZ\x00\x00\x01\x02" * 100)
        self.file("bom-then-zeros.bin", b"\xff\xfe" + b"\x00" * 100)
        self.assert_ok(self.census(exe))
        rows = census_rows(self.out)
        self.assertEqual(rows["le.txt"]["likely_binary"], "false")
        self.assertEqual(rows["be.txt"]["likely_binary"], "false")
        self.assertEqual(rows["nul.bin"]["likely_binary"], "true")
        self.assertEqual(rows["bom-then-zeros.bin"]["likely_binary"], "true")

    @per_shell
    def test_force_backs_up_previous_files_each_time(self, exe):
        self.file("a.txt")
        first = b'{"item_id":"F000001","status":"REVIEWED"}\n'
        second = b'{"item_id":"F000001","status":"FAILED"}\n'
        records = os.path.join(self.out, "ARTIFACT_RECORDS.jsonl")
        self.assert_ok(self.census(exe))
        self.assertFalse(os.path.exists(os.path.join(self.out, "backup")))
        with open(records, "ab") as f:
            f.write(first)
        write(os.path.join(self.out, "MANIFEST.md"), b"# first manifest\n")
        self.assert_ok(self.census(exe, "-Force"))
        self.assertEqual(read_bytes(records), b"")
        with open(records, "ab") as f:
            f.write(second)
        self.assert_ok(self.census(exe, "-Force"))
        top = os.path.join(self.out, "backup")
        self.assertTrue(os.path.isdir(top), "no backup folder was made")
        folders = [os.path.join(top, n) for n in sorted(os.listdir(top))]
        saved = [read_bytes(os.path.join(b, "ARTIFACT_RECORDS.jsonl")) for b in folders]
        self.assertEqual(sorted(saved), sorted([first, second]))
        self.assertEqual(read_bytes(os.path.join(folders[0], "MANIFEST.md")), b"# first manifest\n")

    @per_shell
    def test_leftover_records_without_a_census_are_backed_up(self, exe):
        self.file("a.txt")
        record = b'{"item_id":"F000001","status":"REVIEWED"}\n'
        write(os.path.join(self.out, "ARTIFACT_RECORDS.jsonl"), record)
        self.assert_ok(self.census(exe))
        top = os.path.join(self.out, "backup")
        self.assertTrue(os.path.isdir(top), "no backup folder was made")
        saved = [read_bytes(os.path.join(top, n, "ARTIFACT_RECORDS.jsonl")) for n in os.listdir(top)]
        self.assertEqual(saved, [record])

    @per_shell
    def test_workspace_inside_root_is_still_allowed_and_excluded(self, exe):
        self.file("a.txt")
        inside = os.path.join(self.root, ".inventory-manifest")
        shutil.rmtree(inside, True)
        self.assert_ok(self.census(exe, out=inside))
        rows = census_rows(inside)
        self.assertEqual(rows[".inventory-manifest"]["census_status"], "EXCLUDED_BY_RULE")
        self.assertIn("a.txt", rows)

    @per_shell
    def test_out_equal_to_root_is_refused(self, exe):
        self.file("a.txt")
        before = listing(self.root)
        for out in (self.root, self.root + os.sep, os.path.join(self.root, ".")):
            result = self.census(exe, out=out)
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertIn("source root", result.stderr)
            self.assertEqual(listing(self.root), before)

    @per_shell
    def test_out_linked_to_root_is_refused(self, exe):
        self.file("a.txt")
        alias = self.link(self.root, self.out + "-alias")
        before = listing(self.root)
        result = self.census(exe, out=alias)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("source root", result.stderr)
        self.assertEqual(listing(self.root), before)

    @per_shell
    def test_outputs_are_byte_identical_to_python(self, exe):
        utf16 = b"\xff\xfe" + "Notes\r\n".encode("utf-16-le")
        self.file("notes-utf16.txt", utf16)
        self.file("Smith, John/a \"quoted\" name.txt" if os.name != "nt" else "Smith, John/a quoted name.txt")
        self.file("caf\u00e9/r\u00e9sum\u00e9.txt", b"same content\n")
        self.file("copy.txt", b"same content\n")
        self.file("empty.txt", b"")
        self.file("data.bin", b"\x00\x01\x02")
        self.file(".git/config")
        self.file("skip/me.txt")
        self.file("exhibit.pdf")
        options_py = ["--exclude", ".git,skip", "--metadata-only", "*.pdf"]
        options_ps = ["-Exclude", ".git,skip", "-MetadataOnly", "*.pdf"]
        reference = self.out + "-py"
        self.assert_ok(run_py([self.root, "--out", reference] + options_py))
        self.assert_ok(self.census(exe, *options_ps))
        for name in COMPARED_OUTPUTS:
            self.assertEqual(read_bytes(os.path.join(self.out, name)),
                             read_bytes(os.path.join(reference, name)), name)
        self.assertEqual(state(self.out)["config"], state(reference)["config"])
        self.assertEqual(state(self.out)["counts"], state(reference)["counts"])


@unittest.skipUnless(os.name == "nt", "needs Windows drive letters")
class WindowsDriveTests(TreeCase):
    """Finding 2 for real: the source on one drive letter, the workspace on another."""

    def setUp(self):
        super().setUp()
        self.file("a.txt")
        self.drive = None
        for letter in "QRSTUVWXYZ":
            if not os.path.exists(letter + ":\\"):
                if subprocess.run(["subst", letter + ":", self.root], capture_output=True).returncode == 0:
                    self.drive = letter + ":"
                    break
        if self.drive is None:
            self.skipTest("could not map a drive letter")
        self.addCleanup(subprocess.run, ["subst", self.drive, "/d"], capture_output=True)

    def assert_drive_refused(self, result):
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("source root", result.stderr)
        self.assertEqual(listing(self.root), ["a.txt"])

    def test_python_refuses_the_source_under_another_drive_letter(self):
        self.assert_drive_refused(run_py([self.root, "--out", self.drive + "\\"]))

    def test_powershell_refuses_the_source_under_another_drive_letter(self):
        self.assertTrue(POWERSHELLS, "no PowerShell was found")
        for exe in POWERSHELLS:
            with self.subTest(shell=exe):
                self.assert_drive_refused(run_ps_file(exe, ["-Root", self.root, "-Out", self.drive + "\\"]))

    def test_workspace_under_another_drive_letter_is_excluded(self):
        inside = self.drive + "\\ws"
        commands = [("python", lambda: run_py([self.root, "--out", inside, "--force"]))]
        for exe in POWERSHELLS:
            commands.append((exe, lambda exe=exe: run_ps_file(exe, ["-Root", self.root, "-Out", inside, "-Force"])))
        for name, command in commands:
            with self.subTest(runner=name):
                self.assert_ok(command())
                self.assert_workspace_excluded(os.path.join(self.root, "ws"))

    def test_python(self):
        self.assert_ok(run_py([self.drive + "\\", "--out", self.out]))
        self.assertIn("a.txt", census_rows(self.out))

    def test_powershell(self):
        self.assertTrue(POWERSHELLS, "no PowerShell was found")
        for number, exe in enumerate(POWERSHELLS):
            with self.subTest(shell=exe):
                out = os.path.join(self.tmp, "ws%d" % number)
                self.assert_ok(run_ps_file(exe, ["-Root", self.drive + "\\", "-Out", out]))
                self.assertIn("a.txt", census_rows(out))


if __name__ == "__main__":
    unittest.main()
