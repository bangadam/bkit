#!/usr/bin/env python3
"""Scoped smoke checks for ticket 03: snapshot, refs/generations, find.

Runs the built binary `build/bkit` (override with `BKIT_BIN`) with `BKIT_STATE` in short
temp directories. A fake `dormer` shim on PATH serves deterministic interactive elements and
logs every envelope, so ref mapping, stale rejection before the engine and find filtering
are observed exactly. A small real-engine case checks an empty page snapshot.

Usage: python3 tests/smoke_03.py
Exit 0 only when every assertion passes.
"""

import contextlib
import json
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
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

MODE_FILE = os.environ.get("FAKE_MODE_FILE", "")
ELEMENTS_FILE = os.environ.get("FAKE_ELEMENTS", "")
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


def read_elements():
    if not ELEMENTS_FILE:
        return []
    try:
        with open(ELEMENTS_FILE) as f:
            return json.load(f)
    except Exception:
        return []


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
    mode = read_mode()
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
    if name == "preview_close":
        tab = args.get("tabId")
        if tab not in tabs:
            return {"error": "Unknown tab", "code": "unknown_tab"}
        del tabs[tab]
        return {"closed": tab}
    if name == "preview_evaluate":
        return {"value": {"text": "\n".join(e.get("name", "") for e in read_elements()), "incomplete": False}}
    if name == "scene_query":
        nodes = [dict(e, nodeKey=e["ref"], interactive=True) for e in read_elements()]
        within = args.get("within", "")
        if within.startswith("scene-node="):
            nodes = [e for e in nodes if e["nodeKey"] == within.split("=", 1)[1]]
        return {"nodes": nodes, "total": len(nodes), "truncated": False, "sceneId": "fake-scene"}
    if name == "preview_snapshot":
        tab = args.get("tabId") or "default"
        if tab not in tabs:
            return {"error": "Unknown tab: " + str(tab), "code": "unknown_tab"}
        return {
            "tabId": tab, "url": tabs[tab]["url"], "title": "",
            "visibleText": "hello", "dom": "<html><body></body></html>",
            "consoleEntries": [], "networkEntries": [],
            "interactiveElements": read_elements(),
        }
    if name == "preview_act":
        if mode == "javascript_error":
            return {"error": "Missing, stale or disabled target", "code": "javascript"}
        tab = args.get("tabId") or "default"
        if tab not in tabs:
            return {"error": "Unknown tab: " + str(tab), "code": "unknown_tab"}
        return {
            "dispatched": True, "action": args.get("action"),
            "locator": args.get("locator"), "tabId": tab,
        }
    if name == "preview_profiles":
        return {"removed": args.get("remove"), "profiles": []}
    return {"error": "Unknown tool: " + str(name), "code": "invalid_arguments"}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "list":
        tools = []
        for n in WEB:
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
        result = handle(name, args, tabs)
        out = {"v": 2, "id": rid, "result": result}
        sys.stdout.write(json.dumps(out) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
'''

FAILURES = []
PASSES = 0
ROOTS = []

FULL_ELEMENTS = [
    {"ref": "n-1", "role": "link", "name": "About", "tag": "a", "disabled": False},
    {"ref": "n-2", "role": "button", "name": "Go", "tag": "button", "disabled": True},
    {"ref": "n-3", "role": "button", "name": "B" * 130, "tag": "button", "disabled": False},
    {"ref": "n-4", "role": "textbox", "name": "Search", "tag": "input", "disabled": False},
    {"ref": "n-5", "role": "link", "name": "Sign In", "tag": "a", "disabled": False},
    {"ref": "n-6", "role": "link", "name": "Sign Up", "tag": "a", "disabled": False},
    {"ref": "n-7", "role": "button", "name": 'a"b\nc', "tag": "button", "disabled": False},
]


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
    root = pathlib.Path(tempfile.mkdtemp(prefix=f"bk03-{tag}-", dir="/tmp"))
    ROOTS.append(root)
    return root


FAKE_HOME = pathlib.Path(tempfile.mkdtemp(prefix="bk03-fake-", dir="/tmp"))
FAKEBIN = FAKE_HOME / "bin"
FAKEBIN.mkdir()
_FAKE = FAKEBIN / "dormer"
_FAKE.write_text(FAKE_DORMER)
os.chmod(_FAKE, 0o700)


def make_env(root, fake=True, overrides=None):
    env = os.environ.copy()
    env["BKIT_STATE"] = str(root)
    env["BKIT_SESSION"] = "default"  # Explicit session; project defaults covered in agent.py (ADR-0021).
    if fake:
        env["PATH"] = str(FAKEBIN) + os.pathsep + env.get("PATH", "")
        env["FAKE_MODE_FILE"] = str(root / "mode.txt")
        env["FAKE_ELEMENTS"] = str(root / "elements.json")
        env["FAKE_LOG"] = str(root / "fake.log")
        env["FAKE_ENGINE_PID"] = str(root / "engine.pid")
    if overrides:
        env.update(overrides)
    return env


def run(root, *args, fake=True, timeout=30, overrides=None):
    return subprocess.run(
        [str(BKIT), *args],
        capture_output=True,
        text=True,
        env=make_env(root, fake=fake, overrides=overrides),
        timeout=timeout,
    )


def set_mode(root, mode):
    (root / "mode.txt").write_text(mode)


def set_elements(root, elements):
    (root / "elements.json").write_text(json.dumps(elements))


def envelopes(root):
    p = root / "fake.log"
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]


def count_tool(root, tool):
    return sum(1 for e in envelopes(root) if e.get("name") == tool)


def last_tool(root, tool):
    found = [e for e in envelopes(root) if e.get("name") == tool]
    return found[-1] if found else {}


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
    ep = root / "engine.pid"
    if ep.exists():
        try:
            epid = int(ep.read_text().strip())
        except (OSError, ValueError):
            epid = 0
        if alive(epid):
            with contextlib.suppress(OSError):
                os.kill(epid, signal.SIGKILL)


def labels_of(stdout):
    return re.findall(r"^(e\d+) ", stdout, re.M)


def scenario_fake():
    print("\n== fake engine: snapshot format, refs, generation, find ==")
    root = new_root("fake")
    try:
        set_mode(root, "normal")
        set_elements(root, FULL_ELEMENTS)
        res = run(root, "open", "about:blank")
        expect_exit(res, 0, "open on fake engine exits 0")

        # --- default snapshot format ---
        res = run(root, "snapshot")
        expect_exit(res, 0, "snapshot exits 0")
        lines = res.stdout.splitlines()
        check("snapshot prints one line per interactive element", len(lines) == 7, repr(lines))
        check("first line is `e1 link \"About\"`", lines and lines[0] == 'e1 link "About"', repr(lines[:1]))
        check("disabled element gets ` [disabled]`", len(lines) > 1 and lines[1] == 'e2 button "Go" [disabled]', repr(lines[1:2]))
        # ADR-0018 amendment: retain 100 characters and mark the cut.
        check("name truncated to 100 unicode chars with ellipsis", len(lines) > 2 and lines[2] == 'e3 button "' + "B" * 100 + '…"', repr(lines[2:3]))
        check("quote and newline escaped on a single line", len(lines) > 6 and lines[6] == 'e7 button "a\\"b\\nc"', repr(lines[6:7]))
        check("no leading `- ` prefix", not any(line.startswith("- ") for line in lines), repr(lines))
        check("no raw newline inside one element", res.stdout.count("\n") == 7, repr(res.stdout))

        # --- valid ref maps to aria-ref, CSS passes through ---
        res = run(root, "click", "e1")
        expect_exit(res, 0, "click e1 exits 0")
        act = last_tool(root, "preview_act")
        check("click e1 maps to scene-node=<native>", act.get("arguments", {}).get("locator") == "scene-node=n-1", str(act))
        check("click sends action=click and tabId", act.get("arguments", {}).get("action") == "click" and act.get("arguments", {}).get("tabId") == "default", str(act))

        res = run(root, "click", "#submit")
        expect_exit(res, 0, "click on CSS selector exits 0")
        act = last_tool(root, "preview_act")
        check("CSS selector passes through unchanged", act.get("arguments", {}).get("locator") == "#submit", str(act))

        # ADR-0021 point 6: repeated snapshots preserve node refs.
        res = run(root, "snapshot")
        expect_exit(res, 0, "second snapshot exits 0")
        lines2 = res.stdout.splitlines()
        check("second snapshot keeps existing refs", len(lines2) == 7 and lines2[0].startswith("e1 "), repr(lines2[:1]))

        before_act = count_tool(root, "preview_act")
        res = run(root, "click", "e1")
        expect_exit(res, 0, "e1 remains valid after repeated snapshot")
        check("stable ref sends one action", count_tool(root, "preview_act") == before_act + 1, str(count_tool(root, "preview_act")))
        act = last_tool(root, "preview_act")
        check("stable ref maps to the same scene node", act.get("arguments", {}).get("locator") == "scene-node=n-1", str(act))

        # --- --raw / --json ---
        res = run(root, "snapshot", "--raw")
        expect_exit(res, 0, "snapshot --raw exits 0")
        try:
            raw = json.loads(res.stdout)
        except Exception:
            raw = None
        check("--raw is the nodes array", isinstance(raw, list) and len(raw) == 7 and raw[0].get("nodeKey") == "n-1", repr(res.stdout[:120]))

        res = run(root, "snapshot", "--json")
        expect_exit(res, 0, "snapshot --json exits 0")
        try:
            payload = json.loads(res.stdout)
        except Exception:
            payload = None
        check("--json is the full scene payload", isinstance(payload, dict) and len(payload.get("nodes", [])) == 7 and payload.get("truncated") is False and "sceneId" in payload, repr(res.stdout[:160]))

        # --- engine javascript errors pass through, not stale_ref ---
        set_mode(root, "javascript_error")
        res = run(root, "click", "#boom")
        expect_exit(res, 4, "engine javascript error exits 4")
        check("engine error message passes through", "Missing, stale or disabled target" in res.stderr and "javascript" in res.stderr, res.stderr)
        check("engine javascript error is not translated to stale_ref", "stale_ref" not in res.stderr, res.stderr)
        set_mode(root, "normal")

        # --- empty page ---
        set_elements(root, [])
        res = run(root, "snapshot")
        expect_exit(res, 0, "empty-page snapshot exits 0")
        check("empty-page snapshot prints nothing", res.stdout == "", repr(res.stdout))
        res = run(root, "snapshot", "--raw")
        expect_exit(res, 0, "empty-page --raw exits 0")
        try:
            raw = json.loads(res.stdout)
        except Exception:
            raw = None
        check("empty-page --raw is []", raw == [], repr(res.stdout))
        res = run(root, "snapshot", "--json")
        expect_exit(res, 0, "empty-page --json exits 0")
        try:
            payload = json.loads(res.stdout)
        except Exception:
            payload = None
        check("empty-page --json still has full payload", isinstance(payload, dict) and payload.get("nodes") == [], repr(res.stdout[:120]))

        # --- find substring ---
        set_elements(root, FULL_ELEMENTS)
        res = run(root, "snapshot")
        expect_exit(res, 0, "snapshot before find exits 0")
        pre_labels = labels_of(res.stdout)
        check("pre-find snapshot has 7 labels", len(pre_labels) == 7, repr(pre_labels))
        old_ref = pre_labels[0] if pre_labels else "e1"

        res = run(root, "find", "sign")
        expect_exit(res, 0, "find sign exits 0")
        flines = res.stdout.splitlines()
        check("find substring is case-insensitive and filters", len(flines) == 2 and "Sign In" in flines[0] and "Sign Up" in flines[1], repr(flines))
        find_labels = labels_of(res.stdout)
        check(
            "find preserves labels of matching nodes",
            len(find_labels) == 2 and find_labels == pre_labels[4:6],
            f"{old_ref} -> {find_labels}",
        )

        # ADR-0021 point 6: find does not invalidate a previously printed ref.
        before_act = count_tool(root, "preview_act")
        res = run(root, "click", old_ref)
        expect_exit(res, 0, "ref from before find remains valid")
        check("stable ref after find dispatches once", count_tool(root, "preview_act") == before_act + 1, str(count_tool(root, "preview_act")))
        res = run(root, "click", find_labels[0])
        expect_exit(res, 0, "ref printed by find is valid")
        act = last_tool(root, "preview_act")
        check("find ref maps to its own element", act.get("arguments", {}).get("locator") == "scene-node=n-5", str(act))

        res = run(root, "find", "TEXTBOX")
        expect_exit(res, 0, "find matches role case-insensitively")
        check("find role match prints one line", 'textbox "Search"' in res.stdout and len(res.stdout.splitlines()) == 1, repr(res.stdout))

        # --- find --regex ---
        res = run(root, "find", "--regex", "/sign (in|up)/i")
        expect_exit(res, 0, "find --regex with i flag exits 0")
        rlines = res.stdout.splitlines()
        check("regex i matches both Sign In and Sign Up", len(rlines) == 2 and "Sign In" in rlines[0] and "Sign Up" in rlines[1], repr(rlines))

        res = run(root, "find", "--regex", "/SIGN (IN|UP)/")
        expect_exit(res, 7, "find --regex without i returns not_found exit 7")
        check("regex without i is case-sensitive (not_found)", "not_found" in res.stderr, res.stderr)

        res = run(root, "find", "--regex", "/SIGN (IN|UP)/i")
        expect_exit(res, 0, "find --regex uppercase with i exits 0")
        check("regex i makes uppercase match", len(res.stdout.splitlines()) == 2, repr(res.stdout))

        res = run(root, "find", "--regex", "textbox")
        expect_exit(res, 0, "find plain --regex pattern exits 0")
        check("plain regex pattern matches one line", len(res.stdout.splitlines()) == 1 and "textbox" in res.stdout, repr(res.stdout))

        before_snap = count_tool(root, "scene_query")
        res = run(root, "find", "--regex", "(")
        expect_exit(res, 2, "invalid regex fails locally with exit 2")
        check("invalid regex message mentions regex", "regex" in res.stderr.lower(), res.stderr)
        check("invalid regex never calls the engine", count_tool(root, "scene_query") == before_snap, str(count_tool(root, "scene_query")))

        res = run(root, "find", "--regex", "/x/z")
        expect_exit(res, 2, "unsupported regex flag fails with exit 2")

        res = run(root, "find")
        expect_exit(res, 2, "find without TEXT or --regex exits 2")

        # --- find --filename ---
        outfile = root / "results.txt"
        res = run(root, "find", "sign", "--filename", str(outfile))
        expect_exit(res, 0, "find --filename exits 0")
        check("find --filename does not flood stdout with results", res.stdout == "", repr(res.stdout))
        content = outfile.read_text() if outfile.exists() else ""
        clines = content.splitlines()
        check("find --filename writes matching lines to the file", len(clines) == 2 and "Sign In" in clines[0] and "Sign Up" in clines[1] and clines[0].startswith("e"), repr(content))
        check("find --filename keeps snapshot line format", all(re.match(r'^e\d+ link "', line) for line in clines), repr(clines))

        res = run(root, "find", "sign", "--filename", str(outfile))
        expect_exit(res, 2, "find --filename refuses to overwrite an existing file")
        check("find overwrite refusal names the path", str(outfile) in res.stderr, res.stderr)
        check("find overwrite refusal leaves the file intact", outfile.read_text().splitlines() == clines, outfile.read_text()[:120])

        # --- per-tab ref tables ---
        res = run(root, "open", "about:blank")
        expect_exit(res, 0, "second open adds tab t1")
        active = run(root, "status")
        check("second open activates t1", "session: default (joined, 2 tabs)" in res.stdout and "tab: t1" in active.stdout, res.stdout + active.stdout)
        res = run(root, "snapshot", "--tab", "t1")
        expect_exit(res, 0, "snapshot --tab t1 exits 0")
        t1_lines = res.stdout.splitlines()
        check("t1 has its own numbering starting at e1", len(t1_lines) == 7 and t1_lines[0] == 'e1 link "About"', repr(t1_lines[:1]))

        res = run(root, "snapshot", "--tab", "default")
        expect_exit(res, 0, "snapshot --tab default exits 0")
        dlines = res.stdout.splitlines()
        dlabels = labels_of(res.stdout)
        check("default tab numbering is independent of t1", len(dlines) == 7 and dlabels and dlabels[0] == old_ref, repr(dlabels[:1]))

        res = run(root, "click", "--tab", "t1", "e1")
        expect_exit(res, 0, "t1 e1 stays valid after default snapshot")
        act = last_tool(root, "preview_act")
        check("t1 e1 maps to t1 native element", act.get("arguments", {}).get("locator") == "scene-node=n-1" and act.get("arguments", {}).get("tabId") == "t1", str(act))

        before_act = count_tool(root, "preview_act")
        res = run(root, "click", "--tab", "default", "e1")
        expect_exit(res, 0, "default e1 stays valid across snapshots and find")
        check("tab-scoped stable ref dispatches once", count_tool(root, "preview_act") == before_act + 1, str(count_tool(root, "preview_act")))

        res = run(root, "kill")
        expect_exit(res, 0, "kill exits 0")
        check("daemon exits after kill", wait_until(lambda: not alive(read_pid(root)) or read_pid(root) == 0, 2.0))
    finally:
        kill_leftovers(root)


def scenario_real():
    print("\n== real dormer: empty page snapshot ==")
    root = new_root("real")
    try:
        res = run(root, "open", "about:blank", fake=False, timeout=30)
        expect_exit(res, 0, "real open about:blank exits 0")
        res = run(root, "snapshot", fake=False, timeout=30)
        expect_exit(res, 0, "real snapshot on about:blank exits 0")
        check("real empty page snapshot prints nothing", res.stdout == "", repr(res.stdout))
        res = run(root, "snapshot", "--raw", fake=False, timeout=30)
        expect_exit(res, 0, "real snapshot --raw exits 0")
        try:
            raw = json.loads(res.stdout)
        except Exception:
            raw = None
        check("real --raw is a JSON array", isinstance(raw, list), repr(res.stdout[:120]))
        res = run(root, "snapshot", "--json", fake=False, timeout=30)
        expect_exit(res, 0, "real snapshot --json exits 0")
        try:
            payload = json.loads(res.stdout)
        except Exception:
            payload = None
        check("real --json is a JSON object with nodes", isinstance(payload, dict) and isinstance(payload.get("nodes"), list), repr(res.stdout[:160]))
        res = run(root, "find", "nothing-here", fake=False, timeout=30)
        expect_exit(res, 7, "real find on empty page returns not_found exit 7")
        check("real find on empty page prints nothing to stdout", res.stdout == "" and "not_found" in res.stderr, repr(res.stderr))
        res = run(root, "kill", fake=False, timeout=30)
        expect_exit(res, 0, "real kill exits 0")
    finally:
        kill_leftovers(root)


def main():
    if not BKIT.exists():
        print(f"FAIL bkit binary not found at {BKIT}; run: blood build bkit.main --release -o build/bkit")
        return 1
    try:
        scenario_fake()
        scenario_real()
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
