#!/usr/bin/env python3
"""Multi-tool CLI benchmark for bkit and similar browser automation CLIs.

Measures real CLI wall time (process spawn + IPC + engine/browser work) on one local
HTTP fixture. Tools compared: bkit, playwright-cli, agent-browser, chrome-devtools-axi.

No application source is modified. All sessions, state roots and screenshots live in
temporary directories under /tmp and are cleaned up (session close before rmtree).
"""

import argparse
import atexit
import contextlib
import http.server
import json
import os
import pathlib
import platform
import re
import shutil
import statistics
import struct
import subprocess
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
ALL_TOOLS = ["bkit", "playwright-cli", "agent-browser", "chrome-devtools-axi"]

EVAL_EXPR = 'document.querySelector("#i").value + "|" + document.querySelector("#n").textContent'
SEMANTICS_EXPR = (
    'JSON.stringify({i:document.querySelector("#i").value,'
    'n:document.querySelector("#n").textContent,'
    'c:document.querySelector("#c").checked,'
    's:document.querySelector("#s").value})'
)
LARGE_EVAL_EXPR = 'document.querySelectorAll("table tr").length'
LOOP_EVAL_EXPR = "1+1"

ROWS = "".join(
    f'<tr><td>row {i}</td><td><button id="b{i}">Btn {i}</button></td><td>value {i}</td></tr>'
    for i in range(300)
)
PAGES = {
    "/simple": """<!doctype html><html><head><meta charset="utf-8"><title>bench-simple</title></head><body>
<button id="btn" aria-label="Go" onclick="window.counter=(window.counter||0)+1;document.querySelector('#n').textContent=String(window.counter);document.querySelector('#out').textContent='clicked'">Go</button>
<input id="i" aria-label="Name"><input type="checkbox" id="c" aria-label="Check"><select id="s" aria-label="Select"><option value="a">A</option><option value="b">B</option></select>
<div id="n">0</div><div id="out">idle</div><p>READY</p>
<div style="height:1200px"></div></body></html>""",
    "/large": '<!doctype html><html><head><meta charset="utf-8"><title>bench-large</title></head><body>'
    "<p>READY LARGE</p><table>" + ROWS + "</table></body></html>",
}
OTHER = "<!doctype html><html><head><title>bench-other</title></head><body><p>other</p></body></html>"

ACTIVE = set()
ERRORS = []
_SEQUENCE = 0


class FixtureHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        body = PAGES.get(path, OTHER).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def start_fixture():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_port}"


def sha256(path):
    import hashlib

    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def summarize(values):
    v = sorted(values)
    n = len(v)
    if n == 0:
        return {"n": 0}

    def pct(q):
        if n == 1:
            return v[0]
        k = min(n - 1, max(0, int(round((q / 100.0) * (n - 1)))))
        return v[k]

    return {
        "n": n,
        "min": round(v[0], 2),
        "median": round(statistics.median(v), 2),
        "mean": round(statistics.mean(v), 2),
        "p95": round(pct(95), 2),
        "max": round(v[-1], 2),
    }


