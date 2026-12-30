#!/usr/bin/env python3
"""Scoped smoke checks for ticket 06: inspection commands and wait.

Two scenarios:

1. A fake `dormer` shim on PATH records every envelope and proves the exact arguments:
   `preview_evaluate` expression + timeoutMs, `preview_trace` clear flag and buffer order,
   `preview_capture` inline vs absolute output path, `preview_wait_for` condition/value and
   explicit timeoutMs (remaining clamped to 60000, raw for wait), engine `javascript` and
   `timeout` errors exiting 4, overwrite refusal exiting 2 with no engine call, retry rules,
   and `--json` / `--raw` consistency.
2. The real `dormer` engine with an HTTP loopback fixture proves behavior end to end:
   `eval` JSON values and a `javascript` error, `console`/`requests` contents and
   `--clear`, `screenshot` inline / file / refusal / relative path, satisfied `wait`
   conditions (text under 1s), unsatisfied `wait --timeout` exiting 5 at the client
   deadline without hanging, and the daemon surviving after the timeout.

Usage: python3 tests/smoke_06.py
Exit 0 only when every assertion passes.
"""

import contextlib
import functools
import http.server
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

from engine_mode import MODE  # noqa: F401

ROOT = pathlib.Path(__file__).resolve().parent.parent
BKIT = pathlib.Path(os.environ.get("BKIT_BIN", ROOT / "build" / "bkit"))

