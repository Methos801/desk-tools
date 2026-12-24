"""Estimate what GitHub Copilot CLI sends to a model before your question is answered.

Starts a stand-in model on this computer, runs Copilot CLI against it with a
two-plus-two question, and reports the size of the request it received. No real
model is used and no model is billed.

Usage:
    python tools/measure_prompt.py --plugin-dir plugins/desk-tools -- --agent desk-tools:desk-chat

Everything after "--" is passed to Copilot unchanged. Copilot runs with an empty
home folder, so your own settings, plugins and skills are left out. GitHub token
variables are removed, but Copilot may still find a sign-in, for example through
the gh command, and contact GitHub as any Copilot run does. Add --offline to
prevent that; web tools are then left out of the count.

Figures are characters divided by four. They are estimates, not a tokenizer count.
"""
import argparse
import http.server
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading

MODEL = "measure-model"
TOKEN_VARIABLES = ("GH_TOKEN", "GITHUB_TOKEN")


def size(value):
    return len(json.dumps(value, ensure_ascii=False))


def summarize(request):
    """Estimated tokens in each part of one chat completion request."""
    messages = request.get("messages", [])
    system = sum(size(m.get("content")) for m in messages if m.get("role") in ("system", "developer"))
    user = sum(size(m.get("content")) for m in messages if m.get("role") == "user")
    tools = request.get("tools") or []
    tool_chars = size(tools) if tools else 0
    return {
        "system": system // 4,
        "user": user // 4,
        "tools": tool_chars // 4,
        "total": (system + user + tool_chars) // 4,
        "tool_names": [t.get("function", t).get("name") for t in tools],
    }


class StandInModel(http.server.BaseHTTPRequestHandler):
    """Answers every chat request with "ok" and keeps a copy of the request."""

    def log_message(self, *args):
        pass

    def send(self, content_type, body):
        self.send_response(200)
        self.send_header("content-type", content_type)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        listing = {"object": "list", "data": [{"id": MODEL, "object": "model"}]}
        self.send("application/json", json.dumps(listing).encode())

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))))
        self.server.requests.append(request)
        base = {"id": "x", "created": 0, "model": MODEL}
        if request.get("stream"):
            events = []
            for delta, finish in (({"role": "assistant", "content": "ok"}, None), ({}, "stop")):
                choice = {"index": 0, "delta": delta, "finish_reason": finish}
                chunk = dict(base, object="chat.completion.chunk", choices=[choice])
                events.append("data: " + json.dumps(chunk) + "\n\n")
            events.append("data: [DONE]\n\n")
            self.send("text/event-stream", "".join(events).encode())
        else:
            choice = {"index": 0, "message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}
            usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
            answer = dict(base, object="chat.completion", choices=[choice], usage=usage)
            self.send("application/json", json.dumps(answer).encode())


def copilot_environment(base_url, home, offline):
    env = {
        name: value
        for name, value in os.environ.items()
        if not name.upper().startswith("COPILOT_") and name.upper() not in TOKEN_VARIABLES
    }
    env.update(
        HOME=home,
        USERPROFILE=home,
        COPILOT_HOME=os.path.join(home, ".copilot"),
        COPILOT_PROVIDER_BASE_URL=base_url,
        COPILOT_MODEL=MODEL,
        COPILOT_OFFLINE="true" if offline else "false",
        COPILOT_AUTO_UPDATE="false",
        NO_PROXY="127.0.0.1,localhost",
        no_proxy="127.0.0.1,localhost",
        NODE_COMPILE_CACHE=os.path.join(os.path.dirname(home), "node-cache"),
    )
    os.makedirs(env["COPILOT_HOME"])
    return env


def stop_process_tree(process):
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait()


def run_copilot(command, work, env, log_path, timeout):
    """Run Copilot and return its output. After timeout seconds, stop it and all it started."""
    note = ""
    # Output goes to a file: a surviving helper process could hold a pipe open for ever.
    with open(log_path, "wb") as log:
        process = subprocess.Popen(command, cwd=work, env=env, stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            note = "\nCopilot did not finish within %g seconds and was stopped." % timeout
        finally:
            if process.poll() is None:
                stop_process_tree(process)
    with open(log_path, "rb") as log:
        return log.read().decode("utf-8", "replace") + note


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    extra = []
    if "--" in argv:
        split = argv.index("--")
        argv, extra = argv[:split], argv[split + 1:]
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                     epilog='Arguments after "--" are passed to Copilot.')
    parser.add_argument("--copilot", default="copilot", help="Copilot CLI command or path (default: copilot)")
    parser.add_argument("--plugin-dir", help="plugin folder to load")
    parser.add_argument("--offline", action="store_true", help="set COPILOT_OFFLINE=true (no web tools)")
    parser.add_argument("--timeout", type=float, default=180, help="seconds to wait for Copilot (default: 180)")
    args = parser.parse_args(argv)

    program = shutil.which(args.copilot)
    if args.copilot.endswith(".py") and os.path.isfile(args.copilot):
        command = [sys.executable, args.copilot]
    elif program:
        command = [program]
    else:
        print("ERROR: Copilot CLI not found: " + args.copilot, file=sys.stderr)
        return 2
    command += ["-p", "What is 2 plus 2?", "--no-auto-update"]
    if args.plugin_dir:
        command += ["--plugin-dir", os.path.abspath(args.plugin_dir)]
    command += extra
    if command[0].lower().endswith((".cmd", ".bat")):
        for value in command[1:]:
            if re.search(r"[&|<>^]", value) and not re.search(r"\s", value):
                print("ERROR: cmd.exe would misread this argument to " + command[0] + ": " + value,
                      file=sys.stderr)
                return 2

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), StandInModel)
    server.requests = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    scratch = tempfile.mkdtemp(prefix="measure-prompt-")
    try:
        home = os.path.join(scratch, "home")
        work = os.path.join(scratch, "work")
        os.makedirs(work)
        base_url = "http://127.0.0.1:%d/v1" % server.server_address[1]
        env = copilot_environment(base_url, home, args.offline)
        output = run_copilot(command, work, env, os.path.join(scratch, "copilot.log"), args.timeout)
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(scratch, ignore_errors=True)

    chats = [r for r in server.requests if r.get("messages")]
    if not chats:
        print("ERROR: Copilot sent no request to the stand-in model. Its output ended:\n" + output[-800:],
              file=sys.stderr)
        return 1
    result = summarize(max(chats, key=size))
    print("estimated input tokens: {total}  (system {system}, tools {t}, user message {user})".format(
        t=result["tools"], **{k: result[k] for k in ("total", "system", "user")}))
    print("tools: " + ", ".join(result["tool_names"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