def png_info(path):
    p = pathlib.Path(path)
    if not p.is_file():
        return None
    data = p.read_bytes()
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    if data[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", data[16:24])
    if width <= 0 or height <= 0:
        return None
    return {"bytes": len(data), "width": width, "height": height}


def _decode_eval(candidate):
    value = candidate
    for _ in range(4):
        try:
            value = json.loads(value)
        except (ValueError, TypeError):
            return None
        if isinstance(value, dict):
            return value
    return None


def parse_eval_json(stdout):
    candidates = [stdout.strip()]
    candidates += [line.strip() for line in stdout.splitlines()]
    candidates += [
        line.split("result:", 1)[1].strip()
        for line in stdout.splitlines()
        if line.strip().startswith("result:")
    ]
    for candidate in candidates:
        if not candidate:
            continue
        parsed = _decode_eval(candidate)
        if parsed is not None:
            return parsed
    return None


def argv_for(tool, cmd, *, url=None, path=None, expr=None, text=None):
    """Logical command -> exact CLI argv for one tool. None means unsupported."""
    if tool == "chrome-devtools-axi" and cmd in ("check", "select", "goto", "reload", "status"):
        return None
    if cmd == "snapshot":
        return ["snapshot"]
    if cmd == "eval":
        return ["eval", expr if expr is not None else EVAL_EXPR]
    if cmd == "click":
        return ["click", "#btn"]
    if cmd == "fill":
        return ["fill", "#i", text if text is not None else "abc"]
    if cmd == "check":
        return ["check", "#c"]
    if cmd == "select":
        return ["select", "#s", "b"]
    if cmd == "press":
        return ["press", "Enter"]
    if cmd == "console":
        return ["console"]
    if cmd == "screenshot":
        if tool == "bkit":
            return ["screenshot", "--filename", str(path)]
        if tool == "playwright-cli":
            return ["screenshot", f"--filename={path}"]
        return ["screenshot", str(path)]
    if cmd == "goto":
        if tool in ("bkit", "playwright-cli"):
            return ["goto", url]
        if tool == "agent-browser":
            return ["open", url]
        return None
    if cmd == "reload":
        return None if tool == "chrome-devtools-axi" else ["reload"]
    if cmd == "resize":
        if tool == "agent-browser":
            return ["set", "viewport", "800", "600"]
        return ["resize", "800", "600"]
    if cmd == "requests":
        if tool == "agent-browser":
            return ["network", "requests"]
        if tool == "chrome-devtools-axi":
            return ["network"]
        return ["requests"]
    if cmd == "status":
        return ["status"] if tool == "bkit" else None
    raise ValueError("unknown logical command: " + cmd)


def supported(tool, cmd):
    if tool == "chrome-devtools-axi" and cmd in ("click", "fill"):
        return True  # measured as fresh snapshot + action
    return argv_for(tool, cmd, url="http://127.0.0.1:1/x", path="screenshot.png") is not None


def cda_uid(snapshot_output, cmd):
    if cmd == "click":
        pattern = r'uid=(\S+) button "Go"'
    else:
        pattern = r"uid=(\S+) textbox"
    match = re.search(pattern, snapshot_output)
    return match.group(1) if match else None


def _text(value):
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value


class ToolSession:
    def __init__(self, tool, tag, bkit_bin, engine_dir, fixture_url):
        global _SEQUENCE
        _SEQUENCE += 1
        self.tool = tool
        self.fixture_url = fixture_url
        self.dir = pathlib.Path(tempfile.mkdtemp(prefix=f"bench-{tool}-{tag}-", dir="/tmp"))
        self.suffix = f"bench{tool.replace('-', '')}{tag}{os.getpid()}{_SEQUENCE}"
        self._closed_cmd = False
        self.closed = False
        self._shot = 0
        self.errors = []
        if tool == "bkit":
            state = self.dir / "state"
            self.env = dict(os.environ, BKIT_STATE=str(state), BKIT_SESSION="bench")
            if engine_dir:
                self.env["PATH"] = str(engine_dir) + os.pathsep + self.env.get("PATH", "")
            self.base = [str(bkit_bin)]
        elif tool == "playwright-cli":
            self.env = dict(os.environ)
            self.base = ["playwright-cli", f"-s={self.suffix}"]
        elif tool == "agent-browser":
            self.env = dict(os.environ, AGENT_BROWSER_SESSION=self.suffix)
            self.base = ["agent-browser"]
        elif tool == "chrome-devtools-axi":
            self.env = dict(os.environ, CHROME_DEVTOOLS_AXI_SESSION=self.suffix)
            self.base = ["chrome-devtools-axi"]
        else:
            raise ValueError(tool)
        ACTIVE.add(self)

    def open_args(self, url):
        return ["open", url]

    def close_args(self):
        if self.tool == "bkit":
            return ["kill"]
        if self.tool == "chrome-devtools-axi":
            return ["stop"]
        return ["close"]

    def next_screenshot(self):
        self._shot += 1
        return self.dir / f"shot-{self._shot}.png"

    def run(self, argv, timeout=90):
        t0 = time.monotonic()
        timed_out = False
        try:
            proc = subprocess.run(
                self.base + argv,
                cwd=self.dir,
                env=self.env,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            rc, out, err = proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired as exc:
            rc, out, err, timed_out = 124, _text(exc.stdout), _text(exc.stderr), True
        ms = (time.monotonic() - t0) * 1000.0
        if timed_out or rc != 0:
            entry = {
                "tool": self.tool,
                "args": argv,
                "rc": rc,
                "timed_out": timed_out,
                "stdout_tail": out[-200:],
                "stderr_tail": err[-300:],
            }
            self.errors.append(entry)
            ERRORS.append(entry)
        return rc, out, err, ms

    def run_close(self):
        self._closed_cmd = True
        return self.run(self.close_args(), timeout=30)

    def close(self):
        if self._closed_cmd:
            return
        self._closed_cmd = True
        with contextlib.suppress(Exception):
            subprocess.run(
                self.base + self.close_args(),
                cwd=self.dir,
                env=self.env,
                capture_output=True,
                text=True,
                timeout=30,
            )

    def cleanup(self):
        if self.closed:
            return
        self.closed = True
        self.close()
        shutil.rmtree(self.dir, ignore_errors=True)
        ACTIVE.discard(self)

    def run_logical(self, cmd, *, url=None, expr=None, text=None):
        """Run one logical command. Returns a dict or None when unsupported."""
        if not supported(self.tool, cmd):
            return None
        if self.tool == "chrome-devtools-axi" and cmd in ("click", "fill"):
            rc1, out1, err1, ms1 = self.run(["snapshot"])
            if rc1 != 0:
                return {"ok": False, "ms": ms1, "rc": rc1, "out": out1, "err": err1, "combined": True}
            uid = cda_uid(out1, cmd)
            if uid is None:
                entry = {
                    "tool": self.tool,
                    "args": ["snapshot"],
                    "rc": 0,
                    "timed_out": False,
                    "stdout_tail": out1[-200:],
                    "stderr_tail": "could not parse @uid for " + cmd,
                }
                self.errors.append(entry)
                ERRORS.append(entry)
                return {"ok": False, "ms": ms1, "rc": 0, "out": out1, "err": "uid parse failed", "combined": True}
            action = [cmd, f"@{uid}"] + ([text if text is not None else "abc"] if cmd == "fill" else [])
            rc2, out2, err2, ms2 = self.run(action)
            return {
                "ok": rc1 == 0 and rc2 == 0,
                "ms": ms1 + ms2,
                "rc": rc2,
                "out": out2,
                "err": err2,
                "combined": True,
            }
        path = self.next_screenshot() if cmd == "screenshot" else None
        argv = argv_for(self.tool, cmd, url=url, path=path, expr=expr, text=text)
        rc, out, err, ms = self.run(argv)
        return {
            "ok": rc == 0,
            "ms": ms,
            "rc": rc,
            "out": out,
            "err": err,
            "combined": False,
            "path": str(path) if path else None,
        }


def alternate_order(tools, index):
    return list(tools) if index % 2 == 0 else list(reversed(tools))


def measure_cold(tools, args, simple_url, cold_n):
    out = {}
    for tool in tools:
        out[tool] = {"open": [], "close": []}
    for i in range(cold_n):
        for tool in alternate_order(tools, i):
            session = ToolSession(tool, f"cold{i}", args.bkit_path, args.engine_dir, simple_url)
            try:
                _, _, _, ms_open = session.run(session.open_args(simple_url))
                out[tool]["open"].append(ms_open)
                _, _, _, ms_close = session.run_close()
                out[tool]["close"].append(ms_close)
            finally:
                session.cleanup()
    return {
        tool: {"open": summarize(out[tool]["open"]), "close": summarize(out[tool]["close"])}
        for tool in tools
    }


WARM_COMMANDS = [
    "snapshot",
    "eval",
    "click",
    "fill",
    "check",
    "select",
    "press",
    "requests",
    "console",
    "screenshot",
    "goto",
    "reload",
    "resize",
    "status",
]


def measure_warm(tools, args, simple_url):
    sessions = {}
    results = {}
    try:
        for tool in tools:
            session = ToolSession(tool, "warm", args.bkit_path, args.engine_dir, simple_url)
            session.run(session.open_args(simple_url))
            sessions[tool] = session
        for cmd in WARM_COMMANDS:
            active_tools = [t for t in tools if supported(t, cmd)]
            if not active_tools:
                continue
            for tool in active_tools:
                for _ in range(args.warmups):
                    sessions[tool].run_logical(cmd, url=simple_url)
            samples = {tool: [] for tool in active_tools}
            for i in range(args.warm_n):
                for tool in alternate_order(active_tools, i):
                    res = sessions[tool].run_logical(cmd, url=simple_url)
                    samples[tool].append(res["ms"])
            results[cmd] = {tool: summarize(samples[tool]) for tool in active_tools}
    finally:
        for session in sessions.values():
            session.cleanup()
    return results


def measure_large(tools, args, large_url):
    sessions = {}
    results = {"snapshot": {}, "eval": {}}
    try:
        for tool in tools:
            session = ToolSession(tool, "large", args.bkit_path, args.engine_dir, large_url)
            session.run(session.open_args(large_url))
            sessions[tool] = session
        for cmd in ("snapshot", "eval"):
            for tool in tools:
                for _ in range(args.warmups):
                    sessions[tool].run_logical(cmd, expr=LARGE_EVAL_EXPR)
            samples = {tool: [] for tool in tools}
            for i in range(args.large_n):
                for tool in alternate_order(tools, i):
                    res = sessions[tool].run_logical(cmd, expr=LARGE_EVAL_EXPR)
                    samples[tool].append(res["ms"])
            results[cmd] = {tool: summarize(samples[tool]) for tool in tools}
    finally:
        for session in sessions.values():
            session.cleanup()
    return results


def workflow_once(tool, args, simple_url):
    session = ToolSession(tool, "wf", args.bkit_path, args.engine_dir, simple_url)
    total = 0.0
    steps = []
    try:
        step_plan = [
            ("open", {}),
            ("snapshot", {}),
            ("fill", {"text": "hello"}),
            ("click", {}),
            ("press", {}),
            ("eval", {"expr": EVAL_EXPR}),
            ("console", {}),
            ("requests", {}),
            ("screenshot", {}),
            ("resize", {}),
            ("close", {}),
        ]
        for name, kwargs in step_plan:
            if name == "open":
                rc, out, err, ms = session.run(session.open_args(simple_url))
                ok = rc == 0
            elif name == "close":
                rc, out, err, ms = session.run_close()
                ok = rc == 0
            else:
                res = session.run_logical(name, url=simple_url, **kwargs)
                ok = bool(res and res["ok"])
                ms = res["ms"] if res else 0.0
            total += ms
            steps.append({"step": name, "ok": ok, "ms": round(ms, 2)})
    finally:
        session.cleanup()
    return total, steps


def measure_workflow(tools, args, simple_url):
    results = {}
    details = {}
    for tool in tools:
        samples = []
        step_log = []
        for _ in range(args.workflow_n):
            total, steps = workflow_once(tool, args, simple_url)
            samples.append(total)
            step_log.append(steps)
        results[tool] = summarize(samples)
        details[tool] = step_log
    return results, details


def measure_loop(tools, args, simple_url):
    results = {}
    for tool in tools:
        session = ToolSession(tool, "loop", args.bkit_path, args.engine_dir, simple_url)
        try:
            session.run(session.open_args(simple_url))
            for _ in range(args.warmups):
                session.run_logical("eval", expr=LOOP_EVAL_EXPR)
            per_call = []
            t0 = time.monotonic()
            for _ in range(args.loop_n):
                res = session.run_logical("eval", expr=LOOP_EVAL_EXPR)
                per_call.append(res["ms"] if res else 0.0)
            total_ms = (time.monotonic() - t0) * 1000.0
            results[tool] = {
                "n": args.loop_n,
                "total_ms": round(total_ms, 2),
                "per_call": summarize(per_call),
            }
        finally:
            session.cleanup()
    return results


def measure_semantics(tools, args, simple_url):
    results = {}
    for tool in tools:
        session = ToolSession(tool, "sem", args.bkit_path, args.engine_dir, simple_url)
        try:
            rc, out, err, _ = session.run(session.open_args(simple_url))
            all_rc_zero = rc == 0
            steps = [{"step": "open", "ok": rc == 0}]
            for name, kwargs in (
                ("fill", {"text": "hello"}),
                ("click", {}),
                ("check", {}),
                ("select", {}),
            ):
                if name in ("check", "select") and tool == "chrome-devtools-axi":
                    steps.append({"step": name, "ok": True, "skipped": True})
                    continue
                res = session.run_logical(name, **kwargs)
                ok = bool(res and res["ok"])
                all_rc_zero = all_rc_zero and ok
                steps.append({"step": name, "ok": ok})
            res = session.run_logical("eval", expr=SEMANTICS_EXPR)
            all_rc_zero = all_rc_zero and bool(res and res["ok"])
            parsed = parse_eval_json(res["out"]) if res else None
            steps.append({"step": "eval", "ok": parsed is not None})
            res = session.run_logical("screenshot")
            png = png_info(res["path"]) if res and res["ok"] and res.get("path") else None
            all_rc_zero = all_rc_zero and bool(res and res["ok"])
            steps.append({"step": "screenshot", "ok": png is not None})
            session.run_close()

            checks: dict[str, object] = {"i": "hello", "n": "1"}
            if tool != "chrome-devtools-axi":
                checks["c"] = True
                checks["s"] = "b"
            effects = {}
            effects_ok = parsed is not None
            for key, expected in checks.items():
                actual = parsed.get(key) if parsed else None
                effects[key] = {"expected": expected, "actual": actual, "ok": actual == expected}
                if actual != expected:
                    effects_ok = False
            results[tool] = {
                "all_rc_zero": all_rc_zero,
                "effects_ok": effects_ok,
                "effects": effects,
                "parsed": parsed,
                "screenshot_png": png is not None,
                "screenshot": png,
                "steps": steps,
                "supported_checks": list(checks.keys()),
            }
        finally:
            session.cleanup()
    return results


def engine_display(engine_dir):
    return (engine_dir / "dormer").name if engine_dir else "none"


def display_path(path):
    resolved = pathlib.Path(path).resolve()
    try:
        return str(resolved.relative_to(ROOT))
    except ValueError:
        return resolved.name


def tool_meta(tool, args):
    entry = {"name": tool}
    exe = args.bkit_path if tool == "bkit" else shutil.which(tool)
    if not exe:
        entry["binary"] = None
        return entry
    resolved = pathlib.Path(exe).resolve()
    entry["binary"] = pathlib.Path(exe).name
    entry["resolved_binary"] = resolved.name
    try:
        proc = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=20)
        entry["version"] = (proc.stdout or proc.stderr).strip().splitlines()[0] if (proc.stdout or proc.stderr).strip() else ""
    except Exception as exc:
        entry["version"] = f"error: {exc}"
    if resolved.is_file():
        entry["bytes"] = resolved.stat().st_size
        entry["sha256"] = sha256(resolved)
    return entry


def build_meta(tools, args, simple_url, large_url, load_start, load_end):
    bkit_path = pathlib.Path(args.bkit_path)
    engine_binary = pathlib.Path(args.engine_dir) / "dormer" if args.engine_dir else None
    meta = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "node": _node_version(),
        "load_avg_start": [round(x, 2) for x in load_start],
        "load_avg_end": [round(x, 2) for x in load_end],
        "fixture": {"simple": simple_url + "/simple", "large": large_url + "/large"},
        "bkit_binary": {
            "name": bkit_path.name,
            "bytes": bkit_path.stat().st_size if bkit_path.is_file() else None,
            "sha256": sha256(bkit_path) if bkit_path.is_file() else None,
        },
        "engine_binary": (
            {
                "name": engine_binary.name,
                "bytes": engine_binary.stat().st_size if engine_binary.is_file() else None,
                "sha256": sha256(engine_binary) if engine_binary.is_file() else None,
            }
            if engine_binary
            else None
        ),
        "tools": {tool: tool_meta(tool, args) for tool in tools},
        "settings": {
            "cold_n": args.cold_n,
            "warm_n": args.warm_n,
            "warmups": args.warmups,
            "large_n": args.large_n,
            "workflow_n": args.workflow_n,
            "loop_n": args.loop_n,
            "warm_commands": WARM_COMMANDS,
            "eval_expr": EVAL_EXPR,
            "large_eval_expr": LARGE_EVAL_EXPR,
            "loop_eval_expr": LOOP_EVAL_EXPR,
            "semantics_expr": SEMANTICS_EXPR,
            "workflow_steps": [
                "open",
                "snapshot",
                "fill #i hello",
                "click #btn",
                "press Enter",
                "eval " + EVAL_EXPR,
                "console",
                "requests/network",
                "screenshot",
                "resize 800 600",
                "close",
            ],
        },
        "command_mapping": {
            tool: {
                cmd: argv_for(tool, cmd, url="$URL", path="$PNG", expr="$EXPR", text="$TEXT")
                for cmd in WARM_COMMANDS
            }
            for tool in tools
        },
        "notes": {
            "chrome-devtools-axi": (
                "click and fill are measured as a fresh snapshot plus the action, because "
                "chrome-devtools-axi requires @uid refs from the latest snapshot. It has no "
                "check, select, goto, reload or status command. requests maps to `network`."
            ),
            "agent-browser": "goto maps to `open <url>`, requests maps to `network requests`, resize maps to `set viewport 800 600`.",
            "playwright-cli": "screenshot uses `--filename=PATH`; goto/reload/resize are native commands.",
            "bkit": "screenshot uses `--filename PATH`; close maps to `kill`; status exists only in bkit.",
        },
    }
    return meta