FAKE_DORMER = r'''#!/usr/bin/env python3
import json, os, sys

WEB = [
    "preview_open", "preview_status", "preview_close", "preview_resize",
    "preview_navigate", "preview_evaluate", "preview_act", "preview_snapshot",
    "preview_capture", "preview_trace", "preview_wait_for", "preview_back",
    "preview_forward", "preview_reload", "preview_cookies", "preview_events",
    "preview_handoff", "preview_send", "preview_receive", "preview_set_cookies", "scene_query",
]
MEDIA = ["media_probe", "film_frames", "media_transcode", "image_thumbnails"]

LOG = os.environ.get("FAKE_LOG", "")


def log_envelope(env):
    if LOG:
        with open(LOG, "a") as f:
            f.write(json.dumps({
                "id": env.get("id"),
                "name": env.get("name"),
                "arguments": env.get("arguments") or {},
            }) + "\n")


def reset_trace(state):
    state["console"] = [
        {"level": "log", "text": "fake-log"},
        {"level": "error", "text": "fake-error"},
    ]
    state["network"] = [
        {"url": "http://fake.test/", "status": 200, "type": "navigation"},
        {"url": "http://fake.test/a.js", "status": 200, "type": "script"},
    ]


def handle(name, args, tabs, state):
    if name == "preview_open":
        tab = args.get("tabId") or "default"
        w = args.get("width") or 1024
        h = args.get("height") or 768
        url = args.get("url") or "about:blank"
        tabs[tab] = {"width": w, "height": h, "url": url}
        return {
            "handoff": False, "visible": False, "title": "Fake Page", "tabId": tab,
            "loading": False, "offscreen": False,
            "viewport": {"width": w, "height": h}, "url": url,
        }
    if name == "preview_status":
        tab = args.get("tabId")
        if tab not in tabs:
            return {"error": "Unknown tab", "code": "unknown_tab"}
        t = tabs[tab]
        return {
            "handoff": False, "visible": False, "title": "Fake Page", "tabId": tab,
            "loading": False, "offscreen": False,
            "viewport": {"width": t["width"], "height": t["height"]}, "url": t["url"],
        }
    if name == "preview_close":
        tab = args.get("tabId")
        tabs.pop(tab, None)
        return {"closed": tab}
    if name == "scene_query":
        return {"nodes": [], "total": 0, "truncated": False, "sceneId": "fake-scene"}
    if name == "preview_snapshot":
        tab = args.get("tabId") or "default"
        return {
            "tabId": tab, "url": tabs.get(tab, {}).get("url", ""), "title": "Fake Page",
            "visibleText": "", "dom": "<html><body></body></html>",
            "consoleEntries": state["console"], "networkEntries": state["network"],
            "interactiveElements": [],
        }
    if name == "preview_evaluate":
        expr = args.get("expression") or ""
        if expr == "__reset_trace":
            reset_trace(state)
            return {"value": "reset"}
        if expr == "1+1":
            return {"value": 2}
        if expr == "document.title":
            return {"value": "Fake Title"}
        if expr == "null":
            return {"value": None}
        if expr == "({a:1,b:[true,null]})":
            return {"value": {"a": 1, "b": [True, None]}}
        if expr == "document.body":
            return {"error": "JavaScript execution returned a result of an unsupported type",
                    "code": "javascript"}
        if expr == "syntax_error":
            return {"error": "SyntaxError: Unexpected end of script", "code": "javascript"}
        return {"value": expr}
    if name == "preview_trace":
        tab = args.get("tabId")
        if tab not in tabs:
            return {"error": "Unknown tab", "code": "unknown_tab"}
        out = {
            "consoleEntries": list(state["console"]),
            "networkEntries": list(state["network"]),
        }
        if args.get("clear"):
            state["console"] = []
            state["network"] = []
        return out
    if name == "preview_capture":
        tab = args.get("tabId")
        if tab not in tabs:
            return {"error": "Unknown tab", "code": "unknown_tab"}
        output = args.get("output")
        if output:
            try:
                with open(output, "xb") as f:
                    f.write(b"\x89PNG\r\n\x1a\nFAKE")
            except FileExistsError:
                return {"error": "The file already exists.", "code": "operation_failed"}
            return {"text": "Fake", "screenshotPath": output, "width": 100, "height": 100}
        return {
            "text": "Fake",
            "screenshot": {"mimeType": "image/png", "data": "iVBORw0KGgo=", "width": 100, "height": 100},
        }
    if name == "preview_wait_for":
        tab = args.get("tabId") or "default"
        if tab not in tabs:
            return {"error": "Unknown tab", "code": "unknown_tab"}
        if args.get("value") == "never":
            return {"error": "Condition timed out", "code": "timeout"}
        return {"value": True}
    if name == "preview_profiles":
        return {"removed": args.get("remove"), "profiles": []}
    return {"error": "Unknown tool: " + str(name), "code": "invalid_arguments"}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "list":
        tools = [{"_meta": {"version": 2, "capability": "web"}, "name": n} for n in WEB]
        tools += [{"_meta": {"version": 2, "capability": "media"}, "name": n} for n in MEDIA]
        sys.stdout.write(json.dumps(tools) + "\n")
        sys.stdout.flush()
        return
    if len(sys.argv) <= 1 or sys.argv[1] != "session":
        sys.stderr.write("fake dormer: only `list` and `session` are supported\n")
        sys.exit(2)
    tabs = {}
    state = {}
    reset_trace(state)
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            env = json.loads(raw)
        except Exception:
            continue
        log_envelope(env)
        result = handle(env.get("name"), env.get("arguments") or {}, tabs, state)
        sys.stdout.write(json.dumps({"v": 2, "id": env.get("id"), "result": result}) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
'''

PAGE = """<!doctype html>
<html>
<head><meta charset="utf-8"><title>Inspect Fixture</title></head>
<body>
  <div id="out" role="status">idle</div>
  <p id="ready">clicked: pending</p>
  <button id="go" aria-label="Go"
    onclick="document.getElementById('out').textContent='clicked: yes'">Go</button>
  <script>
    console.log('page-log-ready');
    console.warn('page-warn-entry');
    console.error('page-error-entry');
    fetch('/data.json').then(function (r) { return r.json(); }).then(function (d) {
      console.log('fetch-done:' + d.ok);
    });
  </script>
</body>
</html>
"""

FAILURES = []
PASSES = 0
ROOTS = []


def check(label, cond, detail=""):
    global PASSES
    if cond:
        PASSES += 1
        print(f"ok   {label}")
    else:
        FAILURES.append(label)
        extra = f": {detail}" if detail else ""
        print(f"FAIL {label}{extra}")
    return bool(cond)


def expect_exit(res, want, label):
    return check(
        label,
        res.returncode == want,
        f"exit {res.returncode} != {want}; stdout={res.stdout!r} stderr={res.stderr!r}",
    )


