"""Tests for tools/measure_prompt.py. A stand-in script plays the part of Copilot CLI."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "tools", "measure_prompt.py")

FAKE_COPILOT = r'''
import json, os, sys, urllib.request
base = os.environ["COPILOT_PROVIDER_BASE_URL"]
urllib.request.urlopen(base + "/models").read()
report = {
    "argv": sys.argv[1:],
    "tokens_in_env": sorted(n for n in ("GH_TOKEN", "GITHUB_TOKEN", "COPILOT_GITHUB_TOKEN") if n in os.environ),
    "home_is_empty_copy": os.path.isdir(os.environ["COPILOT_HOME"]) and not os.listdir(os.environ["COPILOT_HOME"]),
    "offline": os.environ["COPILOT_OFFLINE"],
    "node_cache": os.environ.get("NODE_COMPILE_CACHE", ""),
    "scratch": os.path.dirname(os.path.dirname(os.environ["COPILOT_HOME"])),
}
with open(os.environ["FAKE_REPORT"], "w", encoding="utf-8") as handle:
    json.dump(report, handle)
payload = {
    "model": os.environ["COPILOT_MODEL"],
    "stream": True,
    "messages": [{"role": "system", "content": "s" * 398}, {"role": "user", "content": "u" * 38}],
    "tools": [{"type": "function", "function": {"name": "view"}}, {"type": "function", "function": {"name": "web_fetch"}}],
}
request = urllib.request.Request(base + "/chat/completions", json.dumps(payload).encode(), {"content-type": "application/json"})
assert b"[DONE]" in urllib.request.urlopen(request).read()
'''


# A stand-in that starts a helper of its own and then hangs, as a launcher script would.
HANGING_COPILOT = r'''
import os, subprocess, sys, time
beat = "import os, time\nfor _ in range(600):\n    open(os.environ['FAKE_BEAT'], 'a').write('.')\n    time.sleep(0.1)\n"
subprocess.Popen([sys.executable, "-c", beat])
time.sleep(60)
'''


def load_module():
    spec = importlib.util.spec_from_file_location("measure_prompt", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MeasurePromptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.report = os.path.join(self.tmp, "report.json")

    def fake(self, source):
        path = os.path.join(self.tmp, "fake_copilot.py")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(source)
        return path

    def measure(self, *args, **extra_env):
        env = dict(os.environ, FAKE_REPORT=self.report, PYTHONDONTWRITEBYTECODE="1", **extra_env)
        return subprocess.run([sys.executable, SCRIPT] + list(args), env=env, capture_output=True, text=True, timeout=120)

    def test_summary_counts_characters_divided_by_four(self):
        summary = load_module().summarize({
            "messages": [{"role": "system", "content": "s" * 398}, {"role": "user", "content": "u" * 38}],
            "tools": [{"type": "function", "function": {"name": "view"}}],
        })
        tools_chars = len(json.dumps([{"type": "function", "function": {"name": "view"}}]))
        self.assertEqual(summary["system"], 100)
        self.assertEqual(summary["user"], 10)
        self.assertEqual(summary["tools"], tools_chars // 4)
        self.assertEqual(summary["total"], (400 + 40 + tools_chars) // 4)
        self.assertEqual(summary["tool_names"], ["view"])

    def test_reports_what_copilot_sent_and_keeps_tokens_out(self):
        result = self.measure("--copilot", self.fake(FAKE_COPILOT), "--plugin-dir", self.tmp, "--", "--agent", "x:y",
                              GH_TOKEN="secret", GITHUB_TOKEN="secret")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("system 100", result.stdout)
        self.assertIn("tools: view, web_fetch", result.stdout)
        with open(self.report, encoding="utf-8") as handle:
            report = json.load(handle)
        self.assertEqual(report["tokens_in_env"], [])
        self.assertTrue(report["home_is_empty_copy"])
        self.assertEqual(report["offline"], "false")
        self.assertIn("-p", report["argv"])
        self.assertEqual(report["argv"][report["argv"].index("--plugin-dir") + 1], os.path.abspath(self.tmp))
        self.assertEqual(report["argv"][-2:], ["--agent", "x:y"])

    def test_temporary_files_of_node_stay_in_the_scratch_folder(self):
        result = self.measure("--copilot", self.fake(FAKE_COPILOT))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        with open(self.report, encoding="utf-8") as handle:
            report = json.load(handle)
        self.assertEqual(os.path.dirname(report["node_cache"]), report["scratch"])
        self.assertFalse(os.path.exists(report["scratch"]))

    def test_timeout_stops_everything_copilot_started(self):
        beat = os.path.join(self.tmp, "beat")
        started = time.monotonic()
        result = self.measure("--copilot", self.fake(HANGING_COPILOT), "--timeout", "3", FAKE_BEAT=beat)
        self.assertLess(time.monotonic() - started, 40)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("did not finish within 3 seconds", result.stderr)
        time.sleep(0.5)
        size = os.path.getsize(beat)
        time.sleep(1.5)
        self.assertEqual(os.path.getsize(beat), size, "the helper process is still running")

    def test_refuses_an_argument_that_cmd_exe_would_split(self):
        batch = os.path.join(self.tmp, "copilot.cmd")
        with open(batch, "w", encoding="utf-8") as handle:
            handle.write("@exit /b 0\n")
        os.chmod(batch, 0o755)
        result = self.measure("--copilot", batch, "--plugin-dir", os.path.join(self.tmp, "R&D"))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("cmd.exe", result.stderr)

    def test_offline_flag_is_passed_on(self):
        result = self.measure("--copilot", self.fake(FAKE_COPILOT), "--offline")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        with open(self.report, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["offline"], "true")

    def test_says_so_when_copilot_sends_no_request(self):
        result = self.measure("--copilot", self.fake("print('not signed in')"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("sent no request", result.stderr)
        self.assertIn("not signed in", result.stderr)

    def test_says_so_when_copilot_is_not_found(self):
        result = self.measure("--copilot", os.path.join(self.tmp, "no-such-program"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("not found", result.stderr)


if __name__ == "__main__":
    unittest.main()
