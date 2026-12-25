"""Tests for what reconcile accepts (reconcile.py and reconcile.ps1) and for the census batch cap.

Run from the repository root:

    python -m unittest discover -s tests -v

PowerShell is chosen as in test_corpus_inventory.py: DESK_PS, else whichever of
`pwsh` and Windows `powershell` are on PATH; DESK_REQUIRE_PS=1 fails instead of
skipping. Standard library only; Python 3.8+.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(REPO, "plugins", "desk-tools", "skills", "corpus-inventory", "scripts")


def find_powershells():
    named = os.environ.get("DESK_PS", "")
    if named:
        return [n.strip() for n in named.split(",") if n.strip()]
    names = ["pwsh"] + (["powershell"] if os.name == "nt" else [])
    return [n for n in names if shutil.which(n)]


POWERSHELLS = find_powershells()


def run(command):
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")


def reconcile_commands(out, *py_args):
    """The same reconcile call for Python and for each PowerShell."""
    commands = [("python", [sys.executable, os.path.join(SCRIPTS, "reconcile.py"), "--out", out] + list(py_args))]
    ps_args = [{"--write": "-Write", "--batch": "-Batch"}.get(a, a) for a in py_args]
    for exe in POWERSHELLS:
        commands.append((exe, [exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                               os.path.join(SCRIPTS, "reconcile.ps1"), "-Out", out] + ps_args))
    return commands


class Workspace(unittest.TestCase):
    """A censused tree of two small files, one oversized file and one excluded file."""

    def setUp(self):
        if not POWERSHELLS and os.environ.get("DESK_REQUIRE_PS"):
            self.fail("DESK_REQUIRE_PS is set but no PowerShell was found")
        self.tmp = tempfile.mkdtemp(prefix="desk-rec-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, "src")
        self.out = os.path.join(self.tmp, "ws")
        os.makedirs(self.root)
        for name, size in (("a.txt", 10), ("b.txt", 11), ("big.txt", 500), ("skip.log", 5)):
            with open(os.path.join(self.root, name), "wb") as handle:
                handle.write(b"x" * size)
        self.census(self.root, self.out, "--exclude", "*.log", "--batch-tokens", "50")
        # Census order is byte order by name: a.txt, b.txt, big.txt, skip.log.
        self.a, self.b, self.big, self.skipped = "F000001", "F000002", "F000003", "F000004"

    def census(self, root, out, *extra):
        result = run([sys.executable, os.path.join(SCRIPTS, "census.py"), root, "--out", out] + list(extra))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def append(self, name, lines, encoding="utf-8"):
        with open(os.path.join(self.out, name), "a", encoding=encoding, newline="\n") as handle:
            for line in lines:
                handle.write((line if isinstance(line, str) else json.dumps(line, ensure_ascii=False)) + "\n")

    def records(self, *lines):
        self.append("ARTIFACT_RECORDS.jsonl", lines)

    def complete_directories(self):
        self.append("DIRECTORY_LEDGER.jsonl", [{"directory_id": "D000001", "status": "COMPLETE", "summary": "root"}])

    def good_records(self):
        return [
            {"item_id": self.a, "status": "REVIEWED", "summary": "first"},
            {"item_id": self.b, "status": "REVIEWED", "summary": "second"},
            {"item_id": self.big, "status": "REVIEWED", "summary": "large", "segments_total": 3,
             "segments_done": [1, 2, 3]},
        ]

    def check(self, *args):
        """Run every implementation, require identical results, and return (exit code, report)."""
        results = [(name, run(command)) for name, command in reconcile_commands(self.out, *args)]
        first_name, first = results[0]
        for name, result in results[1:]:
            self.assertEqual((result.returncode, result.stdout), (first.returncode, first.stdout),
                             "%s differs from %s\n%s" % (name, first_name, result.stderr))
        self.assertNotIn("Traceback", first.stderr)
        return first.returncode, json.loads(first.stdout)

    def assert_reconciled(self):
        code, report = self.check()
        self.assertEqual((code, report["result"], report["errors"]), (0, "RECONCILED", []))

    def assert_errors(self, *expected):
        code, report = self.check()
        self.assertEqual((code, report["result"]), (2, "ERRORS"), report)
        for text in expected:
            self.assertTrue(any(text in error for error in report["errors"]), (text, report["errors"]))
        return report


class EvidenceTests(Workspace):
    def test_complete_records_reconcile(self):
        self.records(*self.good_records())
        self.complete_directories()
        self.assert_reconciled()

    def test_bare_reviewed_records_are_errors(self):
        self.records(*[{"item_id": i, "status": "REVIEWED"} for i in (self.a, self.b, self.big)])
        self.complete_directories()
        report = self.assert_errors("REVIEWED needs a summary for " + self.a,
                                    "REVIEWED needs every segment for oversized " + self.big)
        self.assertEqual(report["error_count"], 4)

    def test_blank_or_non_text_summary_is_an_error(self):
        self.records({"item_id": self.a, "status": "REVIEWED", "summary": "   "},
                     {"item_id": self.b, "status": "REVIEWED", "summary": ["second"]})
        self.assert_errors("needs a summary for " + self.a, "needs a summary for " + self.b)

    def test_a_later_complete_line_clears_the_error(self):
        self.records({"item_id": self.a, "status": "REVIEWED"}, *self.good_records())
        self.complete_directories()
        self.assert_reconciled()

    def test_failed_and_needs_review_need_a_reason(self):
        self.records({"item_id": self.a, "status": "FAILED"},
                     {"item_id": self.b, "status": "NEEDS_REVIEW", "notes": ""})
        self.assert_errors("FAILED needs a reason in notes for " + self.a,
                           "NEEDS_REVIEW needs a reason in notes for " + self.b)

    def test_failed_with_a_reason_is_accepted(self):
        good = self.good_records()
        self.records({"item_id": self.a, "status": "FAILED", "notes": "password protected; ask for a copy"},
                     good[1], good[2])
        self.complete_directories()
        self.assert_reconciled()

    def test_oversized_item_needs_all_segments(self):
        for total, done in ((3, [1, 3]), (3, []), (0, []), ("3", [1, 2, 3]), (3, "123"), (3, ["1", "2", "3"])):
            with self.subTest(total=total, done=done):
                self.records({"item_id": self.big, "status": "REVIEWED", "summary": "large",
                              "segments_total": total, "segments_done": done})
                self.assert_errors("needs every segment for oversized " + self.big)

    def test_reviewing_an_excluded_item_is_an_error(self):
        for status in ("REVIEWED", "PARTIAL"):
            with self.subTest(status=status):
                self.records({"item_id": self.skipped, "status": status, "summary": "read anyway"})
                self.assert_errors(self.skipped + " was excluded by rule and must not be reviewed")

    def test_batch_check_reports_missing_evidence(self):
        self.records({"item_id": self.a, "status": "REVIEWED"})
        code, report = self.check("--batch", "B00001")
        self.assertEqual((code, report["result"]), (2, "ERRORS"), report)


class BadInputTests(Workspace):
    def test_status_that_is_not_text_is_an_error(self):
        for status in (["REVIEWED"], ["REVIEWED", "FAILED"], {"a": 1}, 7, None):
            with self.subTest(status=status):
                self.records({"item_id": self.a, "status": status, "summary": "x"})
                self.assert_errors("invalid status", self.a)

    def test_item_id_that_is_not_text_is_an_error(self):
        self.records({"item_id": [self.a], "status": "REVIEWED", "summary": "x"})
        self.assert_errors("unknown item_id")

    def test_directory_status_that_is_not_text_is_an_error(self):
        self.append("DIRECTORY_LEDGER.jsonl", [{"directory_id": "D000001", "status": ["COMPLETE"]}])
        self.assert_errors("invalid status", "D000001")

    def test_utf8_byte_order_mark_is_accepted(self):
        with open(os.path.join(self.out, "ARTIFACT_RECORDS.jsonl"), "wb") as handle:
            handle.write(b"\xef\xbb\xbf" + "".join(json.dumps(r) + "\n" for r in self.good_records()).encode())
        self.complete_directories()
        self.assert_reconciled()

    def test_utf16_records_with_a_byte_order_mark_are_accepted(self):
        text = "".join(json.dumps(r) + "\r\n" for r in self.good_records())
        with open(os.path.join(self.out, "ARTIFACT_RECORDS.jsonl"), "wb") as handle:
            handle.write(b"\xff\xfe" + text.encode("utf-16-le"))
        self.complete_directories()
        self.assert_reconciled()

    def test_utf16_appended_to_utf8_is_an_error_not_a_crash(self):
        with open(os.path.join(self.out, "ARTIFACT_RECORDS.jsonl"), "ab") as handle:
            handle.write((json.dumps(self.good_records()[0]) + "\n").encode())
            handle.write((json.dumps(self.good_records()[1]) + "\r\n").encode("utf-16-le"))
        self.assert_errors("invalid JSON")

    def test_a_summary_that_is_only_a_date_counts_as_text(self):
        good = self.good_records()
        good[0]["summary"] = "2026-01-01T00:00:00Z"
        self.records(*good)
        self.complete_directories()
        self.assert_reconciled()

    def test_a_summary_of_only_separators_is_blank(self):
        self.records({"item_id": self.a, "status": "REVIEWED", "summary": "\x1f\x1c \u00a0"})
        self.assert_errors("needs a summary for " + self.a)

    def test_field_names_are_case_sensitive(self):
        self.records({"Item_Id": self.a, "Status": "REVIEWED", "summary": "x"})
        self.assert_errors("unknown item_id")

    def test_a_line_that_is_not_utf8_does_not_crash(self):
        with open(os.path.join(self.out, "ARTIFACT_RECORDS.jsonl"), "ab") as handle:
            handle.write(b'{"item_id":"F000001","status":"REVIEWED","summary":"caf\xe9"}\n')
        code, report = self.check()
        self.assertEqual((code, report["result"]), (1, "INCOMPLETE"), report)


class UnreadStatusTests(Workspace):
    """Leaving an item unread is as much a claim as reading it, so it needs a reason."""

    def test_marking_an_item_unread_needs_a_reason(self):
        for status in ("METADATA_ONLY", "INACCESSIBLE"):
            with self.subTest(status=status):
                self.records({"item_id": self.a, "status": status})
                self.assert_errors("%s needs a reason in notes for %s" % (status, self.a))

    def test_marking_an_item_unread_with_a_reason_is_accepted(self):
        good = self.good_records()
        self.records({"item_id": self.a, "status": "METADATA_ONLY", "notes": "census level only"}, good[1], good[2])
        self.complete_directories()
        self.assert_reconciled()

    def test_only_the_census_can_exclude_an_item(self):
        self.records({"item_id": self.a, "status": "EXCLUDED_BY_RULE", "notes": "not needed"})
        self.assert_errors(self.a + " was not excluded by the census")

    def test_repeating_what_the_census_decided_needs_no_reason(self):
        self.records(*self.good_records())
        self.records({"item_id": self.skipped, "status": "EXCLUDED_BY_RULE"})
        self.complete_directories()
        self.assert_reconciled()


class StrictJsonTests(Workspace):
    def replace_records(self, *lines):
        with open(os.path.join(self.out, "ARTIFACT_RECORDS.jsonl"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write("".join(line + "\n" for line in lines))

    def test_lines_that_are_not_strict_json_are_errors_in_both_languages(self):
        base = '"item_id":"F000001","status":"REVIEWED","summary":"x"'
        for line in ("{item_id:'F000001',status:'REVIEWED',summary:'x'}", "{%s,}" % base, "{%s} // done" % base,
                     "{%s /* done */}" % base, '{%s,"n":01}' % base, '{%s,"n":+1}' % base, '{%s,"n":.5}' % base,
                     '{%s,"n":NaN}' % base, '{%s,"n":-Infinity}' % base, '{%s,"n":True}' % base,
                     '{"item_id":"F000001","status":"REVIEWED","summary":"a\tb"}', "{%s}{%s}" % (base, base),
                     '{%s,"n":[1,]}' % base, '{%s "n":1}' % base, '{%s,"n":"\\q"}' % base,
                     "\u00a0{%s}" % base, "{%s" % base):
            with self.subTest(line=line):
                self.replace_records(line)
                self.assert_errors("ARTIFACT_RECORDS.jsonl:1: invalid JSON")

    def test_a_wrapped_object_is_not_an_object(self):
        for line in ('[{"item_id":"F000001","status":"REVIEWED","summary":"x"}]', "[]", "3", '"x"', "null", "true"):
            with self.subTest(line=line):
                self.replace_records(line)
                self.assert_errors("ARTIFACT_RECORDS.jsonl:1: not a JSON object")

    def test_unusual_but_valid_json_is_accepted(self):
        extra = ('"n":[-0,1.5e+3,2E-2,true,false,null,[],{},{"deep":[{"a":"b"}]}],'
                 '"s":"q\\" \\\\ \\/ \\b \\f \\n \\r \\t \\u00e9","Exact":1,"Exact":2')
        lines = ['  { "item_id" : "%s" , "status":"REVIEWED","summary":"ok",%s }  ' % (self.a, extra)]
        lines += [json.dumps(r) for r in self.good_records()[1:]]
        self.replace_records(*lines)
        self.complete_directories()
        self.assert_reconciled()

    def test_empty_or_case_colliding_keys_are_errors_in_both_languages(self):
        for extra in ('"notes":"a","Notes":"b"', '"":1', '"n":{"a":1,"A":2}'):
            with self.subTest(extra=extra):
                self.replace_records('{"item_id":"F000001","status":"REVIEWED","summary":"x",%s}' % extra)
                self.assert_errors("ARTIFACT_RECORDS.jsonl:1: invalid JSON")

    def test_a_line_of_separators_is_blank_in_both_languages(self):
        self.replace_records("\x1c\x1d \u00a0", *[json.dumps(r) for r in self.good_records()])
        self.complete_directories()
        self.assert_reconciled()

    def test_odd_values_are_reported_the_same_way(self):
        for line in ('{"item_id":"F000001","status":1.0}', '{"item_id":"2026-01-01T00:00:00Z","status":"REVIEWED"}',
                     '{"item_id":12345678901234567890,"status":"REVIEWED"}',
                     '{"item_id":"F000001","status":"2026-01-01T00:00:00Z"}'):
            with self.subTest(line=line):
                self.replace_records(line)
                code, report = self.check()
                self.assertEqual((code, report["result"]), (2, "ERRORS"), report)


class WorkspaceFileTests(Workspace):
    def complete(self):
        self.records(*self.good_records())
        self.complete_directories()

    def path(self, name):
        return os.path.join(self.out, name)

    def rewrite(self, name, change):
        with open(self.path(name), encoding="utf-8", newline="") as handle:
            text = handle.read()
        with open(self.path(name), "w", encoding="utf-8", newline="") as handle:
            handle.write(change(text))

    def test_a_missing_queue_is_an_error(self):
        self.complete()
        os.remove(self.path("QUEUE.jsonl"))
        self.assert_errors("QUEUE.jsonl: missing")

    def test_a_queue_that_lost_batches_is_an_error(self):
        self.complete()
        self.rewrite("QUEUE.jsonl", lambda text: text.split("\n")[0] + "\n")
        self.assert_errors("QUEUE.jsonl: census items missing from every batch")

    def test_a_batch_without_a_list_of_ids_is_an_error(self):
        self.complete()
        self.append("QUEUE.jsonl", [{"batch_id": "B09999", "item_ids": 5, "oversized": True}])
        self.assert_errors("item_ids is not a list of IDs")

    def test_a_missing_ledger_is_an_error(self):
        self.complete()
        os.remove(self.path("DIRECTORY_LEDGER.jsonl"))
        self.assert_errors("DIRECTORY_LEDGER.jsonl: missing")

    def test_a_ledger_that_lost_a_directory_is_an_error(self):
        self.complete()
        self.rewrite("DIRECTORY_LEDGER.jsonl", lambda text: "")
        self.assert_errors("DIRECTORY_LEDGER.jsonl: census directories missing")

    def test_an_emptied_census_is_an_error(self):
        self.complete()
        self.rewrite("CORPUS_CENSUS.csv", lambda text: "")
        self.assert_errors("CORPUS_CENSUS.csv: missing header")

    def test_a_census_saved_again_with_a_byte_order_mark_is_read(self):
        self.complete()
        self.rewrite("CORPUS_CENSUS.csv", lambda text: "\ufeff" + text)
        self.assert_reconciled()


class BatchCapTests(Workspace):
    def batches(self, out):
        with open(os.path.join(out, "QUEUE.jsonl"), encoding="utf-8") as handle:
            return [len(json.loads(line)["item_ids"]) for line in handle]

    def test_batches_hold_at_most_the_cap_in_both_languages(self):
        root = os.path.join(self.tmp, "many")
        os.makedirs(root)
        for number in range(60):
            with open(os.path.join(root, "f%02d.bin" % number), "wb") as handle:
                handle.write(b"\x00data")
        self.census(root, os.path.join(self.tmp, "default"))
        self.assertEqual(self.batches(os.path.join(self.tmp, "default")), [25, 25, 10])
        self.census(root, os.path.join(self.tmp, "capped"), "--max-items", "40")
        self.assertEqual(self.batches(os.path.join(self.tmp, "capped")), [40, 20])
        for number, exe in enumerate(POWERSHELLS):
            out = os.path.join(self.tmp, "ps%d" % number)
            result = run([exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                          os.path.join(SCRIPTS, "census.ps1"), "-Root", root, "-Out", out, "-MaxItems", "40"])
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(self.batches(out), [40, 20])

    def test_cap_below_one_is_refused(self):
        result = run([sys.executable, os.path.join(SCRIPTS, "census.py"), self.root,
                      "--out", os.path.join(self.tmp, "zero"), "--max-items", "0"])
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