def new_root(tag):
    root = pathlib.Path(tempfile.mkdtemp(prefix=f"bk06-{tag}-", dir="/tmp"))
    ROOTS.append(root)
    return root


def kill_leftovers(root):
    pid = read_pid(root)
    if alive(pid):
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGTERM)
        wait_until(lambda: not alive(pid), 2.0)
        if alive(pid):
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGKILL)


def read_pid(root):
    try:
        return int((root / "sessions" / "default" / "pid").read_text().strip())
    except (OSError, ValueError):
        return 0


def alive(pid):
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def wait_until(cond, timeout=3.0, interval=0.05):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(interval)
    return cond()


def sock_path(root):
    return root / "sessions" / "default" / "sock"


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


FAKE_HOME = pathlib.Path(tempfile.mkdtemp(prefix="bk06-fake-", dir="/tmp"))
ROOTS.append(FAKE_HOME)
FAKEBIN = FAKE_HOME / "bin"
FAKEBIN.mkdir()
_FAKE = FAKEBIN / "dormer"
_FAKE.write_text(FAKE_DORMER)
os.chmod(_FAKE, 0o700)
DEFAULT_ENV = os.environ.copy()


def make_env(root, fake=False):
    env = DEFAULT_ENV.copy()
    env["BKIT_STATE"] = str(root)
    env["BKIT_SESSION"] = "default"  # Explicit session; project defaults covered in agent.py (ADR-0021).
    if fake:
        env["PATH"] = str(FAKEBIN) + os.pathsep + env.get("PATH", "")
        env["FAKE_LOG"] = str(root / "fake.log")
    return env


def run(root, *args, fake=False, timeout=30, cwd=None):
    # ADR-0021 point 5: action reports have their own counter-backed agent scenarios.
    if args and args[0] in {"open", "goto", "click", "fill", "type", "press", "scroll", "select", "upload"}:
        args = (*args, "--no-report")
    return subprocess.run(
        [str(BKIT), *args],
        capture_output=True,
        text=True,
        env=make_env(root, fake=fake),
        timeout=timeout,
        cwd=cwd,
    )


def envelopes(root):
    p = root / "fake.log"
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]


def tool_envs(root, tool):
    return [e for e in envelopes(root) if e.get("name") == tool]


def last_tool(root, tool):
    found = tool_envs(root, tool)
    return found[-1]["arguments"] if found else {}


