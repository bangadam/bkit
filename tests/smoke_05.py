#!/usr/bin/env python3
"""Scoped smoke checks for ticket 05: action commands.

Two scenarios:

1. A fake `dormer` shim on PATH records every envelope, proving the exact `preview_act`
   arguments: native/DOM routing per command and flag, `type`/`fill` text+clear, the
   single follow-up `press_key Enter` envelope of `fill --submit`, `press` key/modifiers,
   relative upload names, and that rejected input never reaches the engine.
2. The real `dormer` engine with an HTTP loopback fixture proves effects on the page:
   default native click changes `#out`, `--dom` click works, CSS selector clicks need no
   snapshot, type/fill/fill --submit/select/scroll/hover/right-click/press change page
   state, upload lands from `--upload-root`, and invalid keys/paths/upload-root are local
   exit-2 failures.

Usage: python3 tests/smoke_05.py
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
ELEMENTS_FILE = os.environ.get("FAKE_ELEMENTS", "")


def read_elements():
    try:
        with open(ELEMENTS_FILE) as f:
            return json.load(f)
    except Exception:
        return []


def log_envelope(env):
    if LOG:
        with open(LOG, "a") as f:
            f.write(json.dumps({
                "id": env.get("id"),
                "name": env.get("name"),
                "arguments": env.get("arguments") or {},
            }) + "\n")


def handle(name, args, tabs):
    if name == "preview_open":
        tab = args.get("tabId") or "default"
        w = args.get("width") or 1024
        h = args.get("height") or 768
        url = args.get("url") or "about:blank"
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
        tabs.pop(tab, None)
        return {"closed": tab}
    if name == "scene_query":
        nodes = [dict(e, nodeKey=e["ref"], interactive=True) for e in read_elements()]
        within = args.get("within", "")
        if within.startswith("scene-node="):
            nodes = [e for e in nodes if e["nodeKey"] == within.split("=", 1)[1]]
        return {"nodes": nodes, "total": len(nodes), "truncated": False, "sceneId": "fake-scene"}
    if name == "preview_snapshot":
        tab = args.get("tabId") or "default"
        return {
            "tabId": tab, "url": tabs.get(tab, {}).get("url", ""), "title": "",
            "visibleText": "", "dom": "<html><body></body></html>",
            "consoleEntries": [], "networkEntries": [],
            "interactiveElements": read_elements(),
        }
    if name == "preview_act":
        tab = args.get("tabId") or "default"
        return {"value": True, "action": args.get("action"), "tabId": tab}
    if name == "preview_profiles":
        return {"removed": args.get("remove"), "profiles": []}
    return {"error": "Unknown tool: " + str(name), "code": "invalid_arguments"}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "list":
        tools = [{"_meta": {"version": 2, "capability": "web"}, "name": n} for n in WEB]
        # ADR-0011: this envelope fixture explicitly models the fill-capable engine.
        for tool in tools:
            if tool["name"] == "preview_act":
                tool["inputSchema"] = {"properties": {"action": {"enum": ["fill", "type", "press_key", "click"]}}}
        tools += [{"_meta": {"version": 2, "capability": "media"}, "name": n} for n in MEDIA]
        sys.stdout.write(json.dumps(tools) + "\n")
        sys.stdout.flush()
        return
    if len(sys.argv) <= 1 or sys.argv[1] != "session":
        sys.stderr.write("fake dormer: only `list` and `session` are supported\n")
        sys.exit(2)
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
        result = handle(env.get("name"), env.get("arguments") or {}, tabs)
        sys.stdout.write(json.dumps({"v": 2, "id": env.get("id"), "result": result}) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
'''

PAGE = """<!doctype html>
<html>
<head><meta charset="utf-8"><title>Actions</title></head>
<body>
  <button id="btn" aria-label="Click Me" onclick="setOut('clicked')">Go</button>
  <button id="btn2" aria-label="DOM Click" onclick="setOut('domclicked')">Dom</button>
  <button id="dbl" aria-label="Double" ondblclick="setOut('dblclicked')">Dbl</button>
  <input id="name" aria-label="Name" type="text"
    oninput="setOut('typed:' + this.value)"
    onkeydown="if (event.key === 'Enter') { setOut('submitted:' + this.value); } else { setOut('key:' + event.key + (event.shiftKey ? '+shift' : '')); }">
  <select id="pick" aria-label="Pick" onchange="setOut('selected:' + this.value)">
    <option value="a">Alpha</option>
    <option value="b">Beta</option>
  </select>
  <input id="file" aria-label="Upload" type="file" onchange="setOut('uploaded:' + (this.files[0] ? this.files[0].name : 'none'))">
  <span id="out" role="link" tabindex="0">idle</span>
  <span id="scrollout" role="slider" tabindex="0">scroll:0</span>
  <div id="hoverbox" role="button" tabindex="0" style="width:140px;height:44px;background:#ddd"
    onmouseover="setOut('hovered')" oncontextmenu="event.preventDefault(); setOut('context')">Hover</div>
  <div style="height:2400px">spacer</div>
  <script>
    function setOut(v) { document.getElementById('out').textContent = v; }
    window.addEventListener('scroll', function () {
      if (window.scrollY > 0) document.getElementById('scrollout').textContent = 'scroll:' + Math.round(window.scrollY);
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
    root = pathlib.Path(tempfile.mkdtemp(prefix=f"bk05-{tag}-", dir="/tmp"))
    ROOTS.append(root)
    return root


def make_env(root, fake=False):
    env = os.environ.copy()
    env["BKIT_STATE"] = str(root)
    env["BKIT_SESSION"] = "default"  # Explicit session; project defaults covered in agent.py (ADR-0021).
    if fake:
        env["PATH"] = str(FAKEBIN) + os.pathsep + env.get("PATH", "")
        env["FAKE_LOG"] = str(root / "fake.log")
        env["FAKE_ELEMENTS"] = str(root / "elements.json")
    return env


def run(root, *args, fake=False, timeout=30):
    # ADR-0021 point 5: keep action payload assertions explicit; reports covered in agent.py.
    if args and args[0] in {"open", "click", "dblclick", "hover", "right-click", "fill", "type", "press", "scroll", "select", "upload"}:
        args = (*args, "--no-report")
    return subprocess.run(
        [str(BKIT), *args],
        capture_output=True,
        text=True,
        env=make_env(root, fake=fake),
        timeout=timeout,
    )


def envelopes(root):
    p = root / "fake.log"
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]


def acts(root):
    return [e for e in envelopes(root) if e.get("name") == "preview_act"]


def last_act(root):
    found = acts(root)
    return found[-1]["arguments"] if found else {}


def last_tool(root, tool):
    found = [e for e in envelopes(root) if e.get("name") == tool]
    return found[-1]["arguments"] if found else {}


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


def snapshot_lines(root):
    res = run(root, "snapshot")
    if res.returncode != 0:
        return None, res
    return res.stdout.splitlines(), res


def out_text(lines):
    for line in lines or []:
        m = re.match(r'^e\d+ link "([^"]*)"$', line)
        if m:
            return m.group(1)
    return None


def scroll_offset(lines):
    for line in lines or []:
        m = re.match(r'^e\d+ slider "scroll:(\d+)"$', line)
        if m:
            return int(m.group(1))
    return None


def ref_for(lines, role, name):
    for line in lines or []:
        m = re.match(r'^(e\d+) ([a-z]+) "([^"]*)"', line)
        if m and m.group(2) == role and m.group(3) == name:
            return m.group(1)
    return None


def expect_out(root, want, label):
    lines, res = snapshot_lines(root)
    got = out_text(lines)
    return check(label, got == want, f"out={got!r} want={want!r}; snapshot={res.stdout!r} stderr={res.stderr!r}")


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


FAKE_HOME = pathlib.Path(tempfile.mkdtemp(prefix="bk05-fake-", dir="/tmp"))
ROOTS.append(FAKE_HOME)
FAKEBIN = FAKE_HOME / "bin"
FAKEBIN.mkdir()
_FAKE = FAKEBIN / "dormer"
_FAKE.write_text(FAKE_DORMER)
os.chmod(_FAKE, 0o700)


def scenario_fake():
    print("\n== fake engine: action routing, flags, envelopes ==")
    root = new_root("fake")
    (root / "elements.json").write_text(json.dumps([
        {"ref": "n-1", "role": "textbox", "name": "Name", "tag": "input", "disabled": False},
    ]))
    try:
        res = run(root, "open", "http://example.test/page", "--upload-root", str(root / "upload"), "--lock-origin", "http://example.test", fake=True)
        expect_exit(res, 0, "fake open with upload-root + lock-origin exits 0")
        op_args = last_tool(root, "preview_open")
        check("open sends uploadRoot from --upload-root", op_args.get("uploadRoot") == str(root / "upload"), str(op_args))
        check("open sends lockOrigin as an engine boolean true", op_args.get("lockOrigin") is True, str(op_args))

        res = run(root, "snapshot", fake=True)
        expect_exit(res, 0, "fake snapshot exits 0")
        check("fake textbox has ref e1", ref_for(res.stdout.splitlines(), "textbox", "Name") == "e1", res.stdout)

        # --- click / dblclick: native default, --dom forces DOM ---
        res = run(root, "click", "e1", fake=True)
        expect_exit(res, 0, "click e1 exits 0")
        a = last_act(root)
        check("click maps to action click", a.get("action") == "click", str(a))
        check("click defaults to native:true", a.get("native") is True, str(a))
        check("click e1 maps to scene-node", a.get("locator") == "scene-node=n-1", str(a))

        res = run(root, "click", "#css", "--dom", fake=True)
        expect_exit(res, 0, "click --dom exits 0")
        a = last_act(root)
        check("click --dom sends native:false", a.get("native") is False, str(a))
        check("click CSS selector passes through", a.get("locator") == "#css", str(a))

        res = run(root, "dblclick", "e1", fake=True)
        expect_exit(res, 0, "dblclick exits 0")
        a = last_act(root)
        check("dblclick maps to double_click and native:true", a.get("action") == "double_click" and a.get("native") is True, str(a))

        res = run(root, "dblclick", "e1", "--dom", fake=True)
        expect_exit(res, 0, "dblclick --dom exits 0")
        check("dblclick --dom sends native:false", last_act(root).get("native") is False, str(last_act(root)))

        # --- hover / right-click / scroll: DOM default, --native opts in ---
        res = run(root, "hover", "e1", fake=True)
        expect_exit(res, 0, "hover exits 0")
        a = last_act(root)
        check("hover maps to action hover with native:false default", a.get("action") == "hover" and a.get("native") is False, str(a))

        res = run(root, "hover", "e1", "--native", fake=True)
        expect_exit(res, 0, "hover --native exits 0")
        check("hover --native sends native:true", last_act(root).get("native") is True, str(last_act(root)))

        res = run(root, "right-click", "e1", fake=True)
        expect_exit(res, 0, "right-click exits 0")
        a = last_act(root)
        check("right-click maps to right_click with native:false default", a.get("action") == "right_click" and a.get("native") is False, str(a))

        res = run(root, "right-click", "e1", "--native", fake=True)
        expect_exit(res, 0, "right-click --native exits 0")
        check("right-click --native sends native:true", last_act(root).get("native") is True, str(last_act(root)))

        res = run(root, "scroll", "10", "20", fake=True)
        expect_exit(res, 0, "scroll 10 20 exits 0")
        a = last_act(root)
        check(
            "scroll maps to action scroll with deltaX/deltaY and native:false default",
            a.get("action") == "scroll" and a.get("deltaX") == 10 and a.get("deltaY") == 20 and a.get("native") is False,
            str(a),
        )

        res = run(root, "scroll", "0", "-30", "--native", fake=True)
        expect_exit(res, 0, "scroll --native with negative delta exits 0")
        a = last_act(root)
        check("scroll --native sends native:true and negative deltaY", a.get("native") is True and a.get("deltaY") == -30, str(a))

        # --- type: no locator vs ref locator, always native:false ---
        res = run(root, "type", "hello", fake=True)
        expect_exit(res, 0, "type TEXT exits 0")
        a = last_act(root)
        check(
            "type TEXT sends action type, text, no locator, native:false",
            a.get("action") == "type" and a.get("text") == "hello" and "locator" not in a and a.get("native") is False,
            str(a),
        )

        res = run(root, "type", "e1", "world", fake=True)
        expect_exit(res, 0, "type REF TEXT exits 0")
        a = last_act(root)
        check(
            "type REF TEXT sends locator + text",
            a.get("locator") == "scene-node=n-1" and a.get("text") == "world" and a.get("native") is False,
            str(a),
        )

        # `type` has no native path in the engine: asking for it must fail loudly, not be
        # silently downgraded to DOM (`--native` on type/fill is a usage error).
        before_type = len(acts(root))
        res = run(root, "type", "e1", "nope", "--native", fake=True)
        expect_exit(res, 2, "type --native is rejected as usage")
        check("ADR-0017: type --native explains unused option", "--native" in res.stderr and "not used by type" in res.stderr, res.stderr)
        check("type --native sends no preview_act envelope", len(acts(root)) == before_type, str(len(acts(root))))

        res = run(root, "fill", "e1", "nope", "--native", fake=True)
        expect_exit(res, 2, "fill --native is rejected as usage")
        check("fill --native sends no preview_act envelope", len(acts(root)) == before_type, str(len(acts(root))))

        # --- ADR-0013 amendment: fill is its own engine action; --submit appends Enter ---
        before = len(acts(root))
        res = run(root, "fill", "e1", "fresh", fake=True)
        expect_exit(res, 0, "fill exits 0")
        a = last_act(root)
        check(
            "fill sends action fill, clear:true, text and locator",
            a.get("action") == "fill" and a.get("clear") is True and a.get("text") == "fresh" and a.get("locator") == "scene-node=n-1",
            str(a),
        )
        check("fill without --submit sends one preview_act envelope", len(acts(root)) == before + 1, str(len(acts(root)) - before))

        before = len(acts(root))
        res = run(root, "fill", "e1", "sent", "--submit", fake=True)
        expect_exit(res, 0, "fill --submit exits 0")
        sent = acts(root)
        check("fill --submit sends exactly two preview_act envelopes", len(sent) == before + 2, str(len(sent) - before))
        check("fill --submit first envelope is clear fill", sent[-2]["arguments"].get("action") == "fill" and sent[-2]["arguments"].get("clear") is True, str(sent[-2]))
        check(
            "fill --submit second envelope is press_key Enter",
            sent[-1]["arguments"].get("action") == "press_key" and sent[-1]["arguments"].get("key") == "Enter",
            str(sent[-1]),
        )

        # --- press: key + modifiers ---
        res = run(root, "press", "Shift+Tab", fake=True)
        expect_exit(res, 0, "press Shift+Tab exits 0")
        a = last_act(root)
        check(
            "press Shift+Tab sends key Tab and modifiers Shift",
            a.get("action") == "press_key" and a.get("key") == "Tab" and a.get("modifiers") == "Shift",
            str(a),
        )

        res = run(root, "press", "Enter", fake=True)
        expect_exit(res, 0, "press Enter exits 0")
        a = last_act(root)
        check("press Enter sends key Enter without modifiers field", a.get("key") == "Enter" and "modifiers" not in a, str(a))

        before = len(envelopes(root))
        res = run(root, "press", "Return", fake=True)
        expect_exit(res, 2, "press unknown key exits 2")
        check("press unknown key names the whitelist", "Enter" in res.stderr and "ArrowDown" in res.stderr and "Return" in res.stderr, res.stderr)
        check("press unknown key sends no engine envelope", len(envelopes(root)) == before, str(len(envelopes(root)) - before))

        res = run(root, "press", "Enter", "--dom", fake=True)
        expect_exit(res, 2, "press --dom exits 2")
        check("ADR-0017: press --dom rejects unused option", "--dom" in res.stderr and "not used by press" in res.stderr, res.stderr)
        check("press --dom sends no engine envelope", len(envelopes(root)) == before, str(len(envelopes(root)) - before))

        # --- select ---
        res = run(root, "select", "e1", "b", fake=True)
        expect_exit(res, 0, "select exits 0")
        a = last_act(root)
        check(
            "select maps to select_option with locator and value",
            a.get("action") == "select_option" and a.get("locator") == "scene-node=n-1" and a.get("value") == "b",
            str(a),
        )

        # --- upload: relative name; rejected paths never reach the engine ---
        res = run(root, "upload", "e1", "letter.txt", fake=True)
        expect_exit(res, 0, "upload exits 0")
        a = last_act(root)
        check(
            "upload maps to upload_file with locator and relative path",
            a.get("action") == "upload_file" and a.get("locator") == "scene-node=n-1" and a.get("path") == "letter.txt",
            str(a),
        )

        before = len(envelopes(root))
        res = run(root, "upload", "e1", "../secret.txt", fake=True)
        expect_exit(res, 2, "upload with .. exits 2")
        check("upload .. stderr mentions upload-root and ..", "upload-root" in res.stderr and ".." in res.stderr, res.stderr)
        res = run(root, "upload", "e1", "sub/letter.txt", fake=True)
        expect_exit(res, 2, "upload with / exits 2")
        res = run(root, "upload", "e1", "/etc/passwd", fake=True)
        expect_exit(res, 2, "upload with absolute path exits 2")
        check("rejected uploads send no engine envelope", len(envelopes(root)) == before, str(len(envelopes(root)) - before))

        # --- open --upload-root rules ---
        before = len(envelopes(root))
        res = run(root, "open", "http://example.test/page", "--upload-root", str(root / "upload"), fake=True)
        expect_exit(res, 2, "open --upload-root without --lock-origin exits 2")
        check("upload-root rule mentions --lock-origin", "lock-origin" in res.stderr, res.stderr)
        check("rejected open sends no engine envelope", len(envelopes(root)) == before, str(len(envelopes(root)) - before))

        res = run(root, "open", "kit://app/index.html", "--upload-root", str(root / "upload"), fake=True)
        expect_exit(res, 0, "open kit://app/ --upload-root without --lock-origin is allowed (local root)")
    finally:
        kill_leftovers(root)


def scenario_real():
    print("\n== real dormer + HTTP loopback: actions land on the page ==")
    www = pathlib.Path(tempfile.mkdtemp(prefix="bk05-www-", dir="/tmp"))
    ROOTS.append(www)
    (www / "page.html").write_text(PAGE)
    (www / "hello.txt").write_text("hello upload")
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0),
        functools.partial(QuietHandler, directory=str(www)),
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{port}"
    page = origin + "/page.html"
    root = new_root("real")
    try:
        res = run(root, "open", page, "--upload-root", str(www), "--lock-origin", origin, timeout=40)
        expect_exit(res, 0, "real open with upload-root + lock-origin exits 0")

        # --- native click via CSS selector, no snapshot yet, changes #out ---
        res = run(root, "click", "#btn")
        expect_exit(res, 0, "click CSS selector exits 0 without a snapshot")
        expect_out(root, "clicked", "native click changes #out to clicked")

        # --- --dom click ---
        res = run(root, "click", "#btn2", "--dom")
        expect_exit(res, 0, "click --dom exits 0")
        expect_out(root, "domclicked", "click --dom changes #out to domclicked")

        # --- dblclick (native default, then --dom) ---
        res = run(root, "dblclick", "#dbl")
        expect_exit(res, 0, "dblclick exits 0")
        expect_out(root, "dblclicked", "dblclick changes #out to dblclicked")

        res = run(root, "dblclick", "#dbl", "--dom")
        expect_exit(res, 0, "dblclick --dom exits 0")
        expect_out(root, "dblclicked", "dblclick --dom changes #out to dblclicked")

        # --- type TEXT (current focus) and type REF TEXT ---
        res = run(root, "click", "#name")
        expect_exit(res, 0, "click input exits 0")
        res = run(root, "type", "hello")
        expect_exit(res, 0, "type TEXT exits 0")
        expect_out(root, "typed:hello", "type TEXT types into the focused input")

        lines, snap_res = snapshot_lines(root)
        name_ref = ref_for(lines, "textbox", "Name")
        check("snapshot exposes the Name textbox ref", name_ref is not None, repr(lines))
        res = run(root, "type", name_ref or "e0", " there")
        expect_exit(res, 0, "type REF TEXT exits 0")
        expect_out(root, "typed:hello there", "type REF TEXT appends to the element")

        # --- fill clears first ---
        lines, _ = snapshot_lines(root)
        name_ref = ref_for(lines, "textbox", "Name")
        res = run(root, "fill", name_ref or "e0", "fresh")
        expect_exit(res, 0, "fill REF TEXT exits 0")
        expect_out(root, "typed:fresh", "fill replaces the input value")

        # --- fill --submit adds Enter and changes page state ---
        lines, _ = snapshot_lines(root)
        name_ref = ref_for(lines, "textbox", "Name")
        res = run(root, "fill", name_ref or "e0", "final", "--submit")
        expect_exit(res, 0, "fill REF TEXT --submit exits 0")
        expect_out(root, "submitted:final", "fill --submit presses Enter after filling")

        # --- select changes value ---
        lines, _ = snapshot_lines(root)
        pick_ref = ref_for(lines, "combobox", "Pick")
        check("snapshot exposes the Pick combobox ref", pick_ref is not None, repr(lines))
        res = run(root, "select", pick_ref or "e0", "b")
        expect_exit(res, 0, "select REF VALUE exits 0")
        expect_out(root, "selected:b", "select changes the option and dispatches change")

        # --- hover DOM default, --native opt-in exits 0 ---
        res = run(root, "hover", "#hoverbox")
        expect_exit(res, 0, "hover exits 0")
        expect_out(root, "hovered", "hover default DOM path fires mouseover")

        res = run(root, "hover", "#hoverbox", "--native")
        expect_exit(res, 0, "hover --native exits 0")

        # --- right-click DOM default ---
        res = run(root, "right-click", "#hoverbox")
        expect_exit(res, 0, "right-click exits 0")
        expect_out(root, "context", "right-click default DOM path fires contextmenu")

        res = run(root, "right-click", "#hoverbox", "--native")
        expect_exit(res, 0, "right-click --native exits 0")

        # --- press whitelist and modifiers ---
        res = run(root, "click", "#name")
        expect_exit(res, 0, "focus input for press exits 0")
        res = run(root, "press", "Tab")
        expect_exit(res, 0, "press Tab exits 0")
        expect_out(root, "key:Tab", "press Tab delivers a Tab keydown")

        res = run(root, "click", "#name")
        expect_exit(res, 0, "refocus input for Shift+Tab exits 0")
        res = run(root, "press", "Shift+Tab")
        expect_exit(res, 0, "press Shift+Tab exits 0")
        expect_out(root, "key:Tab+shift", "press Shift+Tab delivers Shift with Tab")

        for key in ["Enter", "Escape", "Space", "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"]:
            res = run(root, "press", key)
            expect_exit(res, 0, f"press {key} is accepted")

        # --- press local rejections (no session needed) ---
        fresh = new_root("nokey")
        res = run(fresh, "press", "Return")
        expect_exit(res, 2, "press unknown key exits 2 even without a session")
        check("unknown key stderr lists allowed keys", "Enter" in res.stderr and "ArrowDown" in res.stderr and "Return" in res.stderr, res.stderr)
        res = run(fresh, "press", "Enter", "--dom")
        expect_exit(res, 2, "press --dom exits 2")
        check("ADR-0017: press --dom rejection names option", "--dom" in res.stderr and "not used by press" in res.stderr, res.stderr)

        # --- scroll (DOM default) ---
        res = run(root, "scroll", "0", "600")
        expect_exit(res, 0, "scroll 0 600 exits 0")
        lines, _ = snapshot_lines(root)
        offset = scroll_offset(lines)
        check("scroll moves the page down", offset is not None and offset > 0, f"offset={offset!r}; lines={lines!r}")

        # --- upload: rejected paths are local exit 2 ---
        res = run(root, "upload", "#file", "../secret.txt")
        expect_exit(res, 2, "upload ../secret.txt exits 2")
        if MODE == "PINNED":
            check("upload rejection explains upload-root", "upload-root" in res.stderr and ".." in res.stderr, res.stderr)
        else:
            # ADR-0013/0020/0021 preview_act.paths: the real upload-root boundary rejects it.
            check("upload rejection explains upload-root", "upload-root" in res.stderr, res.stderr)
        res = run(root, "upload", "#file", "sub/hello.txt")
        expect_exit(res, 2, "upload sub/path exits 2")
        res = run(root, "upload", "#file", "/etc/passwd")
        expect_exit(res, 2, "upload absolute path exits 2")

        # --- upload accepted from --upload-root, observed on the page ---
        lines, _ = snapshot_lines(root)
        file_ref = ref_for(lines, "textbox", "Upload")
        check("snapshot exposes the Upload file input ref", file_ref is not None, repr(lines))
        res = run(root, "upload", file_ref or "e0", "hello.txt", timeout=40)
        expect_exit(res, 0, "upload hello.txt exits 0")
        expect_out(root, "uploaded:hello.txt", "upload lands hello.txt from --upload-root")

        # --- --upload-root rules depend on engine capability (ADR-0013/0020/0021) ---
        fresh2 = new_root("noul")
        res = run(fresh2, "open", page, "--upload-root", str(www))
        if MODE == "PINNED":
            expect_exit(res, 2, "open --upload-root without --lock-origin exits 2")
            check("upload-root error mentions --lock-origin", "lock-origin" in res.stderr, res.stderr)
            check("rejected open starts no daemon", not sock_path(fresh2).exists())
        else:
            expect_exit(res, 0, "open --upload-root without --lock-origin exits 0 on a paths-capable engine")
            res = run(fresh2, "kill")
            expect_exit(res, 0, "kill after upload-root-only open exits 0")

        res = run(root, "kill")
        expect_exit(res, 0, "kill exits 0")
    finally:
        server.shutdown()
        server.server_close()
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
    print(f"\n{len(FAILURES)} failed, {PASSES} passed")
    if FAILURES:
        print("failed checks:")
        for name in FAILURES:
            print("  - " + name)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