def _node_version():
    exe = shutil.which("node")
    if not exe:
        return None
    try:
        return subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return None


def fmt_stats(s):
    if not s or s.get("n", 0) == 0:
        return "—"
    return f"med {s['median']:.1f} p95 {s['p95']:.1f} mean {s['mean']:.1f} min {s['min']:.1f} max {s['max']:.1f} (n={s['n']})"


def print_results(results, tools):
    print("\n== COLD OPEN (fresh session) ==")
    for tool in tools:
        data = results["cold_open"][tool]
        print(f"{tool:22s} open : {fmt_stats(data['open'])}")
        print(f"{'':22s} close: {fmt_stats(data['close'])}")

    print("\n== WARM COMMANDS ==")
    print(f"{'command':10s} {'tool':22s} {'label':26s} median     p95        mean       min        max")
    for cmd in WARM_COMMANDS:
        row = results["warm_commands"].get(cmd)
        if not row:
            continue
        for tool in tools:
            if tool not in row:
                print(f"{cmd:10s} {tool:22s} {'—':26s} —")
                continue
            s = row[tool]
            label = f"{cmd} (snapshot+{cmd})" if tool == "chrome-devtools-axi" and cmd in ("click", "fill") else cmd
            print(
                f"{cmd:10s} {tool:22s} {label:26s} "
                f"{s['median']:8.1f} {s['p95']:8.1f} {s['mean']:8.1f} {s['min']:8.1f} {s['max']:8.1f}"
            )

    print("\n== LARGE PAGE (300 rows, 300 buttons) ==")
    for cmd in ("snapshot", "eval"):
        for tool in tools:
            s = results["large_page"][cmd][tool]
            print(f"{cmd:10s} {tool:22s} {fmt_stats(s)}")

    print("\n== WORKFLOW (fresh session) ==")
    for tool in tools:
        print(f"{tool:22s} {fmt_stats(results['workflow'][tool])}")

    print("\n== LOOP (sequential evals) ==")
    for tool in tools:
        data = results["loop_evals"][tool]
        print(f"{tool:22s} total {data['total_ms']:.1f} ms | per-call {fmt_stats(data['per_call'])}")

    print("\n== SEMANTICS ==")
    print(json.dumps(results["semantics"], indent=1))

    print("\n== META ==")
    print(json.dumps(results["meta"], indent=1))

    if results["errors"]:
        print(f"\nERRORS: {len(results['errors'])}")
        for error in results["errors"][:20]:
            print(json.dumps(error))
    else:
        print("\nERRORS: 0")


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bkit", default=str(ROOT / "build/bkit"), help="path to the bkit binary (default: build/bkit)")
    parser.add_argument("--engine", help="directory containing a `dormer` executable, prepended to PATH for bkit sessions")
    parser.add_argument("--out", default=str(ROOT / "benchmarks/results.json"), help="results JSON path")
    parser.add_argument("--tools", default=",".join(ALL_TOOLS), help="comma-separated tools to run")
    parser.add_argument("--cold-n", type=int, default=5)
    parser.add_argument("--warm-n", type=int, default=15)
    parser.add_argument("--warmups", type=int, default=2)
    parser.add_argument("--large-n", type=int, default=8)
    parser.add_argument("--workflow-n", type=int, default=5)
    parser.add_argument("--loop-n", type=int, default=150)
    args = parser.parse_args(argv)
    args.tools = [t.strip() for t in args.tools.split(",") if t.strip()]
    for tool in args.tools:
        if tool not in ALL_TOOLS:
            parser.error("unknown tool: " + tool)
    args.bkit_path = pathlib.Path(args.bkit).resolve()
    if not args.bkit_path.is_file():
        parser.error(f"bkit binary not found: {args.bkit_path}")
    if args.engine:
        args.engine_dir = pathlib.Path(args.engine).resolve()
        if not (args.engine_dir / "dormer").is_file():
            parser.error(f"--engine directory has no dormer executable: {args.engine_dir}")
    else:
        args.engine_dir = None
    return args