def scenario_fake():
    print("\n== fake engine: envelopes, errors, overwrite, --json/--raw ==")
    root = new_root("fake")
    try:
        res = run(root, "open", "http://fake.test/", fake=True)
        expect_exit(res, 0, "fake open exits 0")

        # ---- eval ----
        res = run(root, "eval", "1+1", fake=True)
        expect_exit(res, 0, "eval 1+1 exits 0")
        check("eval prints raw JSON number", res.stdout == "2\n", repr(res.stdout))
        a = last_tool(root, "preview_evaluate")
        check("eval sends expression and tabId", a.get("expression") == "1+1" and a.get("tabId") == "default", str(a))
        tms = a.get("timeoutMs")
        check("eval sends explicit timeoutMs ~15000", isinstance(tms, int) and 14000 <= tms <= 15000, str(a))

        res = run(root, "eval", "document.title", fake=True)
        expect_exit(res, 0, "eval document.title exits 0")
        check("eval prints a JSON string with quotes", res.stdout == '"Fake Title"\n', repr(res.stdout))
        check("eval string output parses as JSON", json.loads(res.stdout) == "Fake Title", repr(res.stdout))

        res = run(root, "eval", "null", fake=True)
        expect_exit(res, 0, "eval null exits 0")
        check("eval prints JSON null", res.stdout == "null\n", repr(res.stdout))

        res = run(root, "eval", "({a:1,b:[true,null]})", fake=True)
        expect_exit(res, 0, "eval object exits 0")
        check("eval prints a raw JSON object", json.loads(res.stdout) == {"a": 1, "b": [True, None]}, repr(res.stdout))

        res = run(root, "--json", "eval", "1+1", fake=True)
        expect_exit(res, 0, "eval --json exits 0")
        check("eval --json prints the reply data payload", json.loads(res.stdout) == {"value": 2}, repr(res.stdout))

        res = run(root, "--raw", "eval", "1+1", fake=True)
        expect_exit(res, 0, "ADR-0021: eval --raw returns uncapped payload")
        check("eval --raw is the engine payload", json.loads(res.stdout) == {"value": 2}, res.stdout)

        res = run(root, "eval", "document.body", fake=True)
        expect_exit(res, 4, "eval javascript error exits 4")
        check("javascript error message reaches stderr", "unsupported type" in res.stderr and "[javascript]" in res.stderr, res.stderr)
        check("javascript error prints nothing to stdout", res.stdout == "", repr(res.stdout))

        res = run(root, "eval", "syntax_error", fake=True)
        expect_exit(res, 4, "eval syntax error exits 4")
        check("syntax error message is preserved", "SyntaxError" in res.stderr and "[javascript]" in res.stderr, res.stderr)

        before = len(envelopes(root))
        res = run(root, "eval", fake=True)
        expect_exit(res, 2, "eval without EXPR exits 2")
        res = run(root, "eval", "", fake=True)
        expect_exit(res, 2, "eval with empty EXPR exits 2")
        check("rejected eval sends no engine envelope", len(envelopes(root)) == before, str(len(envelopes(root)) - before))

        # ---- console / requests: non-destructive then --clear ----
        res = run(root, "console", fake=True)
        expect_exit(res, 0, "console exits 0")
        check("console prints formatted level and text", res.stdout == '[log] "fake-log"\n[error] "fake-error"\n', repr(res.stdout))
        a = last_tool(root, "preview_trace")
        check("console reads preview_trace without clear", a.get("tabId") == "default" and "clear" not in a, str(a))
        res2 = run(root, "console", fake=True)
        check("console default is non-destructive (repeat equal)", res2.returncode == 0 and res2.stdout == res.stdout, repr(res2.stdout))

        res = run(root, "console", "--clear", fake=True)
        expect_exit(res, 0, "console --clear exits 0")
        check("console --clear prints entries before clearing", res.stdout == '[log] "fake-log"\n[error] "fake-error"\n', repr(res.stdout))
        a = last_tool(root, "preview_trace")
        check("console --clear sends clear:true", a.get("clear") is True, str(a))
        res = run(root, "console", fake=True)
        expect_exit(res, 0, "console after --clear exits 0")
        check("console after --clear is empty", res.stdout == "", repr(res.stdout))

        res = run(root, "eval", "__reset_trace", fake=True)
        expect_exit(res, 0, "fake trace reset exits 0")

        res = run(root, "requests", fake=True)
        expect_exit(res, 0, "requests exits 0")
        want_req = '200 navigation "http://fake.test/"\n200 script "http://fake.test/a.js"\n'
        check("requests prints status, type and url", res.stdout == want_req, repr(res.stdout))
        a = last_tool(root, "preview_trace")
        check("requests reads preview_trace without clear", "clear" not in a, str(a))
        res2 = run(root, "requests", fake=True)
        check("requests default is non-destructive (repeat equal)", res2.returncode == 0 and res2.stdout == res.stdout, repr(res2.stdout))
        res = run(root, "requests", "--clear", fake=True)
        expect_exit(res, 0, "requests --clear exits 0")
        check("requests --clear prints entries before clearing", res.stdout == want_req, repr(res.stdout))
        check("requests --clear sends clear:true", last_tool(root, "preview_trace").get("clear") is True, str(last_tool(root, "preview_trace")))
        res = run(root, "requests", fake=True)
        expect_exit(res, 0, "requests after --clear exits 0")
        check("requests after --clear is empty", res.stdout == "", repr(res.stdout))

        res = run(root, "eval", "__reset_trace", fake=True)
        expect_exit(res, 0, "fake trace reset 2 exits 0")
        res = run(root, "--json", "console", fake=True)
        expect_exit(res, 0, "console --json exits 0")
        try:
            payload = json.loads(res.stdout)
        except Exception:
            payload = None
        check(
            "console --json prints the trace payload",
            isinstance(payload, dict) and isinstance(payload.get("consoleEntries"), list) and isinstance(payload.get("networkEntries"), list),
            res.stdout,
        )
        res = run(root, "--json", "requests", fake=True)
        expect_exit(res, 0, "requests --json exits 0")
        try:
            payload = json.loads(res.stdout)
        except Exception:
            payload = None
        check(
            "requests --json prints the trace payload",
            isinstance(payload, dict) and isinstance(payload.get("networkEntries"), list),
            res.stdout,
        )
        res = run(root, "--raw", "console", fake=True)
        expect_exit(res, 0, "ADR-0021: console --raw returns uncapped payload")
        check("console --raw is the engine trace payload", isinstance(json.loads(res.stdout).get("consoleEntries"), list), res.stdout)

        # ---- screenshot ----
        before = len(tool_envs(root, "preview_capture"))
        res = run(root, "screenshot", fake=True)
        expect_exit(res, 0, "screenshot inline exits 0")
        check("screenshot without --filename prints inline screenshot", res.stdout == "inline screenshot\n", repr(res.stdout))
        a = last_tool(root, "preview_capture")
        check("screenshot inline omits output", a.get("tabId") == "default" and "output" not in a, str(a))

        res = run(root, "--json", "screenshot", fake=True)
        expect_exit(res, 0, "screenshot --json exits 0")
        try:
            payload = json.loads(res.stdout)
        except Exception:
            payload = None
        check(
            "screenshot --json prints inline screenshot payload",
            isinstance(payload, dict) and isinstance(payload.get("screenshot"), dict) and "screenshotPath" not in payload,
            res.stdout[:200],
        )

        rel_cwd = pathlib.Path(tempfile.mkdtemp(prefix="bk06-cwd-", dir="/tmp"))
        ROOTS.append(rel_cwd)
        expected_rel = os.path.join(os.path.realpath(str(rel_cwd)), "shot.png")
        res = run(root, "screenshot", "--filename", "shot.png", fake=True, cwd=str(rel_cwd))
        expect_exit(res, 0, "screenshot --filename relative exits 0")
        a = last_tool(root, "preview_capture")
        check("relative --filename resolves against cwd before engine", a.get("output") == expected_rel, str(a))
        check("screenshot prints the written path", res.stdout.strip() == expected_rel, repr(res.stdout))
        check("screenshot file exists at the resolved path", os.path.exists(expected_rel), expected_rel)

        captured = pathlib.Path(expected_rel).read_bytes()
        before = len(tool_envs(root, "preview_capture"))
        res = run(root, "screenshot", "--filename", "shot.png", fake=True, cwd=str(rel_cwd))
        expect_exit(res, 2, "screenshot to an existing path exits 2")
        check("overwrite refusal message is clear", "exists" in res.stderr and "overwrite" in res.stderr and expected_rel in res.stderr, res.stderr)
        check("overwrite refusal prints nothing to stdout", res.stdout == "", repr(res.stdout))
        check("overwrite refusal does not call the engine", len(tool_envs(root, "preview_capture")) == before, str(len(tool_envs(root, "preview_capture")) - before))
        check("existing screenshot is not overwritten", pathlib.Path(expected_rel).read_bytes() == captured)

        abs_path = str(root / "abs.png")
        res = run(root, "screenshot", "--filename", abs_path, fake=True)
        expect_exit(res, 0, "screenshot --filename absolute exits 0")
        check("absolute --filename is sent unchanged", last_tool(root, "preview_capture").get("output") == abs_path, str(last_tool(root, "preview_capture")))
        check("absolute screenshot prints its path", res.stdout.strip() == abs_path, repr(res.stdout))

        res = run(root, "--json", "screenshot", "--filename", str(root / "json.png"), fake=True)
        expect_exit(res, 0, "screenshot --filename --json exits 0")
        try:
            payload = json.loads(res.stdout)
        except Exception:
            payload = None
        check(
            "screenshot --json prints the capture data payload",
            isinstance(payload, dict) and payload.get("screenshotPath") == str(root / "json.png"),
            res.stdout[:200],
        )

        # ---- wait ----
        res = run(root, "wait", "text", "ready", "--timeout", "5000", fake=True)
        expect_exit(res, 0, "wait text exits 0")
        check("wait prints ok", res.stdout == "ok\n", repr(res.stdout))
        a = last_tool(root, "preview_wait_for")
        check(
            "wait sends condition, value and tabId",
            a.get("condition") == "text" and a.get("value") == "ready" and a.get("tabId") == "default",
            str(a),
        )
        tms = a.get("timeoutMs")
        check("wait sends remaining timeoutMs explicitly", isinstance(tms, int) and 4500 <= tms <= 5000, str(a))

        res = run(root, "wait", "selector", "#out", "--timeout", "90000", fake=True)
        expect_exit(res, 0, "wait selector --timeout 90000 exits 0")
        a = last_tool(root, "preview_wait_for")
        check("wait clamps timeoutMs to 60000", a.get("condition") == "selector" and a.get("value") == "#out" and a.get("timeoutMs") == 60000, str(a))

        res = run(root, "wait", "url", "/dashboard", "--timeout", "0", fake=True)
        expect_exit(res, 0, "wait url --timeout 0 exits 0")
        a = last_tool(root, "preview_wait_for")
        check("wait unlimited sends timeoutMs 60000", a.get("condition") == "url" and a.get("value") == "/dashboard" and a.get("timeoutMs") == 60000, str(a))

        res = run(root, "wait", "network_idle", fake=True)
        expect_exit(res, 0, "wait network_idle exits 0")
        a = last_tool(root, "preview_wait_for")
        check("wait network_idle sends condition and timeoutMs without value", a.get("condition") == "network_idle" and "value" not in a and isinstance(a.get("timeoutMs"), int), str(a))

        res = run(root, "--json", "wait", "text", "ready", fake=True)
        expect_exit(res, 0, "wait --json exits 0")
        check("wait --json prints the reply data payload", json.loads(res.stdout) == {"value": True}, repr(res.stdout))

        before = len(tool_envs(root, "preview_wait_for"))
        res = run(root, "wait", "text", "never", "--timeout", "5000", fake=True)
        expect_exit(res, 4, "engine wait timeout before client deadline exits 4")
        check("engine timeout message reaches stderr", "Condition timed out" in res.stderr and "[timeout]" in res.stderr, res.stderr)
        check("engine wait timeout is retried once (read-only, budget allows)", len(tool_envs(root, "preview_wait_for")) == before + 2, str(len(tool_envs(root, "preview_wait_for")) - before))

        before = len(envelopes(root))
        res = run(root, "wait", fake=True)
        expect_exit(res, 2, "wait without condition exits 2")
        res = run(root, "wait", "visible", "#x", fake=True)
        expect_exit(res, 2, "wait unknown condition exits 2")
        check("unknown wait condition lists valid conditions", "selector" in res.stderr and "network_idle" in res.stderr, res.stderr)
        res = run(root, "wait", "text", fake=True)
        expect_exit(res, 2, "wait text without value exits 2")
        res = run(root, "wait", "network_idle", "extra", fake=True)
        expect_exit(res, 2, "wait network_idle with a value exits 2")
        check("rejected waits send no engine envelope", len(envelopes(root)) == before, str(len(envelopes(root)) - before))

        res = run(root, "kill", fake=True)
        expect_exit(res, 0, "fake kill exits 0")
    finally:
        kill_leftovers(root)


