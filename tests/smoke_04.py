#!/usr/bin/env python3
"""Scoped smoke checks for ticket 04: navigation and tabs.

Runs the built binary `build/bkit` against the real `dormer` engine with a loopback HTTP
fixture (the engine rejects `data:` URLs). Covers goto/back/forward/reload/resize/status,
tab listing/creation/selection/closing, focus movement after close, `--tab` targeting,
per-tab ref generations, zero-tab behaviour and daemon survival.

Usage: python3 tests/smoke_04.py
Exit 0 only when every assertion passes.
"""

import contextlib
import functools
import http.server
import json
import os
import pathlib
import re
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

PAGE1 = """<!doctype html>
<html>
<head><meta charset="utf-8"><title>Page One</title></head>
<body>
  <h1>One</h1>
  <input aria-label="Search" type="text">
  <button id="go" onclick="document.getElementById('out').textContent='clicked'">Go</button>
  <p id="out"></p>
</body>
</html>
"""

PAGE2 = """<!doctype html>
<html>
<head><meta charset="utf-8"><title>Page Two</title></head>
<body>
  <h1>Two</h1>
  <button id="other" onclick="document.getElementById('out2').textContent='ok'">Other</button>
  <p id="out2"></p>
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
    root = pathlib.Path(tempfile.mkdtemp(prefix=f"bk04-{tag}-", dir="/tmp"))
    ROOTS.append(root)
    return root


def make_env(root):
    env = os.environ.copy()
    env["BKIT_STATE"] = str(root)
    env["BKIT_SESSION"] = "default"  # Explicit session; project defaults covered in agent.py (ADR-0021).
    return env


def run(root, *args, timeout=30):
    # ADR-0021 point 5: these legacy field assertions explicitly opt out of reports.
    if args and args[0] in {"open", "goto", "back", "go-back", "forward", "go-forward", "reload", "click"}:
        args = (*args, "--no-report")
    return subprocess.run(
        [str(BKIT), *args],
        capture_output=True,
        text=True,
        env=make_env(root),
        timeout=timeout,
    )


def status_fields(stdout):
    out = {}
    for line in stdout.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            value = value.strip()
            out[key.strip()] = json.JSONDecoder().raw_decode(value)[0] if value.startswith('"') else value
    return out


def viewport_of(fields):
    try:
        return json.loads(fields.get("viewport", "{}"))
    except Exception:
        return {}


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


def child_pids(parent_pid):
    try:
        out = subprocess.run(
            ["pgrep", "-P", str(parent_pid)],
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout
        return sorted(int(x) for x in out.split())
    except Exception:
        return []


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


class CountingHandler(http.server.SimpleHTTPRequestHandler):
    hits = {}

    def log_message(self, format, *args):
        pass

    def do_GET(self):
        key = self.path.split("?", 1)[0]
        CountingHandler.hits[key] = CountingHandler.hits.get(key, 0) + 1
        return super().do_GET()


def scenario_real():
    print("\n== real dormer + HTTP loopback: navigation, tabs, per-tab refs ==")
    www = pathlib.Path(tempfile.mkdtemp(prefix="bk04-www-", dir="/tmp"))
    ROOTS.append(www)
    (www / "page1.html").write_text(PAGE1)
    (www / "page2.html").write_text(PAGE2)
    CountingHandler.hits = {}
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0),
        functools.partial(CountingHandler, directory=str(www)),
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    one = base + "/page1.html"
    two = base + "/page2.html"
    root = new_root("real")
    try:
        # --- open + goto print full tab status ---
        res = run(root, "open", one)
        expect_exit(res, 0, "real open page1 exits 0")
        f = status_fields(res.stdout)
        check(
            "open prints url, title, viewport and tab",
            f.get("url") == one and f.get("title") == "Page One" and "viewport" in f and f.get("tab") == "default",
            res.stdout,
        )

        res = run(root, "goto", two)
        expect_exit(res, 0, "goto page2 exits 0")
        f = status_fields(res.stdout)
        check(
            "goto prints url, title, viewport and tab after navigation",
            f.get("url") == two and f.get("title") == "Page Two" and "viewport" in f and f.get("tab") == "default",
            res.stdout,
        )

        # --- back / forward / reload with aliases ---
        res = run(root, "back")
        expect_exit(res, 0, "back exits 0")
        check("back navigates to page1", status_fields(res.stdout).get("url") == one, res.stdout)

        res = run(root, "forward")
        expect_exit(res, 0, "forward exits 0")
        check("forward navigates to page2", status_fields(res.stdout).get("url") == two, res.stdout)

        res = run(root, "go-back")
        expect_exit(res, 0, "go-back alias exits 0")
        check("go-back alias behaves like back", status_fields(res.stdout).get("url") == one, res.stdout)

        res = run(root, "go-forward")
        expect_exit(res, 0, "go-forward alias exits 0")
        check("go-forward alias behaves like forward", status_fields(res.stdout).get("url") == two, res.stdout)

        before_hits = CountingHandler.hits.get("/page2.html", 0)
        res = run(root, "reload")
        expect_exit(res, 0, "reload exits 0")
        f = status_fields(res.stdout)
        check("reload keeps url and title", f.get("url") == two and f.get("title") == "Page Two", res.stdout)
        check(
            "reload re-fetches the page from the server",
            CountingHandler.hits.get("/page2.html", 0) > before_hits,
            f"{before_hits} -> {CountingHandler.hits.get('/page2.html', 0)}",
        )

        # --- resize and status ---
        res = run(root, "resize", "640", "480")
        expect_exit(res, 0, "resize 640 480 exits 0")
        # ADR-0021 point 1: resize replies with a report; viewport is verified via status.
        after_resize = run(root, "status")
        vp = viewport_of(status_fields(after_resize.stdout))
        check("resize changes the tab viewport", vp.get("width") == 640 and vp.get("height") == 480, after_resize.stdout)

        res = run(root, "status")
        expect_exit(res, 0, "status exits 0")
        f = status_fields(res.stdout)
        vp = viewport_of(f)
        check(
            "status prints url, title, viewport and active tab",
            f.get("url") == two
            and f.get("title") == "Page Two"
            and vp.get("width") == 640
            and vp.get("height") == 480
            and f.get("tab") == "default",
            res.stdout,
        )

        res = run(root, "resize", "wide", "480")
        expect_exit(res, 2, "resize with non-numeric width is usage exit 2")
        res = run(root, "resize", "640")
        expect_exit(res, 2, "resize with one argument is usage exit 2")
        res = run(root, "goto")
        expect_exit(res, 2, "goto without URL is usage exit 2")

        # --- tabs lists and marks the active tab ---
        res = run(root, "tabs")
        expect_exit(res, 0, "tabs exits 0")
        check("tabs marks the active tab", res.stdout.splitlines() == ["default (current)"], repr(res.stdout))

        # --- second open follows the same naming rule as tab-new (smallest free tN) ---
        res = run(root, "open", one)
        expect_exit(res, 0, "second open exits 0")
        f = status_fields(res.stdout)
        check(
            "second open names the new tab t1 and makes it active",
            f.get("tab") == "t1" and f.get("url") == one and f.get("title") == "Page One",
            res.stdout,
        )
        res = run(root, "tabs")
        check(
            "tabs shows default then t1 current",
            res.stdout.splitlines() == ["default", "t1 (current)"],
            repr(res.stdout),
        )

        # --- tab-new naming t1, t2, ... and status output ---
        res = run(root, "tab-new", one)
        expect_exit(res, 0, "tab-new URL exits 0")
        f = status_fields(run(root, "status").stdout)
        check(
            "tab-new names t2, activates it and prints its report",
            f.get("tab") == "t2" and f.get("url") == one and f.get("title") == "Page One" and "opened" in res.stdout and '"Page One"' in res.stdout,
            res.stdout,
        )
        res = run(root, "tabs")
        check(
            "tabs lists default, t1, t2 (current)",
            res.stdout.splitlines() == ["default", "t1", "t2 (current)"],
            repr(res.stdout),
        )

        res = run(root, "tab-new")
        expect_exit(res, 0, "tab-new without URL exits 0")
        f = status_fields(run(root, "status").stdout)
        check(
            "tab-new defaults to about:blank and names t3",
            f.get("tab") == "t3" and f.get("url") == "about:blank",
            res.stdout,
        )

        res = run(root, "tab-close", "t3")
        expect_exit(res, 0, "tab-close t3 exits 0")
        check("tab-close prints the closed tab id", "closed t3" in res.stdout, res.stdout)
        res = run(root, "status")
        check(
            "closing the last active tab focuses the previous tab t2",
            status_fields(res.stdout).get("tab") == "t2",
            res.stdout,
        )

        # --- tab-select switches active tab ---
        res = run(root, "tab-select", "default")
        expect_exit(res, 0, "tab-select default exits 0")
        f = status_fields(run(root, "status").stdout)
        check(
            "tab-select makes the requested tab active and reports it",
            f.get("tab") == "default" and f.get("url") == two and '"Page Two"' in res.stdout,
            res.stdout,
        )
        res = run(root, "tabs")
        check(
            "tab-select moves the active marker",
            res.stdout.splitlines() == ["default (current)", "t1", "t2"],
            repr(res.stdout),
        )

        res = run(root, "tab-select", "nope")
        expect_exit(res, 4, "tab-select unknown tab exits 4")
        check("tab-select unknown reports unknown_tab", "unknown_tab" in res.stderr and "nope" in res.stderr, res.stderr)
        res = run(root, "status")
        check("failed tab-select leaves the active tab unchanged", status_fields(res.stdout).get("tab") == "default", res.stdout)
        res = run(root, "tab-select")
        expect_exit(res, 2, "tab-select without ID is usage exit 2")

        # --- --tab targets one tab for one command without switching active ---
        res = run(root, "status", "--tab=t1")
        expect_exit(res, 0, "status --tab=t1 exits 0")
        check(
            "status --tab reports t1 and its url",
            status_fields(res.stdout).get("tab") == "t1" and status_fields(res.stdout).get("url") == one,
            res.stdout,
        )
        res = run(root, "goto", "--tab=t1", two)
        expect_exit(res, 0, "goto --tab=t1 exits 0")
        f = status_fields(res.stdout)
        check("goto --tab navigates t1", f.get("tab") == "t1" and f.get("url") == two, res.stdout)

        res = run(root, "status")
        check("--tab did not change the active tab", status_fields(res.stdout).get("tab") == "default", res.stdout)
        res = run(root, "status", "--tab=t1")
        check("--tab navigation persisted on t1", status_fields(res.stdout).get("url") == two, res.stdout)

        res = run(root, "status", "--tab=nope")
        expect_exit(res, 4, "unknown --tab exits 4")
        check("unknown --tab reports unknown_tab", "unknown_tab" in res.stderr and "nope" in res.stderr, res.stderr)
        res = run(root, "snapshot", "--tab=nope")
        expect_exit(res, 4, "snapshot --tab=nope exits 4")
        check("snapshot unknown --tab reports unknown_tab", "unknown_tab" in res.stderr, res.stderr)
        res = run(root, "status")
        check("unknown --tab leaves the active tab unchanged", status_fields(res.stdout).get("tab") == "default", res.stdout)

        # --- tab-close ID on a non-active tab keeps the active tab ---
        res = run(root, "tab-close", "t1")
        expect_exit(res, 0, "tab-close t1 exits 0")
        check("tab-close t1 prints closed t1", "closed t1" in res.stdout, res.stdout)
        res = run(root, "tabs")
        check(
            "closing a non-active tab keeps the active marker on default",
            res.stdout.splitlines() == ["default (current)", "t2"],
            repr(res.stdout),
        )
        res = run(root, "tab-close", "nope")
        expect_exit(res, 4, "tab-close unknown tab exits 4")
        check("tab-close unknown reports unknown_tab", "unknown_tab" in res.stderr, res.stderr)

        # --- tab-new reuses the smallest free number ---
        res = run(root, "open", one)
        expect_exit(res, 0, "open with default,t2 present exits 0")
        check("open names the new tab t1 (smallest free)", status_fields(res.stdout).get("tab") == "t1", res.stdout)

        # --- tab-close without ID closes the active tab and focuses previous ---
        res = run(root, "tab-close")
        expect_exit(res, 0, "tab-close without ID exits 0")
        check("tab-close without ID closes active t1", "closed t1" in res.stdout, res.stdout)
        res = run(root, "status")
        check("tab-close focuses the previous tab t2", status_fields(res.stdout).get("tab") == "t2", res.stdout)

        # --- close on a middle tab focuses the next tab in opening order ---
        res = run(root, "open", one)
        expect_exit(res, 0, "open t1 again exits 0")
        res = run(root, "tab-select", "t2")
        expect_exit(res, 0, "tab-select t2 exits 0")
        res = run(root, "close")
        expect_exit(res, 0, "close middle tab exits 0")
        check("close prints the closed active tab", "closed t2" in res.stdout, res.stdout)
        res = run(root, "status")
        check("close focuses the next tab in opening order (t1)", status_fields(res.stdout).get("tab") == "t1", res.stdout)

        # --- close last tab focuses previous, then zero tabs ---
        res = run(root, "close")
        expect_exit(res, 0, "close t1 exits 0")
        res = run(root, "status")
        check("close focuses the previous tab when closing the last", status_fields(res.stdout).get("tab") == "default", res.stdout)

        daemon_pid = read_pid(root)
        engine_before = child_pids(daemon_pid)
        res = run(root, "close")
        expect_exit(res, 0, "close default exits 0")
        check("daemon stays alive after closing the last tab", alive(daemon_pid) and sock_path(root).exists(), f"pid={daemon_pid}")

        res = run(root, "tabs")
        expect_exit(res, 0, "tabs with zero tabs exits 0")
        check("tabs with zero tabs prints nothing", res.stdout == "", repr(res.stdout))

        res = run(root, "status")
        expect_exit(res, 4, "status with zero tabs exits 4")
        check("status with zero tabs is no_tab with a clear message", "no_tab" in res.stderr and "no active tab" in res.stderr, res.stderr)

        res = run(root, "close")
        expect_exit(res, 4, "close with zero tabs exits 4")
        res = run(root, "goto", one)
        expect_exit(res, 4, "goto with zero tabs exits 4")

        # --- daemon survives zero tabs; tab-new needs no engine cold start ---
        res = run(root, "tab-new", one)
        expect_exit(res, 0, "tab-new after zero tabs succeeds")
        f = status_fields(run(root, "status").stdout)
        check("tab-new after zero tabs names t1 again", f.get("tab") == "t1" and f.get("url") == one and "opened" in res.stdout, res.stdout)
        check("same daemon PID after zero tabs", read_pid(root) == daemon_pid, f"{daemon_pid} -> {read_pid(root)}")
        engine_after = child_pids(daemon_pid)
        if engine_before:
            check("same engine child PID after zero tabs (no cold start)", engine_after == engine_before, f"{engine_before} -> {engine_after}")

        # --- open when t1 exists names default ---
        res = run(root, "open", one)
        expect_exit(res, 0, "open with t1 present exits 0")
        check("open picks default when it is free", status_fields(res.stdout).get("tab") == "default", res.stdout)
        res = run(root, "tab-close", "default")
        expect_exit(res, 0, "tab-close default exits 0")

        # ADR-0021 point 6: per-tab refs survive repeated snapshots.
        res = run(root, "tab-new", one)
        expect_exit(res, 0, "tab-new creates t2 exits 0")
        f = status_fields(run(root, "status").stdout)
        check("tab-new names t2 when t1 is open", f.get("tab") == "t2" and "opened" in res.stdout, res.stdout)

        res = run(root, "goto", "--tab=t1", one)
        expect_exit(res, 0, "goto --tab=t1 page1 exits 0")

        res = run(root, "snapshot", "--tab=t1")
        expect_exit(res, 0, "snapshot --tab=t1 exits 0")
        t1_lines = [line for line in res.stdout.splitlines() if line.startswith("e")]
        check("snapshot t1 prints refs for page elements", len(t1_lines) >= 2 and re.match(r"^e\d+ ", t1_lines[0]) is not None, repr(t1_lines))
        t1_old = t1_lines[0].split()[0] if t1_lines else "e1"

        res = run(root, "snapshot", "--tab=t2")
        expect_exit(res, 0, "snapshot --tab=t2 exits 0")
        t2_lines = [line for line in res.stdout.splitlines() if line.startswith("e")]
        check("snapshot t2 prints its own refs", len(t2_lines) >= 2 and re.match(r"^e\d+ ", t2_lines[0]) is not None, repr(t2_lines))
        t2_ref = t2_lines[0].split()[0] if t2_lines else "e1"

        res = run(root, "snapshot", "--tab=t1")
        expect_exit(res, 0, "second snapshot --tab=t1 exits 0")
        t1_lines2 = [line for line in res.stdout.splitlines() if line.startswith("e")]
        t1_new = t1_lines2[0].split()[0] if t1_lines2 else ""
        check("t1 re-snapshot preserves node ref", t1_new == t1_old and t1_new.startswith("e"), f"{t1_old} -> {t1_new}")

        res = run(root, "click", "--tab=t2", t2_ref)
        expect_exit(res, 0, "t2 ref stays valid after a t1 snapshot")
        res = run(root, "click", "--tab=t1", t1_old)
        expect_exit(res, 0, "older t1 ref remains valid after a t1 snapshot")
        check("stable t1 ref has no stale_ref error", "stale_ref" not in res.stderr, res.stderr)
        res = run(root, "click", "--tab=t1", t1_new)
        expect_exit(res, 0, "fresh t1 ref is valid")

        res = run(root, "status")
        check("--tab snapshots and clicks leave active tab on t2", status_fields(res.stdout).get("tab") == "t2", res.stdout)

        res = run(root, "kill")
        expect_exit(res, 0, "kill exits 0")
        check("daemon exits after kill", wait_until(lambda: not alive(daemon_pid), 2.0))
    finally:
        server.shutdown()
        server.server_close()
        kill_leftovers(root)


def main():
    if not BKIT.exists():
        print(f"FAIL bkit binary not found at {BKIT}; run: blood build bkit.main --release -o build/bkit")
        return 1
    try:
        scenario_real()
    finally:
        for root in ROOTS:
            kill_leftovers(root)
            shutil.rmtree(root, ignore_errors=True)
    print(f"\n{len(FAILURES)} failed, {PASSES} passed")
    if FAILURES:
        print("failed checks:")
        for name in FAILURES:
            print("  - " + name)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
