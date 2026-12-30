#!/usr/bin/env python3
"""Acceptance suite for bkit fase 1-3 (spec 0001).

Runs the built binary `build/bkit` (override with BKIT_BIN) at the CLI process boundary
with a temporary `BKIT_STATE`. Real-engine cases use an in-process HTTP loopback fixture
server (the engine rejects `data:` URLs); the fake-engine cases put a scripted `dormer` shim
first on PATH that answers both `dormer list` and `dormer session`.

Covers every mandatory case from ticket 07:
  - five-step flow open -> goto -> snapshot -> click e3 -> screenshot --filename,
    then eval proves `#out` changed;
  - type e2 + fill --submit change page state;
  - second snapshot makes e1 from the first generation stale_ref (exit 6, stderr says snapshot);
  - snapshot --raw valid JSON array and --json valid JSON object;
  - CSS-selector click without a snapshot;
  - wait text satisfied < 1s; unsatisfied wait honors --timeout (the deterministic
    exit 5 case runs against a fake engine that never answers, because a real engine
    `timeout` reply can land a few ms after its own timeoutMs and before the client's
    poll wakes -> exit 4 per ADR-0006; the real-engine case only asserts it does not hang);
  - command without a session exits 3; kill removes the daemon; list starts no daemon;
  - fake engine: out-of-order id demux, missing required tool -> exit 3 naming it,
    engine exit mid-command -> exit 3/4 without hanging, retry only read-only with
    envelope counts, engine `policy` error passthrough exit 4.

Usage: python3 tests/acceptance.py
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
import socket
import subprocess
import sys
import tempfile
import threading
import time

from engine_mode import MODE  # noqa: F401

ROOT = pathlib.Path(__file__).resolve().parent.parent
BKIT = pathlib.Path(os.environ.get("BKIT_BIN", ROOT / "build" / "bkit"))

FAKE_DORMER = r'''#!/usr/bin/env python3
import json, os, sys, time

WEB = [
    "preview_open", "preview_status", "preview_close", "preview_resize",
    "preview_navigate", "preview_evaluate", "preview_act", "preview_snapshot",
    "preview_capture", "preview_trace", "preview_wait_for", "preview_back",
    "preview_forward", "preview_reload", "preview_cookies", "preview_events",
    "preview_handoff", "preview_send", "preview_receive", "preview_set_cookies", "scene_query",
]
MEDIA = ["media_probe", "film_frames", "media_transcode", "image_thumbnails"]

MODE_FILE = os.environ.get("FAKE_MODE_FILE", "")
LOG = os.environ.get("FAKE_LOG", "")


def read_mode():
    if not MODE_FILE:
        return "normal"
    try:
        with open(MODE_FILE) as f:
            return f.read().strip() or "normal"
    except OSError:
        return "normal"


def log_envelope(env):
    if LOG:
        try:
            with open(LOG, "a") as f:
                f.write(json.dumps({
                    "id": env.get("id"),
                    "name": env.get("name"),
                    "arguments": env.get("arguments") or {},
                }) + "\n")
        except OSError:
            pass


def handle(name, args, tabs):
    if name == "preview_open":
        tab = args.get("tabId") or "default"
        w = args.get("width") or 1024
        h = args.get("height") or 768
        url = args.get("url") or "about:blank"
        if tab in tabs:
            return {"error": "Tab already open: " + tab, "code": "operation_failed"}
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
    if name == "preview_profiles":
        return {"removed": args.get("remove"), "profiles": []}
    if name == "preview_close":
        tab = args.get("tabId")
        tabs.pop(tab, None)
        return {"closed": tab}
    if name == "preview_act":
        return {
            "dispatched": True,
            "action": args.get("action"),
            "locator": args.get("locator"),
            "tabId": args.get("tabId"),
        }
    if name == "scene_query":
        return {"nodes": [], "truncated": False, "total": 0, "sceneId": "fake-scene"}
    if name == "preview_snapshot":
        tab = args.get("tabId") or "default"
        if tab not in tabs:
            return {"error": "Unknown tab", "code": "unknown_tab"}
        return {
            "tabId": tab, "url": tabs[tab]["url"], "title": "Fake Page",
            "visibleText": "", "dom": "<html><body></body></html>",
            "consoleEntries": [], "networkEntries": [], "interactiveElements": [],
        }
    return {"error": "Unknown tool: " + str(name), "code": "invalid_arguments"}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "list":
        missing = set(x for x in os.environ.get("FAKE_MISSING_TOOL", "").split(",") if x)
        tools = []
        for n in WEB:
            if n not in missing:
                tools.append({"_meta": {"version": 2, "capability": "web"}, "name": n})
        for n in MEDIA:
            tools.append({"_meta": {"version": 2, "capability": "media"}, "name": n})
        sys.stdout.write(json.dumps(tools) + "\n")
        sys.stdout.flush()
        return
    if len(sys.argv) <= 1 or sys.argv[1] != "session":
        sys.stderr.write("fake dormer: only `list` and `session` are supported\n")
        sys.exit(2)
    tabs = {}
    counts = {}
    last_mode = None
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            env = json.loads(raw)
        except Exception:
            continue
        log_envelope(env)
        rid = env.get("id")
        name = env.get("name")
        args = env.get("arguments") or {}
        mode = read_mode()
        if mode != last_mode:
            last_mode = mode
            counts = {}
        counts[name] = counts.get(name, 0) + 1
        if mode == "engine_death":
            os._exit(0)

        def send(result, id_value=None):
            out = {"v": 2, "id": rid if id_value is None else id_value, "result": result}
            sys.stdout.write(json.dumps(out) + "\n")
            sys.stdout.flush()

        if mode == "out_of_order":
            # The wrong id arrives first with a bogus payload; the client must demux by id.
            send({
                "handoff": False, "visible": False, "title": "WRONG", "tabId": "bogus",
                "loading": False, "offscreen": False,
                "viewport": {"width": 1, "height": 1}, "url": "http://wrong/",
            }, rid + 500)
        if mode == "error_policy" and name == "preview_status":
            send({"error": "Blocked by policy", "code": "policy"})
            continue
        if mode == "timeout_once_status" and name == "preview_status" and counts[name] == 1:
            send({"error": "Operation timed out", "code": "timeout"})
            continue
        if mode == "timeout_always_status" and name == "preview_status":
            send({"error": "Operation timed out", "code": "timeout"})
            continue
        if mode == "timeout_act" and name == "preview_act":
            send({"error": "Operation timed out", "code": "timeout"})
            continue
        if mode == "wait_hang" and name == "preview_wait_for":
            # Stay silent past the client deadline so only the CLI deadline can fire.
            time.sleep(1.5)
            send({"error": "Operation timed out", "code": "timeout"})
            continue
        send(handle(name, args, tabs))


if __name__ == "__main__":
    main()
'''

PAGE1 = """<!doctype html>
<html>
<head><meta charset="utf-8"><title>Page One</title></head>
<body>
  <a id="about" href="/page2.html" aria-label="About">About</a>
  <input id="name" aria-label="Name" type="text"
    oninput="document.getElementById('out').textContent='typed:' + this.value"
    onkeydown="if (event.key === 'Enter') { document.getElementById('out').textContent='submitted:' + this.value; }">
  <button id="go" aria-label="Go"
    onclick="document.getElementById('out').textContent='clicked'">Go</button>
  <select id="pick" aria-label="Pick"
    onchange="document.getElementById('out').textContent='selected:' + this.value">
    <option value="a">Alpha</option>
    <option value="b">Beta</option>
  </select>
  <button id="off" aria-label="Disabled" disabled>Disabled</button>
  <button id="css" aria-label="CSS"
    onclick="document.getElementById('out').textContent='css-clicked'">CSS</button>
  <p id="out">idle</p>
