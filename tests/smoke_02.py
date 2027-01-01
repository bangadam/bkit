#!/usr/bin/env python3
"""Scoped smoke checks for ticket 02: daemon, engine client, lifecycle.

Runs the built binary `build/bkit` (override with `BKIT_BIN`) with `BKIT_STATE` in short
temp directories. The real `dormer` covers the lifecycle; a fake `dormer` shim on PATH covers
probe, timeout clamp, local timeout, out-of-order demux, engine errors, retry rules,
engine death, concurrency, stale sockets, idle exit, kill fallback and wire v1 checks.

Usage: python3 tests/smoke_02.py
Exit 0 only when every assertion passes.
"""

import json
import os
import pathlib
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time

from engine_mode import MODE  # noqa: F401

ROOT = pathlib.Path(__file__).resolve().parent.parent
BKIT = pathlib.Path(os.environ.get("BKIT_BIN", ROOT / "build" / "bkit"))

FAKE_DORMER = r'''#!/usr/bin/env python3
import json, os, select, sys, time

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
ENGINE_PID = os.environ.get("FAKE_ENGINE_PID", "")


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


PENDING = []


def sleep_interruptible(seconds):
    end = time.time() + seconds
    while time.time() < end:
        r, _, _ = select.select([sys.stdin], [], [], 0.05)
        if r:
            data = sys.stdin.readline()
            if data == "":
                sys.exit(0)
            # The daemon is threaded: requests and v2 cancel lines may arrive while
            # this handler is slow. Preserve them for the main loop instead of dropping them.
            PENDING.append(data)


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
            "handoff": False, "visible": False, "title": "", "tabId": tab,
            "loading": False, "offscreen": False,
            "viewport": {"width": w, "height": h}, "url": url,
        }
    if name == "preview_status":
        tab = args.get("tabId")
        if tab not in tabs:
            return {"error": "Unknown tab", "code": "unknown_tab"}
        t = tabs[tab]
        return {
            "handoff": False, "visible": False, "title": "", "tabId": tab,
            "loading": False, "offscreen": False,
            "viewport": {"width": t["width"], "height": t["height"]}, "url": t["url"],
        }
    if name == "preview_profiles":
        # ADR-0014 stale-daemon recovery removes its previous profile before open.
        return {"removed": args.get("remove"), "profiles": []}
    if name == "preview_close":
        tab = args.get("tabId")
        if tab not in tabs:
            return {"error": "Unknown tab", "code": "unknown_tab"}
        del tabs[tab]
        return {"closed": tab}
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
    if ENGINE_PID:
        try:
            with open(ENGINE_PID, "w") as f:
                f.write(str(os.getpid()))
        except OSError:
            pass
    tabs = {}
    counts = {}
    last_mode = None
    while True:
        raw = PENDING.pop(0) if PENDING else sys.stdin.readline()
        if raw == "":
            break
        raw = raw.strip()
        if not raw:
            continue
        try:
            env = json.loads(raw)
        except Exception:
            continue
        if "cancel" in env and "name" not in env:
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

        if mode == "hang" and name == "preview_status":
            sleep_interruptible(10.0)
        if mode == "slow_status" and name == "preview_status":
            sleep_interruptible(0.8)
        if mode == "timeout_always" and name == "preview_status":
            sleep_interruptible(0.05)
            send({"error": "Operation timed out", "code": "timeout"})
            continue
        if mode == "timeout_once" and name == "preview_status" and counts[name] == 1:
            send({"error": "Operation timed out", "code": "timeout"})
            continue
        if mode == "timeout_once_slow_ok" and name == "preview_status" and counts[name] == 1:
            sleep_interruptible(0.25)
            send({"error": "Operation timed out", "code": "timeout"})
            continue
        if mode == "timeout_once_slow_stop" and name == "preview_status" and counts[name] == 1:
            sleep_interruptible(0.45)
            send({"error": "Operation timed out", "code": "timeout"})
            continue
        if mode == "timeout_open_once" and name == "preview_open" and counts[name] == 1:
            send({"error": "Operation timed out", "code": "timeout"})
            continue
        if mode.startswith("error_") and name in ("preview_status", "preview_close"):
            code = mode[len("error_"):]
            msgs = {
                "policy": "Blocked by policy",
                "javascript": "Script exploded",
                "unknown_tab": "Unknown tab: nope",
            }
            send({"error": msgs.get(code, "fake error"), "code": code})
            continue
        if mode == "out_of_order":
            send({
                "handoff": False, "visible": False, "title": "WRONG", "tabId": "bogus",
                "loading": False, "offscreen": False,
                "viewport": {"width": 1, "height": 1}, "url": "about:blank",
            }, rid + 500)
        send(handle(name, args, tabs))


if __name__ == "__main__":
    main()
'''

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
    root = pathlib.Path(tempfile.mkdtemp(prefix=f"bk02-{tag}-", dir="/tmp"))
    ROOTS.append(root)
    return root