def scenario_real():
    print("\n== real dormer + HTTP loopback: eval, console/requests, screenshot, wait ==")
    www = pathlib.Path(tempfile.mkdtemp(prefix="bk06-www-", dir="/tmp"))
    ROOTS.append(www)
    (www / "dashboard").mkdir()
    (www / "dashboard" / "page.html").write_text(PAGE)
    (www / "data.json").write_text('{"ok": true}')
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0),
        functools.partial(QuietHandler, directory=str(www)),
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{port}"
    page = origin + "/dashboard/page.html"
    root = new_root("real")
    try:
        res = run(root, "open", page, timeout=40)
        expect_exit(res, 0, "real open fixture page exits 0")

        # ---- eval ----
        res = run(root, "eval", "document.title")
        expect_exit(res, 0, "eval document.title exits 0")
        check("eval document.title prints a JSON string", res.stdout == '"Inspect Fixture"\n', repr(res.stdout))
        check("eval output parses as JSON", json.loads(res.stdout) == "Inspect Fixture", repr(res.stdout))

        res = run(root, "eval", "1 + 1")
        expect_exit(res, 0, "eval 1 + 1 exits 0")
        check("eval prints a raw JSON number", res.stdout == "2\n", repr(res.stdout))

        res = run(root, "eval", "({a: 1, b: ['x', true, null]})")
        expect_exit(res, 0, "eval object exits 0")
        check("eval prints a raw JSON object", json.loads(res.stdout) == {"a": 1, "b": ["x", True, None]}, repr(res.stdout))

        res = run(root, "--json", "eval", "document.title")
        expect_exit(res, 0, "eval --json exits 0")
        check("eval --json prints the engine payload", json.loads(res.stdout) == {"value": "Inspect Fixture"}, repr(res.stdout))

        res = run(root, "eval", "document.body")
        expect_exit(res, 4, "eval returning a DOM node exits 4")
        check("eval DOM node error is javascript on stderr", "[javascript]" in res.stderr and "unsupported type" in res.stderr, res.stderr)
        check("eval error prints nothing to stdout", res.stdout == "", repr(res.stdout))

        res = run(root, "eval", "1 +")
        expect_exit(res, 4, "eval syntax error exits 4")
        check("eval syntax error is javascript on stderr", "[javascript]" in res.stderr and "SyntaxError" in res.stderr, res.stderr)

        # ---- wait: satisfied conditions ----
        t0 = time.time()
        res = run(root, "wait", "selector", "#out")
        expect_exit(res, 0, "wait selector #out exits 0")
        check("wait selector satisfied fast", time.time() - t0 < 2.0, f"{time.time() - t0:.2f}s")

        t0 = time.time()
        res = run(root, "wait", "text", "clicked:")
        elapsed = time.time() - t0
        expect_exit(res, 0, "wait text clicked: exits 0")
        check("wait text already satisfied returns under 1s", elapsed < 1.0, f"{elapsed:.3f}s")

        res = run(root, "wait", "url", "/dashboard")
        expect_exit(res, 0, "wait url /dashboard exits 0")

        res = run(root, "wait", "network_idle", "--timeout", "15000")
        expect_exit(res, 0, "wait network_idle exits 0")
        check("wait network_idle prints ok", res.stdout == "ok\n", repr(res.stdout))

        # ---- console / requests (non-destructive, then --clear) ----
        res = run(root, "console")
        expect_exit(res, 0, "console exits 0")
        console_full = res.stdout
        check("console includes log, warn and error entries from the page script",
              '[log] "page-log-ready"' in console_full and '[warn] "page-warn-entry"' in console_full and '[error] "page-error-entry"' in console_full,
              repr(console_full))
        check("console includes the fetch log once network is idle", '[log] "fetch-done:true"' in console_full, repr(console_full))
        res2 = run(root, "console")
        check("console is non-destructive by default", res2.returncode == 0 and res2.stdout == console_full, repr(res2.stdout))

        res = run(root, "console", "--clear")
        expect_exit(res, 0, "console --clear exits 0")
        check("console --clear prints the entries first", res.stdout == console_full, repr(res.stdout))
        res = run(root, "console")
        expect_exit(res, 0, "console after --clear exits 0")
        check("console buffer is empty after --clear", res.stdout == "", repr(res.stdout))

        res = run(root, "reload")
        expect_exit(res, 0, "reload exits 0")
        res = run(root, "wait", "network_idle", "--timeout", "15000")
        expect_exit(res, 0, "wait network_idle after reload exits 0")

        res = run(root, "--json", "console")
        expect_exit(res, 0, "console --json exits 0")
        try:
            payload = json.loads(res.stdout)
        except Exception:
            payload = None
        check(
            "console --json prints a JSON trace payload",
            isinstance(payload, dict) and any(e.get("text") == "page-log-ready" for e in payload.get("consoleEntries", [])),
            res.stdout[:200],
        )

        res = run(root, "requests")
        expect_exit(res, 0, "requests exits 0")
        req_full = res.stdout
        check("requests includes the navigation entry",
              page in req_full and "200" in req_full and "navigation" in req_full,
              repr(req_full))
        check("requests includes the fetched resource", "/data.json" in req_full and "fetch" in req_full, repr(req_full))
        res2 = run(root, "requests")
        check("requests is non-destructive by default", res2.returncode == 0 and res2.stdout == req_full, repr(res2.stdout))

        res = run(root, "requests", "--clear")
        expect_exit(res, 0, "requests --clear exits 0")
        check("requests --clear prints the entries first", res.stdout == req_full, repr(res.stdout))
        res = run(root, "requests")
        expect_exit(res, 0, "requests after --clear exits 0")
        check("network buffer is empty after --clear", res.stdout == "", repr(res.stdout))

        # ---- screenshot ----
        res = run(root, "screenshot")
        expect_exit(res, 0, "screenshot inline exits 0")
        check("screenshot without --filename prints inline screenshot", res.stdout == "inline screenshot\n", repr(res.stdout))

        shot = root / "shot.png"
        res = run(root, "screenshot", "--filename", str(shot))
        expect_exit(res, 0, "screenshot --filename exits 0")
        check("screenshot prints the written path", res.stdout.strip() == str(shot), repr(res.stdout))
        data = shot.read_bytes() if shot.exists() else b""
        check("screenshot wrote a PNG", len(data) > 100 and data.startswith(b"\x89PNG\r\n\x1a\n"), f"{len(data)} bytes")

        res = run(root, "screenshot", "--filename", str(shot))
        expect_exit(res, 2, "screenshot to an existing path exits 2")
        check("overwrite refusal mentions the path and overwrite", str(shot) in res.stderr and "overwrite" in res.stderr and "exists" in res.stderr, res.stderr)
        check("overwrite refusal leaves the PNG byte-identical", shot.read_bytes() == data)

        rel_cwd = pathlib.Path(tempfile.mkdtemp(prefix="bk06-rel-", dir="/tmp"))
        ROOTS.append(rel_cwd)
        real_cwd = os.path.realpath(str(rel_cwd))
        expected_rel = os.path.join(real_cwd, "relative.png")
        res = run(root, "screenshot", "--filename", "relative.png", cwd=str(rel_cwd))
        expect_exit(res, 0, "screenshot with relative --filename exits 0")
        check("relative screenshot prints the resolved absolute path", res.stdout.strip() == expected_rel, repr(res.stdout))
        rel_data = pathlib.Path(expected_rel).read_bytes() if os.path.exists(expected_rel) else b""
        check("relative screenshot wrote a PNG", rel_data.startswith(b"\x89PNG\r\n\x1a\n"), f"{len(rel_data)} bytes")

        # ---- wait: unsatisfied honors --timeout and exits 5 ----
        t0 = time.time()
        res = run(root, "wait", "text", "never-appears-xyz", "--timeout", "700")
        elapsed = time.time() - t0
        expect_exit(res, 5, "unsatisfied wait --timeout 700 exits 5")
        check("client deadline fires near --timeout without hanging", 0.5 <= elapsed < 3.0, f"{elapsed:.2f}s")
        check("client timeout is reported on stderr", "timeout" in res.stderr.lower() and res.stdout == "", f"stdout={res.stdout!r} stderr={res.stderr!r}")
        res = run(root, "status", timeout=10)
        expect_exit(res, 0, "daemon still answers after a client wait timeout")

        res = run(root, "kill")
        expect_exit(res, 0, "real kill exits 0")
    finally:
        kill_leftovers(root)
        server.shutdown()
        server.server_close()


def main():
    if not BKIT.exists():
        print(f"missing binary {BKIT}; run blood build bkit.main --release -o build/bkit")
        return 2
    try:
        scenario_fake()
        scenario_real()
    finally:
        for root in ROOTS:
            shutil.rmtree(root, ignore_errors=True)
    print(f"\n{PASSES} passed, {len(FAILURES)} failed")
    if FAILURES:
        print("failures:")
        for f in FAILURES:
            print(f"  - {f}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