</body>
</html>
"""

PAGE2 = """<!doctype html>
<html>
<head><meta charset="utf-8"><title>Page Two</title></head>
<body>
  <h1>Two</h1>
  <p id="two">second page</p>
</body>
</html>
"""

WAIT_PAGE = """<!doctype html>
<html>
<head><meta charset="utf-8"><title>Wait Fixture</title></head>
<body>
  <p id="instant">instant-ready</p>
  <p id="late">pending</p>
  <script>
    setTimeout(function () {
      document.getElementById('late').textContent = 'late-ready';
    }, 300);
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
    root = pathlib.Path(tempfile.mkdtemp(prefix=f"bk07-{tag}-", dir="/tmp"))
    ROOTS.append(root)
    return root


def sock_path(root):
    return root / "sessions" / "default" / "sock"


def pid_path(root):
    return root / "sessions" / "default" / "pid"


def read_pid(root):
    try:
        return int(pid_path(root).read_text().strip())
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


def kill_leftovers(root):
    pid = read_pid(root)
    if alive(pid):
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGTERM)
        wait_until(lambda: not alive(pid), 2.0)
        if alive(pid):
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGKILL)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


FAKE_HOME = pathlib.Path(tempfile.mkdtemp(prefix="bk07-fakebin-", dir="/tmp"))
ROOTS.append(FAKE_HOME)
FAKEBIN = FAKE_HOME / "bin"
FAKEBIN.mkdir()
(_FAKE := FAKEBIN / "dormer").write_text(FAKE_DORMER)
os.chmod(_FAKE, 0o700)