FAKE_HOME = pathlib.Path(tempfile.mkdtemp(prefix="bk02-fake-", dir="/tmp"))
FAKEBIN = FAKE_HOME / "bin"
FAKEBIN.mkdir()
_FAKE = FAKEBIN / "dormer"
_FAKE.write_text(FAKE_DORMER)
os.chmod(_FAKE, 0o755)


def make_env(root, fake=True, overrides=None):
    env = os.environ.copy()
    for key in ("BKIT_SESSION", "BKIT_IDLE_MS", "FAKE_MISSING_TOOL", "FAKE_MODE_FILE", "FAKE_LOG", "FAKE_ENGINE_PID"):
        env.pop(key, None)
    env["BKIT_STATE"] = str(root)
    env["BKIT_SESSION"] = "default"  # Explicit session; project defaults covered in agent.py (ADR-0021).
    if fake:
        env["PATH"] = f"{FAKEBIN}:{env.get('PATH', '')}"
        env["FAKE_MODE_FILE"] = str(root / "mode.txt")
        env["FAKE_LOG"] = str(root / "fake.log")
        env["FAKE_ENGINE_PID"] = str(root / "engine.pid")
    if overrides:
        env.update(overrides)
    return env


def run(root, *args, fake=True, timeout=30, overrides=None):
    return subprocess.run(
        [str(BKIT), *args],
        env=make_env(root, fake, overrides),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def popen(root, *args, fake=True, overrides=None):
    return subprocess.Popen(
        [str(BKIT), *args],
        env=make_env(root, fake, overrides),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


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
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out


def count_tool(root, tool):
    return sum(1 for e in envelopes(root) if e.get("name") == tool)


def sock_path(root):
    return root / "sessions" / "default" / "sock"


def pid_path(root):
    return root / "sessions" / "default" / "pid"


def read_pid(root):
    p = pid_path(root)
    try:
        return int(p.read_text().strip())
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


def pgrep_count(pattern):
    r = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True)
    if r.returncode != 0:
        return 0
    return len([ln for ln in r.stdout.splitlines() if ln.strip()])


def wait_until(cond, timeout=3.0, interval=0.05):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(interval)
    return cond()


def raw_exchange(path, obj):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(5)
    try:
        s.connect(str(path))
        s.sendall((json.dumps(obj) + "\n").encode())
        buf = b""
        while b"\n" not in buf:
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
    except OSError as exc:
        return {"socket_error": str(exc)}
    finally:
        s.close()
    try:
        return json.loads(buf.split(b"\n", 1)[0].decode())
    except Exception:
        return {"raw": buf.decode(errors="replace")}


def kill_leftovers(root):
    pid = read_pid(root)
    if alive(pid):
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
        wait_until(lambda: not alive(pid), 2.0)
        if alive(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    ep = root / "engine.pid"
    if ep.exists():
        try:
            epid = int(ep.read_text().strip())
        except (OSError, ValueError):
            epid = 0
        if alive(epid) and pid_alive_or_fake(epid):
            try:
                os.kill(epid, signal.SIGKILL)
            except OSError:
                pass


def pid_alive_or_fake(pid):
    return alive(pid)


def scenario_real():
    print("\n== real dormer: open / status / close / kill ==")
    root = new_root("real")
    try:
        res = run(root, "status", fake=False, timeout=10)
        expect_exit(res, 3, "status without daemon exits 3")
        check("no-session stderr tells to run `bkit open`", "bkit open" in res.stderr, res.stderr)

        res = run(root, "open", "about:blank", fake=False, timeout=30)
        expect_exit(res, 0, "open about:blank exits 0")
        check("open prints url", 'url: "about:blank"' in res.stdout, res.stdout)
        check("open prints title", "title:" in res.stdout, res.stdout)
        # ADR-0021 point 14: open reports session joined/new and tab count;
        # viewport and active tab remain observable through status.
        check("open prints session default new with one tab", "session: default (new, 1 tabs)" in res.stdout, res.stdout)
        initial = run(root, "status", fake=False)
        check("open creates default tab with viewport", 'tab: default' in initial.stdout and "viewport: {" in initial.stdout, initial.stdout)
        sdir = root / "sessions" / "default"
        check("sock exists under session dir", (sdir / "sock").exists())
        check("pid exists under session dir", (sdir / "pid").exists())
        check("daemon.log exists under session dir", (sdir / "daemon.log").exists())
        check("lock exists under session dir", (sdir / "lock").exists())
        check("session dir is 0700", (sdir.stat().st_mode & 0o777) == 0o700, oct(sdir.stat().st_mode & 0o777))
        check("lock is 0600", (sdir / "lock").stat().st_mode & 0o777 == 0o600, oct((sdir / "lock").stat().st_mode & 0o777))
        pid = read_pid(root)
        check("pid file points at a live daemon", alive(pid), f"pid={pid}")

        res = run(root, "status", fake=False)
        expect_exit(res, 0, "status exits 0")
        check(
            "status returns url/title/viewport/tab",
            all(x in res.stdout for x in ('url: "about:blank"', "title:", "viewport:", "tab: default")),
            res.stdout,
        )

        res = run(root, "open", fake=False, timeout=30)
        expect_exit(res, 0, "second open while daemon is running exits 0")
        second_status = run(root, "status", fake=False)
        check("second open defaults url to about:blank and adds t1", 'url: "about:blank"' in res.stdout and "session: default (joined, 2 tabs)" in res.stdout and "tab: t1" in second_status.stdout, res.stdout + second_status.stdout)

        res = run(root, "open", "about:blank", "--width", "1280", "--height", "800", fake=False, timeout=30)
        expect_exit(res, 0, "third open with viewport exits 0")
        third_status = run(root, "status", fake=False)
        check("third open adds t2 and 1280x800 viewport", "session: default (joined, 3 tabs)" in res.stdout and "tab: t2" in third_status.stdout and '"width":1280' in third_status.stdout and '"height":800' in third_status.stdout, res.stdout + third_status.stdout)

        res = run(root, "status", fake=False)
        check("status shows the active t2", "tab: t2" in res.stdout and '"width":1280' in res.stdout, res.stdout)

        res = run(root, "close", fake=False)
        expect_exit(res, 0, "close exits 0")
        check("close prints closed t2", "closed t2" in res.stdout, res.stdout)
        res = run(root, "status", fake=False)
        check("close moves active to the next/remaining tab t1", "tab: t1" in res.stdout, res.stdout)
        res = run(root, "close", fake=False)
        check("second close closes t1", res.returncode == 0 and "closed t1" in res.stdout, res.stdout + res.stderr)
        res = run(root, "close", fake=False)
        check("third close closes default", res.returncode == 0 and "closed default" in res.stdout, res.stdout + res.stderr)
        check("daemon stays alive after closing the last tab", alive(read_pid(root)) and read_pid(root) == pid and sock_path(root).exists())

        res = run(root, "status", fake=False)
        expect_exit(res, 4, "status with zero tabs is no_tab exit 4")
        check("no_tab message is clear", "no_tab" in res.stderr and "no active tab" in res.stderr, res.stderr)

        res = run(root, "open", fake=False, timeout=30)
        expect_exit(res, 0, "open after zero tabs exits 0")
        reopened = run(root, "status", fake=False)
        check("open after zero tabs reuses `default`", "session: default (joined, 1 tabs)" in res.stdout and "tab: default" in reopened.stdout, res.stdout + reopened.stdout)

        res = run(root, "open", "--json", fake=False, timeout=30)
        expect_exit(res, 0, "open --json exits 0")
        try:
            payload = json.loads(res.stdout)
        except Exception:
            payload = {}
        check("open --json prints engine payload (tabId)", payload.get("tabId") == "t1" and payload.get("url") == "about:blank", res.stdout)

        res = run(root, "kill", fake=False)
        expect_exit(res, 0, "kill exits 0")
        check("kill prints stopped", "stopped" in res.stdout, res.stdout)
        check("kill removes the socket", wait_until(lambda: not (sdir / "sock").exists(), 2.0))
        check("kill removes the pid file", wait_until(lambda: not (sdir / "pid").exists(), 2.0))
        check("daemon process is gone", wait_until(lambda: not alive(pid), 2.0))
        check("no daemon process remains for the root", pgrep_count(f"__daemon --session default --state {root}") == 0)

        res = run(root, "kill", fake=False)
        expect_exit(res, 3, "kill without a daemon exits 3")

        res = run(root, "list", fake=False)
        expect_exit(res, 0, "list exits 0")
        check("list shows the session on disk", "default" in res.stdout, res.stdout)
        check("list does not start a daemon", not (sdir / "sock").exists() and pgrep_count(f"__daemon --session default --state {root}") == 0)
    finally:
        kill_leftovers(root)


def scenario_probe():
    print("\n== fake engine: probe failures ==")
    root = new_root("probe")
    try:
        set_mode(root, "normal")
        res = run(root, "open", "about:blank", overrides={"FAKE_MISSING_TOOL": "preview_wait_for,preview_act"})
        expect_exit(res, 3, "open with missing web tools exits 3")
        check("stderr names both missing tools", "preview_wait_for" in res.stderr and "preview_act" in res.stderr, res.stderr)
        check("stderr carries engine_unavailable", "engine_unavailable" in res.stderr, res.stderr)
        check("refused daemon leaves no socket", not sock_path(root).exists())
        check("refused daemon leaves no daemon process", pgrep_count(f"__daemon --session default --state {root}") == 0)
        check("probe failure never spawns dormer session", len(envelopes(root)) == 0, str(envelopes(root)))
    finally:
        kill_leftovers(root)

    root2 = new_root("nodormer")
    try:
        res = run(root2, "open", "about:blank", fake=False, timeout=10, overrides={"PATH": "/usr/bin:/bin"})
        expect_exit(res, 3, "open with dormer missing from PATH exits 3")
        check("missing dormer message mentions dormer and PATH", "dormer" in res.stderr and "PATH" in res.stderr, res.stderr)
        check("no daemon process on missing dormer", pgrep_count(f"__daemon --session default --state {root2}") == 0)
    finally:
        kill_leftovers(root2)


def last_tool(root, name):
    return next((e for e in reversed(envelopes(root)) if e.get("name") == name), {})


def scenario_engine():
    print("\n== fake engine: clamp, local timeout, demux, errors, retry ==")
    root = new_root("engine")
    try:
        set_mode(root, "normal")
        res = run(root, "open", "about:blank")
        expect_exit(res, 0, "fake open exits 0")
        check("fake open creates default tab", "session: default (new, 1 tabs)" in res.stdout and last_tool(root, "preview_open").get("arguments", {}).get("tabId") == "default", res.stdout)
        tms = [e for e in envelopes(root) if e["name"] == "preview_open"][-1]["arguments"].get("timeoutMs")
        check("navigation reserves 400 ms delivery plus 750 ms engine/report time", isinstance(tms, int) and 13600 <= tms <= 13850, str(tms))
        check("legacy schema never receives allowLoading", "allowLoading" not in last_tool(root, "preview_open").get("arguments", {}))

        res = run(root, "open", "about:blank", "--timeout", "5000")
        expect_exit(res, 0, "open --timeout 5000 exits 0")
        check("second open adds t1", "session: default (joined, 2 tabs)" in res.stdout and last_tool(root, "preview_open").get("arguments", {}).get("tabId") == "t1", res.stdout)
        tms = [e for e in envelopes(root) if e["name"] == "preview_open"][-1]["arguments"].get("timeoutMs")
        check("--timeout 5000 reserves delivery, reporting, and the body probe", isinstance(tms, int) and 3600 <= tms <= 3850 and tms + 250 + 400 < 5000, str(tms))

        res = run(root, "open", "about:blank", "--timeout", "90000")
        check("third open adds t2", res.returncode == 0 and "session: default (joined, 3 tabs)" in res.stdout and last_tool(root, "preview_open").get("arguments", {}).get("tabId") == "t2", res.stdout + res.stderr)
        tms = [e for e in envelopes(root) if e["name"] == "preview_open"][-1]["arguments"].get("timeoutMs")
        check("--timeout 90000 caps navigation below 60000 with reserve", tms == 59250, str(tms))

        res = run(root, "open", "about:blank", "--timeout", "0")
        check("fourth open adds t3", res.returncode == 0 and "session: default (joined, 4 tabs)" in res.stdout and last_tool(root, "preview_open").get("arguments", {}).get("tabId") == "t3", res.stdout + res.stderr)
        tms = [e for e in envelopes(root) if e["name"] == "preview_open"][-1]["arguments"].get("timeoutMs")
        check("--timeout 0 (unlimited) sends 60000", tms == 60000, str(tms))

        res = run(root, "status")
        expect_exit(res, 0, "fake status exits 0")
        st_env = [e for e in envelopes(root) if e["name"] == "preview_status"]
        check("status envelope omits timeoutMs (schema)", len(st_env) > 0 and "timeoutMs" not in st_env[-1]["arguments"], str(st_env[-1] if st_env else None))

        before = count_tool(root, "preview_status")
        res = run(root, "status", "--timeout", "100")
        expect_exit(res, 5, "remaining < 200ms fails locally with exit 5")
        check("local timeout stderr mentions timeout", "timeout" in res.stderr.lower(), res.stderr)
        check("local timeout does not call the engine", count_tool(root, "preview_status") == before, f"{before} -> {count_tool(root, 'preview_status')}")

        set_mode(root, "slow_status")
        t0 = time.time()
        res = run(root, "status", "--timeout", "400")
        elapsed = time.time() - t0
        expect_exit(res, 5, "client deadline expiry exits 5")
        check("client deadline fires near --timeout", 0.3 <= elapsed < 2.0, f"{elapsed:.2f}s")
        check("client deadline stderr mentions timeout", "timeout" in res.stderr.lower(), res.stderr)
        res = run(root, "status", "--timeout", "0")
        expect_exit(res, 0, "--timeout 0 waits for a slow engine without a deadline")

        set_mode(root, "out_of_order")
        res = run(root, "status")
        expect_exit(res, 0, "out-of-order status exits 0")
        check("out-of-order reply demuxed by id (real tab, not bogus)", "tab: t3" in res.stdout and "bogus" not in res.stdout and "WRONG" not in res.stdout, res.stdout)
        res = run(root, "open", "about:blank")
        expect_exit(res, 0, "out-of-order open exits 0")
        opened_status = run(root, "status")
        check("out-of-order open picks the matching id reply", "session: default (joined, 5 tabs)" in res.stdout and "tab: t4" in opened_status.stdout and "bogus" not in res.stdout + opened_status.stdout and "WRONG" not in res.stdout + opened_status.stdout, res.stdout + opened_status.stdout)

        res = run(root, "close", "--tab=t2")
        check("close --tab=t2 closes the named tab without moving active", res.returncode == 0 and "closed t2" in res.stdout, res.stdout + res.stderr)
        res = run(root, "status")
        check("active tab stays t4 after closing another tab", "tab: t4" in res.stdout, res.stdout)
        res = run(root, "open", "about:blank")
        expect_exit(res, 0, "open fills the smallest free tab number")
        reused = run(root, "status")
        check("open reuses the smallest free name (t2)", "session: default (joined, 5 tabs)" in res.stdout and "tab: t2" in reused.stdout, res.stdout + reused.stdout)
        res = run(root, "open", "--tab=t2")
        expect_exit(res, 2, "open --tab=<existing> is rejected as usage")
        check("rejected duplicate open names the tab", "t2" in res.stderr and "usage" in res.stderr, res.stderr)

        for mode, code, msg in (
            ("error_policy", "policy", "Blocked by policy"),
            ("error_javascript", "javascript", "Script exploded"),
            ("error_unknown_tab", "unknown_tab", "Unknown tab"),
        ):
            set_mode(root, mode)
            res = run(root, "status")
            expect_exit(res, 4, f"engine error {code} exits 4")
            check(f"engine error {code} keeps original code and message", msg in res.stderr and code in res.stderr, res.stderr)

        set_mode(root, "timeout_once")
        before = count_tool(root, "preview_status")
        res = run(root, "status")
        expect_exit(res, 0, "read-only status retries engine timeout once and succeeds")
        check("read-only timeout retried exactly once", count_tool(root, "preview_status") == before + 2, f"{before} -> {count_tool(root, 'preview_status')}")

        set_mode(root, "timeout_always")
        before = count_tool(root, "preview_status")
        res = run(root, "status")
        expect_exit(res, 4, "engine timeout before client deadline exits 4 (not 5)")
        check("engine timeout code passed through", "timeout" in res.stderr, res.stderr)
        check("retry caps at one retry", count_tool(root, "preview_status") == before + 2, f"{before} -> {count_tool(root, 'preview_status')}")

        set_mode(root, "timeout_once_slow_ok")
        before = count_tool(root, "preview_status")
        res = run(root, "status", "--timeout", "700")
        expect_exit(res, 0, "retry allowed when remaining >= first attempt duration")
        check("slow read-only timeout retried once", count_tool(root, "preview_status") == before + 2, f"{before} -> {count_tool(root, 'preview_status')}")

        set_mode(root, "timeout_once_slow_stop")
        before = count_tool(root, "preview_status")
        res = run(root, "status", "--timeout", "700")
        expect_exit(res, 4, "no retry when remaining < first attempt duration")
        check("budget-starved timeout not retried", count_tool(root, "preview_status") == before + 1, f"{before} -> {count_tool(root, 'preview_status')}")

        set_mode(root, "normal")
        res = run(root, "status")
        expect_exit(res, 0, "daemon survives engine error replies")
        res = run(root, "kill")
        expect_exit(res, 0, "kill engine scenario daemon")
    finally:
        kill_leftovers(root)

    root2 = new_root("noretry")
    try:
        set_mode(root2, "timeout_open_once")
        res = run(root2, "open", "about:blank")
        expect_exit(res, 4, "non-read-only open engine timeout exits 4")
        check("open (non-read-only) is never retried", count_tool(root2, "preview_open") == 1, str(count_tool(root2, "preview_open")))
        set_mode(root2, "normal")
        res = run(root2, "kill", "--json")
        expect_exit(res, 0, "kill --json after non-retried open")
        try:
            kill_payload = json.loads(res.stdout)
        except Exception:
            kill_payload = {}
        check("kill --json prints a JSON reply", kill_payload.get("stopped") is True, res.stdout)
    finally:
        kill_leftovers(root2)

    root3 = new_root("local")
    try:
        res = run(root3, "open", "--timeout", "100")
        expect_exit(res, 5, "open --timeout 100 on fresh state fails locally with exit 5")
        check("local-timeout open starts no daemon", not sock_path(root3).exists() and pgrep_count(f"__daemon --session default --state {root3}") == 0)
        check("local-timeout open calls no engine", len(envelopes(root3)) == 0)
    finally:
        kill_leftovers(root3)

    root4 = new_root("death")
    try:
        set_mode(root4, "normal")
        res = run(root4, "open", "about:blank")
        expect_exit(res, 0, "engine-death: open before death")
        pid = read_pid(root4)
        set_mode(root4, "engine_death")
        t0 = time.time()
        res = run(root4, "status", timeout=10)
        elapsed = time.time() - t0
        expect_exit(res, 3, "engine exit during command exits 3")
        check("engine death does not hang", elapsed < 5.0, f"{elapsed:.2f}s")
        check("engine death message mentions engine", "engine" in res.stderr.lower(), res.stderr)
        check("daemon exits after engine death", wait_until(lambda: not alive(pid) and not sock_path(root4).exists(), 2.0))
        ep = root4 / "engine.pid"
        check("fake engine process is gone", not ep.exists() or not alive(int(ep.read_text().strip())))
    finally:
        kill_leftovers(root4)


def scenario_lifecycle():
    print("\n== fake engine: concurrency, stale socket, idle, kill fallback, wire v1 ==")
    for round_no in range(3):
        root = new_root(f"race{round_no}")
        try:
            set_mode(root, "normal")
            p1 = popen(root, "open", "about:blank")
            p2 = popen(root, "open", "about:blank")
            o1, e1 = p1.communicate(timeout=20)
            o2, e2 = p2.communicate(timeout=20)
            check(
                f"concurrent opens both exit 0 (round {round_no})",
                p1.returncode == 0 and p2.returncode == 0,
                f"{p1.returncode}/{p2.returncode} err1={e1!r} err2={e2!r}",
            )
            sessions = [out.splitlines()[0] if out.splitlines() else "" for out in (o1, o2)]
            opened_tabs = {e.get("arguments", {}).get("tabId") for e in envelopes(root) if e.get("name") == "preview_open"}
            check(f"concurrent opens yield default and t1 (round {round_no})", opened_tabs == {"default", "t1"} and sorted(sessions) == ["session: default (joined, 2 tabs)", "session: default (new, 1 tabs)"], f"{opened_tabs} {sessions} {o1!r} {o2!r}")
            n_daemons = pgrep_count(f"__daemon --session default --state {root}")
            check(f"concurrent opens leave exactly one daemon (round {round_no})", n_daemons == 1, str(n_daemons))
            res = run(root, "status")
            check(f"daemon serves after concurrent opens (round {round_no})", res.returncode == 0, res.stderr)
            res = run(root, "kill")
            expect_exit(res, 0, f"kill after concurrent opens (round {round_no})")
            check(f"no daemon left (round {round_no})", wait_until(lambda: pgrep_count(f"__daemon --session default --state {root}") == 0, 2.0))
        finally:
            kill_leftovers(root)

    root = new_root("stale")
    try:
        set_mode(root, "normal")
        res = run(root, "open", "about:blank")
        expect_exit(res, 0, "stale: initial open")
        old_pid = read_pid(root)
        os.kill(old_pid, signal.SIGKILL)
        wait_until(lambda: not alive(old_pid), 2.0)
        check("stale: socket left behind by dead daemon", sock_path(root).exists())
        res = run(root, "status")
        expect_exit(res, 3, "stale socket makes status no_session exit 3")
        res = run(root, "open", "about:blank")
        expect_exit(res, 0, "next open cleans the stale socket and starts")
        new_pid = read_pid(root)
        check("stale: new daemon pid differs and is alive", new_pid != old_pid and alive(new_pid), f"{old_pid} -> {new_pid}")
        check("stale: new socket answers", run(root, "status").returncode == 0)
        res = run(root, "kill")
        expect_exit(res, 0, "stale: kill")
    finally:
        kill_leftovers(root)

    root = new_root("idle")
    try:
        set_mode(root, "normal")
        res = run(root, "open", "about:blank", overrides={"BKIT_IDLE_MS": "300"})
        expect_exit(res, 0, "idle: open with BKIT_IDLE_MS=300")
        pid = read_pid(root)
        gone = wait_until(lambda: not alive(pid) and not sock_path(root).exists(), 4.0)
        check("idle: daemon exits by itself and removes socket", gone)
        check("idle: no daemon process remains", pgrep_count(f"__daemon --session default --state {root}") == 0)
    finally:
        kill_leftovers(root)

    root = new_root("hang")
    try:
        set_mode(root, "normal")
        res = run(root, "open", "about:blank")
        expect_exit(res, 0, "hang: initial open")
        pid = read_pid(root)
        set_mode(root, "hang")
        bg = popen(root, "status", "--timeout", "3000")
        time.sleep(0.4)
        t0 = time.time()
        res = run(root, "kill", timeout=12)
        elapsed = time.time() - t0
        expect_exit(res, 0, "kill fallback exits 0")
        check("kill fallback prints stopped", "stopped" in res.stdout, res.stdout)
        check("kill fallback waited ~2s before SIGTERM", elapsed >= 1.8, f"{elapsed:.2f}s")
        check("kill fallback removes the socket", wait_until(lambda: not sock_path(root).exists(), 1.0))
        check("kill fallback leaves no daemon", wait_until(lambda: not alive(pid), 2.0))
        ep = root / "engine.pid"
        check("kill fallback fake engine exits too", wait_until(lambda: not ep.exists() or not alive(int(ep.read_text().strip())), 2.0))
        bg.communicate(timeout=15)
    finally:
        kill_leftovers(root)

    root = new_root("wire")
    try:
        set_mode(root, "normal")
        res = run(root, "open", "about:blank")
        expect_exit(res, 0, "wire: initial open")
        r0 = raw_exchange(sock_path(root), {"v": 2, "op": 123})
        check("wire v != 1 rejected before parsing the rest", r0.get("ok") is False and r0.get("code") == "unsupported_version", str(r0))
        r1 = raw_exchange(sock_path(root), {"v": 2, "op": "status", "session": "default"})
        check("wire v != 1 -> unsupported_version", r1.get("ok") is False and r1.get("code") == "unsupported_version", str(r1))
        r2 = raw_exchange(sock_path(root), {"v": 1, "op": "status", "session": "other"})
        check("wire session mismatch -> wrong_session", r2.get("ok") is False and r2.get("code") == "wrong_session", str(r2))
        r3 = raw_exchange(sock_path(root), {"v": 1, "op": "status", "session": "default"})
        data = r3.get("data")
        check("wire valid v1 request still served", r3.get("ok") is True and isinstance(data, dict) and data.get("tabId") == "default", str(r3))
        r4 = raw_exchange(sock_path(root), {"v": 1, "op": "status", "session": "default"})
        check("daemon stays up after rejected requests", r4.get("ok") is True, str(r4))
        res = run(root, "kill")
        expect_exit(res, 0, "wire: kill")
    finally:
        kill_leftovers(root)


def main():
    if not BKIT.exists():
        print(f"FAIL bkit binary not found at {BKIT}; run: blood build bkit.main --release -o build/bkit")
        return 1
    try:
        scenario_real()
        scenario_probe()
        scenario_engine()
        scenario_lifecycle()
    finally:
        for root in ROOTS:
            kill_leftovers(root)
            shutil.rmtree(root, ignore_errors=True)
        shutil.rmtree(FAKE_HOME, ignore_errors=True)
    print(f"\n{len(FAILURES)} failed, {PASSES} passed")
    if FAILURES:
        print("failed checks:")
        for name in FAILURES:
            print("  - " + name)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