def cleanup_active():
    for session in list(ACTIVE):
        with contextlib.suppress(Exception):
            session.cleanup()


def main(argv=None):
    atexit.register(cleanup_active)
    args = parse_args(sys.argv[1:] if argv is None else argv)
    load_start = os.getloadavg()
    server, base_url = start_fixture()
    simple_url = base_url + "/simple"
    large_url = base_url + "/large"
    tools = args.tools
    print("bkit CLI benchmark")
    print(f"tools: {', '.join(tools)}")
    print(f"bkit: {args.bkit_path.name}")
    print(f"engine: {engine_display(args.engine_dir)}")
    print(f"fixture: {base_url}")
    print(f"settings: cold_n={args.cold_n} warm_n={args.warm_n} warmups={args.warmups} large_n={args.large_n} workflow_n={args.workflow_n} loop_n={args.loop_n}")
    sys.stdout.flush()
    try:
        results = {}
        print("cold open...", flush=True)
        results["cold_open"] = measure_cold(tools, args, simple_url, args.cold_n)
        print("warm commands...", flush=True)
        results["warm_commands"] = measure_warm(tools, args, simple_url)
        print("large page...", flush=True)
        results["large_page"] = measure_large(tools, args, large_url)
        print("workflow...", flush=True)
        results["workflow"], results["workflow_steps"] = measure_workflow(tools, args, simple_url)
        print("loop evals...", flush=True)
        results["loop_evals"] = measure_loop(tools, args, simple_url)
        print("semantics...", flush=True)
        results["semantics"] = measure_semantics(tools, args, simple_url)
    finally:
        cleanup_active()
        server.shutdown()
        server.server_close()
    load_end = os.getloadavg()
    results["meta"] = build_meta(tools, args, base_url, base_url, load_start, load_end)
    results["errors"] = ERRORS
    out_path = pathlib.Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, indent=2) + "\n")
    print_results(results, tools)
    print(f"\nresults: {display_path(out_path)}")
    semantics_ok = all(
        entry["all_rc_zero"] and entry["effects_ok"] and entry["screenshot_png"]
        for entry in results["semantics"].values()
    )
    ok = not ERRORS and semantics_ok
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