def make_env(root, fake=False, overrides=None):
    env = os.environ.copy()
    for key in ("BKIT_SESSION", "FAKE_LOG", "FAKE_MODE_FILE", "FAKE_MISSING_TOOL"):
        env.pop(key, None)
    env["BKIT_STATE"] = str(root)
    env["BKIT_SESSION"] = "default"  # Explicit session; project defaults covered in agent.py (ADR-0021).
    if fake:
        env["PATH"] = str(FAKEBIN) + os.pathsep + env.get("PATH", "")
        env["FAKE_LOG"] = str(root / "fake.log")
        env["FAKE_MODE_FILE"] = str(root / "mode.txt")
    if overrides:
        env.update(overrides)
    return env


def run(root, *args, fake=False, timeout=40, overrides=None, cwd=None):
    # ADR-0021 point 5: field-level legacy assertions opt out; agent.py proves reports.
    if args and args[0] in {"open", "goto", "back", "forward", "reload", "click", "fill", "type", "select", "press", "scroll", "upload"}:
        args = (*args, "--no-report")
    argv = [str(BKIT), *args]
    try:
        return subprocess.run(
            argv,
            capture_output=True,
            text=True,
            env=make_env(root, fake=fake, overrides=overrides),
            timeout=timeout,
            cwd=cwd,
        )
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(argv, 124, "", f"TIMEOUT after {timeout}s")


def set_mode(root, mode):
    (root / "mode.txt").write_text(mode)


def envelopes(root):
    p = root / "fake.log"
    if not p.exists():
        return []
    out = []
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        with contextlib.suppress(json.JSONDecodeError):
            out.append(json.loads(line))
    return out


def count_tool(root, tool):
    return sum(1 for e in envelopes(root) if e.get("name") == tool)


def scenario_no_session():
    print("\n== no session ==")
    root = new_root("nosession")
    try:
        res = run(root, "status")
        expect_exit(res, 3, "command without a session exits 3")
        check("no-session stderr carries no_session and tells to run `bkit open`",
              "no_session" in res.stderr and "bkit open" in res.stderr, res.stderr)
        check("no-session status starts no daemon", not sock_path(root).exists() and not alive(read_pid(root)))

        res = run(root, "snapshot")
        expect_exit(res, 3, "snapshot without a session exits 3")
        check("no-session snapshot stderr carries no_session", "no_session" in res.stderr, res.stderr)
    finally:
        kill_leftovers(root)


def scenario_real(origin):
    print("\n== real dormer + HTTP loopback: five-step flow, refs, wait, lifecycle ==")
    page1 = origin + "/page1.html"
    page2 = origin + "/page2.html"
    wait_page = origin + "/wait.html"
    root = new_root("real-main")
    try:
        # --- five-step flow: open -> goto -> snapshot -> click e3 -> screenshot --filename ---
        res = run(root, "open")
        expect_exit(res, 0, "open without URL exits 0")
        check("open defaults to about:blank on tab default",
              'url: "about:blank"' in res.stdout and "tab: default" in res.stdout, res.stdout)

        res = run(root, "goto", page1)
        expect_exit(res, 0, "goto fixture page exits 0")
        check("goto reports the fixture URL", "url: " + json.dumps(page1) in res.stdout, res.stdout)

        res = run(root, "snapshot", "--interactive")
        expect_exit(res, 0, "snapshot exits 0")
        lines = res.stdout.splitlines()
        check("snapshot prints e1..e6 in order with the disabled marker",
              lines == [
                  'e1 link "About"',
                  'e2 textbox "Name"',
                  'e3 button "Go"',
                  'e4 combobox "Pick" [filled]',
                  'e5 button "Disabled" [disabled]',
                  'e6 button "CSS"',
              ],
              repr(lines))

        res = run(root, "click", "e3")
        expect_exit(res, 0, "click e3 exits 0")

        shot = root / "main.png"
        res = run(root, "screenshot", "--filename", str(shot))
        expect_exit(res, 0, "screenshot --filename exits 0")
        check("screenshot prints the written path", res.stdout.strip() == str(shot), repr(res.stdout))
        png = shot.read_bytes() if shot.exists() else b""
        check("screenshot wrote a PNG file", len(png) > 100 and png.startswith(b"\x89PNG\r\n\x1a\n"), f"{len(png)} bytes")

        res = run(root, "eval", "document.getElementById('out').textContent")
        expect_exit(res, 0, "eval after click exits 0")
        check("click e3 changed #out to clicked (the click landed)",
              json.loads(res.stdout) == "clicked", repr(res.stdout))

        # --- type e2 + fill --submit change page state ---
        res = run(root, "type", "e2", "hello")
        expect_exit(res, 0, "type e2 hello exits 0")
        res = run(root, "eval", "document.getElementById('out').textContent")
        check("type e2 changed page state to typed:hello",
              res.returncode == 0 and json.loads(res.stdout) == "typed:hello", repr(res.stdout))

        res = run(root, "fill", "e2", "final", "--submit")
        expect_exit(res, 0, "fill e2 final --submit exits 0")
        res = run(root, "eval", "document.getElementById('out').textContent")
        check("fill --submit changed page state to submitted:final",
              res.returncode == 0 and json.loads(res.stdout) == "submitted:final", repr(res.stdout))
        res = run(root, "eval", "document.getElementById('name').value")
        check("fill left the input value at final",
              res.returncode == 0 and json.loads(res.stdout) == "final", repr(res.stdout))

        # --- wait text satisfied under 1s; unsatisfied wait honors --timeout ---
        t0 = time.monotonic()
        res = run(root, "wait", "text", "submitted:final")
        elapsed = time.monotonic() - t0
        expect_exit(res, 0, "wait text already satisfied exits 0")
        check("satisfied wait text returns under 1s", elapsed < 1.0, f"{elapsed:.3f}s")
        check("wait prints ok", res.stdout == "ok\n", repr(res.stdout))

        t0 = time.monotonic()
        res = run(root, "wait", "text", "never-appears-xyz", "--timeout", "700", timeout=15)
        elapsed = time.monotonic() - t0
        check("real unsatisfied wait exits 4 (engine timeout) or 5 (client timeout)",
              res.returncode in (4, 5), f"exit {res.returncode}; stderr={res.stderr!r}")
        check("real unsatisfied wait honors --timeout without hanging", 0.5 <= elapsed < 3.0, f"{elapsed:.2f}s")
        check("real wait timeout is reported on stderr",
              "timeout" in res.stderr.lower() and res.stdout == "", f"stdout={res.stdout!r} stderr={res.stderr!r}")
        res = run(root, "status")
        expect_exit(res, 0, "daemon still answers after the wait timeout")

        # ADR-0021 point 6: a repeated snapshot preserves refs on the same document.
        res = run(root, "snapshot")
        expect_exit(res, 0, "second snapshot exits 0")
        res = run(root, "hover", "e1")
        expect_exit(res, 0, "e1 remains valid after the second snapshot")
        check("stable ref does not report stale_ref", "stale_ref" not in res.stderr, res.stderr)

        # --- snapshot --raw array and --json object ---
        res = run(root, "snapshot", "--raw")
        expect_exit(res, 0, "snapshot --raw exits 0")
        try:
            raw = json.loads(res.stdout)
        except Exception:
            raw = None
        check("snapshot --raw is a valid scene nodes array including text",
              isinstance(raw, list) and len(raw) >= 7, repr(res.stdout[:160]))
        check("snapshot --raw items carry role and name",
              isinstance(raw, list) and any(row.get("role") == "link" and row.get("name") == "About" for row in raw),
              repr(raw[:1] if isinstance(raw, list) else raw))

        res = run(root, "snapshot", "--json")
        expect_exit(res, 0, "snapshot --json exits 0")
        try:
            payload = json.loads(res.stdout)
        except Exception:
            payload = None
        check("snapshot --json is a valid JSON object", isinstance(payload, dict), repr(res.stdout[:160]))
        check("snapshot --json carries the full scene_query payload",
              isinstance(payload, dict)
              and isinstance(payload.get("nodes"), list)
              and len(payload["nodes"]) >= 7
              and "truncated" in payload,
              repr(list(payload.keys()) if isinstance(payload, dict) else payload))

        # --- wait-trigger page ---
        res = run(root, "goto", wait_page)
        expect_exit(res, 0, "goto wait-trigger page exits 0")
        t0 = time.monotonic()
        res = run(root, "wait", "text", "late-ready", "--timeout", "5000")
        elapsed = time.monotonic() - t0
        expect_exit(res, 0, "wait on the wait-trigger page exits 0")
        check("wait on the wait-trigger page completes promptly", elapsed < 2.5, f"{elapsed:.2f}s")

        # --- kill removes the daemon; list does not start it ---
        pid = read_pid(root)
        check("daemon pid is alive before kill", alive(pid), f"pid={pid}")
        res = run(root, "kill")
        expect_exit(res, 0, "kill exits 0")
        check("kill prints stopped", "stopped" in res.stdout, repr(res.stdout))
        check("kill removes the daemon process", wait_until(lambda: not alive(pid), 2.0), f"pid={pid}")
        check("kill removes the socket", wait_until(lambda: not sock_path(root).exists(), 2.0))
        check("kill removes the pid file", wait_until(lambda: not pid_path(root).exists(), 2.0))

        res = run(root, "list")
        expect_exit(res, 0, "list exits 0")
        check("list shows the session directory", "default" in res.stdout, repr(res.stdout))
        check("list does not start a daemon",
              not sock_path(root).exists() and not pid_path(root).exists() and not alive(pid))
    finally:
        kill_leftovers(root)

    print("\n== real dormer + HTTP loopback: CSS selector click, back/forward ==")
    root2 = new_root("real-nav")
    try:
        res = run(root2, "open", page1)
        expect_exit(res, 0, "open page1 exits 0")

        res = run(root2, "click", "#css")
        expect_exit(res, 0, "click CSS selector without any snapshot exits 0")
        res = run(root2, "eval", "document.getElementById('out').textContent")
        check("CSS-selector click changed #out to css-clicked without a snapshot",
              res.returncode == 0 and json.loads(res.stdout) == "css-clicked", repr(res.stdout))

        res = run(root2, "goto", page2)
        expect_exit(res, 0, "goto page2 exits 0")
        res = run(root2, "eval", "document.title")
        check("page two is loaded", res.returncode == 0 and json.loads(res.stdout) == "Page Two", repr(res.stdout))

        res = run(root2, "back")
        expect_exit(res, 0, "back exits 0")
        res = run(root2, "eval", "document.title")
        check("back returns to page one", res.returncode == 0 and json.loads(res.stdout) == "Page One", repr(res.stdout))

        res = run(root2, "forward")
        expect_exit(res, 0, "forward exits 0")
        res = run(root2, "eval", "document.title")
        check("forward returns to page two", res.returncode == 0 and json.loads(res.stdout) == "Page Two", repr(res.stdout))

        res = run(root2, "kill")
        expect_exit(res, 0, "navigation session kill exits 0")
    finally:
        kill_leftovers(root2)


def scenario_fake():
    print("\n== fake dormer shim: out-of-order demux, probe, retry, policy, engine death ==")
    root = new_root("fake")
    try:
        set_mode(root, "normal")
        res = run(root, "open", "http://fake.test/page", fake=True, timeout=20)
        expect_exit(res, 0, "fake open exits 0")
        check("fake open prints tab default", "tab: default" in res.stdout, repr(res.stdout))

        # --- out-of-order id demux ---
        set_mode(root, "out_of_order")
        res = run(root, "status", fake=True, timeout=20)
        expect_exit(res, 0, "out-of-order status exits 0")
        check("out-of-order status demuxes by id (real reply wins)",
              'url: "http://fake.test/page"' in res.stdout and "tab: default" in res.stdout
              and "bogus" not in res.stdout and "WRONG" not in res.stdout, repr(res.stdout))

        res = run(root, "open", "http://fake.test/two", fake=True, timeout=20)
        expect_exit(res, 0, "out-of-order open exits 0")
        check("out-of-order open picks the matching id reply",
              "tab: t1" in res.stdout and 'url: "http://fake.test/two"' in res.stdout
              and "bogus" not in res.stdout and "WRONG" not in res.stdout, repr(res.stdout))
        set_mode(root, "normal")

        # --- unsatisfied wait hits the CLI deadline -> exit 5 (deterministic with a silent engine) ---
        set_mode(root, "wait_hang")
        t0 = time.monotonic()
        res = run(root, "wait", "text", "never-appears-xyz", "--timeout", "700", fake=True, timeout=15)
        elapsed = time.monotonic() - t0
        expect_exit(res, 5, "unsatisfied wait --timeout 700 exits 5 on the client deadline")
        check("unsatisfied wait honors --timeout without hanging", 0.5 <= elapsed < 3.0, f"{elapsed:.2f}s")
        check("client wait timeout is reported on stderr",
              "timeout" in res.stderr.lower() and res.stdout == "", f"stdout={res.stdout!r} stderr={res.stderr!r}")
        set_mode(root, "normal")
        res = run(root, "status", fake=True, timeout=10)
        expect_exit(res, 0, "daemon still answers after the blocked wait timeout")

        # --- retry only read-only, counted by envelopes ---
        set_mode(root, "timeout_once_status")
        before = count_tool(root, "preview_status")
        res = run(root, "status", fake=True, timeout=20)
        expect_exit(res, 0, "read-only status retries an engine timeout once and succeeds")
        check("read-only retry sends exactly 2 preview_status envelopes",
              count_tool(root, "preview_status") == before + 2,
              f"{before} -> {count_tool(root, 'preview_status')}")

        set_mode(root, "timeout_always_status")
        before = count_tool(root, "preview_status")
        res = run(root, "status", fake=True, timeout=20)
        expect_exit(res, 4, "engine timeout after one retry exits 4")
        check("read-only retry caps at one retry (2 envelopes)",
              count_tool(root, "preview_status") == before + 2,
              f"{before} -> {count_tool(root, 'preview_status')}")
        check("engine timeout code is passed through", "timeout" in res.stderr, res.stderr)

        set_mode(root, "timeout_act")
        before = count_tool(root, "preview_act")
        res = run(root, "click", "#x", fake=True, timeout=20)
        expect_exit(res, 4, "action timeout exits 4")
        check("actions are never retried (1 preview_act envelope)",
              count_tool(root, "preview_act") == before + 1,
              f"{before} -> {count_tool(root, 'preview_act')}")
        check("action timeout error reaches stderr", "timeout" in res.stderr, res.stderr)

        # --- engine policy error passthrough ---
        set_mode(root, "error_policy")
        res = run(root, "status", fake=True, timeout=20)
        expect_exit(res, 4, "engine policy error exits 4")
        check("policy error code and message pass through",
              "policy" in res.stderr and "Blocked by policy" in res.stderr, res.stderr)
        check("policy error prints nothing to stdout", res.stdout == "", repr(res.stdout))
        set_mode(root, "normal")

        # --- engine exit mid-command ---
        pid = read_pid(root)
        set_mode(root, "engine_death")
        t0 = time.monotonic()
        res = run(root, "status", fake=True, timeout=15)
        elapsed = time.monotonic() - t0
        check("engine exit mid-command exits 3 or 4",
              res.returncode in (3, 4), f"exit {res.returncode}; stderr={res.stderr!r}")
        check("engine exit does not hang", elapsed < 5.0, f"{elapsed:.2f}s")
        check("engine exit reports an engine error", "engine" in res.stderr.lower(), res.stderr)
        check("daemon exits after engine death",
              wait_until(lambda: not alive(pid) and not sock_path(root).exists(), 2.0), f"pid={pid}")
    finally:
        kill_leftovers(root)

    print("\n== daemon survives a client that connects and never writes ==")
    root3 = new_root("wedged")
    try:
        set_mode(root3, "normal")
        res = run(root3, "open", "about:blank", fake=True, timeout=20)
        expect_exit(res, 0, "open before the wedged client exits 0")
        hung = socket.socket(socket.AF_UNIX)
        hung.connect(str(sock_path(root3)))
        try:
            res = run(root3, "status", fake=True, timeout=20)
            expect_exit(res, 0, "status answers while a client holds the socket open")
        finally:
            hung.close()
        res = run(root3, "kill", fake=True, timeout=20)
        expect_exit(res, 0, "kill still works after a wedged client")
    finally:
        kill_leftovers(root3)

    print("\n== fake dormer shim: missing required tool at probe ==")
    root2 = new_root("fake-probe")
    try:
        set_mode(root2, "normal")
        res = run(
            root2, "open", "about:blank", fake=True, timeout=20,
            overrides={"FAKE_MISSING_TOOL": "preview_wait_for,preview_act"},
        )
        expect_exit(res, 3, "open with missing required tools exits 3")
        check("probe failure names the missing tools",
              "preview_wait_for" in res.stderr and "preview_act" in res.stderr, res.stderr)
        check("probe failure carries engine_unavailable", "engine_unavailable" in res.stderr, res.stderr)
        check("probe failure leaves no daemon or socket",
              not sock_path(root2).exists() and not alive(read_pid(root2)))
        check("probe failure sends no session envelope", len(envelopes(root2)) == 0, str(envelopes(root2)))
    finally:
        kill_leftovers(root2)


def main():
    if not BKIT.exists():
        print(f"FAIL bkit binary not found at {BKIT}; run: blood build bkit.main --release -o build/bkit")
        return 1
    www = pathlib.Path(tempfile.mkdtemp(prefix="bk07-www-", dir="/tmp"))
    ROOTS.append(www)
    (www / "page1.html").write_text(PAGE1)
    (www / "page2.html").write_text(PAGE2)
    (www / "wait.html").write_text(WAIT_PAGE)
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0),
        functools.partial(QuietHandler, directory=str(www)),
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{port}"
    try:
        scenario_no_session()
        scenario_real(origin)
        scenario_fake()
    finally:
        server.shutdown()
        server.server_close()
        for root in ROOTS:
            kill_leftovers(root)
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
