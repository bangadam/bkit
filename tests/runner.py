#!/usr/bin/env python3
"""ADR-0009/0015: bkit run, expect, and the .bkit test runner."""

import argparse
import contextlib
import http.server
import json
import os
import pathlib
import secrets
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import urllib.parse

import defusedxml.ElementTree as ET
import load_gate
from engine_mode import MODE

ROOT = pathlib.Path(__file__).resolve().parent.parent


class Fixture(http.server.BaseHTTPRequestHandler):
    hits = {}
    received = b""

    def do_POST(self):
        Fixture.received = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        self.send("received")

    def log_message(self, format, *args):
        pass

    def send(self, body, headers=()):
        data = body.encode()
        self.send_response(200)
        for key, value in headers:
            self.send_header(key, value)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/login":
            return self.send('<div id=o>user</div>', [("Set-Cookie", "sid=1; Path=/")])
        if path == "/me":
            user = "sid=1" in (self.headers.get("Cookie") or "")
            return self.send(f'<div id=o>{"user" if user else "guest"}</div>')
        if path == "/prep":
            self.hits["prep"] = self.hits.get("prep", 0) + 1
            return self.send("<div id=o>prep</div>")
        if path == "/quote":
            return self.send('<div id=o>Hello "world" # not comment</div>')
        if path == "/input":
            return self.send('<input id=i value="initial"><div id=o>ready</div>')
        if path == "/shadow":
            return self.send('<div id=host></div><script>host.attachShadow({mode:"open"}).innerHTML="<p></p>";host.shadowRoot.querySelector("p").textContent=new URLSearchParams(location.search).get("value")</script>')
        if path == "/uppercase":
            return self.send('<input id=i oninput="this.value=this.value.toUpperCase();fetch(\'/verify-secret\',{method:\'POST\',body:this.value})"><div>ready</div>')
        if path == "/masked":
            return self.send('<input id=i type="' + 'pass' + 'word' + '"><div id=o>ready</div>')
        if path == "/role":
            return self.send('<button onclick="o.textContent=\'added\'">Tambah barang</button><div id=o>ready</div>')
        if path == "/counter":
            return self.send(
                "<script>window.clicks=0</script>"
                '<button id=b onclick="clicks++;o.textContent=clicks">B</button>'
                "<div id=o>0</div>"
            )
        if path == "/late":
            return self.send(
                "<div id=o>waiting</div><script>setTimeout(()=>{o.textContent='late'},500)</script>"
            )
        if path == "/never":
            return self.send("<div id=o>never</div>")
        return self.send("<div id=o>ok</div>")


SERVER = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
SERVER.daemon_threads = True
threading.Thread(target=SERVER.serve_forever, daemon=True).start()
U = f"http://127.0.0.1:{SERVER.server_port}"


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def run_cli(binary, args, directory, env=None, timeout=45):
    state = pathlib.Path(directory) / "s"
    state.mkdir(parents=True, exist_ok=True)
    full_env = dict(os.environ)
    full_env.update({"BKIT_STATE": str(state), "BKIT_SESSION": "qa"})
    full_env.update(env or {})
    started = time.monotonic()
    process = subprocess.Popen(
        [str(binary), *map(str, args)],
        cwd=directory,
        env=full_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    timed_out = False
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        os.killpg(process.pid, signal.SIGKILL)
        stdout, stderr = process.communicate()
    return {
        "args": list(map(str, args)),
        "rc": process.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "seconds": time.monotonic() - started,
        "timed_out": timed_out,
        "load": load_gate.short(),
    }


def cleanup(binary, directory):
    sessions = pathlib.Path(directory) / "s" / "sessions"
    if not sessions.is_dir():
        return
    for session in sessions.iterdir():
        if session.is_dir():
            run_cli(binary, ["-s", session.name, "kill"], directory, timeout=8)


def script(directory, name, lines):
    path = pathlib.Path(directory) / name
    path.write_text("\n".join(lines) + "\n")
    return path


def results_file(report):
    files = sorted(pathlib.Path(report).rglob("results.json"))
    require(len(files) == 1, f"expected one results.json under {report}, got {files}")
    return json.loads(files[0].read_text())


def junit_file(report):
    files = sorted(pathlib.Path(report).rglob("*.xml"))
    require(len(files) >= 1, f"expected JUnit XML under {report}, got {files}")
    return files[0]


def rows_of(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("cases", "results", "tests"):
            if isinstance(data.get(key), list):
                return data[key]
    raise AssertionError(f"cannot find case rows in results.json: {type(data)} {data}")


def outcome(row):
    for key in ("status", "result", "outcome", "passed"):
        if key in row:
            value = row[key]
            if isinstance(value, bool):
                return "pass" if value else "fail"
            return str(value).lower()
    raise AssertionError(f"case row has no outcome: {row}")


def by_name(report):
    return {str(row.get("name", row.get("case", ""))): outcome(row) for row in rows_of(results_file(report))}


def run_pass_and_fail(binary):
    directory = tempfile.mkdtemp(prefix="q", dir="/tmp")
    try:
        good = script(directory, "good.bkit", [
            f"open {U}/plain",
            'expect text "ok"',
            'expect selector "#o"',
            f"expect url {U}/plain",
        ])
        result = run_cli(binary, ["run", good], directory)
        require(result["rc"] == 0, f"passing run: {result}")

        bad = script(directory, "bad.bkit", [
            f"open {U}/plain",
            'expect text "not-present"',
            "eval document.title='MUST_NOT_RUN'",
        ])
        result = run_cli(binary, ["run", bad], directory)
        require(result["rc"] != 0, f"failing run claimed success: {result}")
        check = run_cli(binary, ["eval", "document.title"], directory)
        require(check["rc"] == 0 and json.loads(check["stdout"]) != "MUST_NOT_RUN",
                f"run did not stop at first failure: {check}")

        negated = script(directory, "not.bkit", [
            f"open {U}/plain",
            'expect text "absent" --not',
            f"expect url {U}/never --not",
            'expect selector "#missing" --not',
        ])
        result = run_cli(binary, ["run", negated], directory)
        require(result["rc"] == 0, f"negated expectations: {result}")
        existing = pathlib.Path(directory) / "existing.png"
        existing.write_bytes(b"must remain unchanged")
        overwrite = script(directory, "overwrite.bkit", [
            f"open {U}/plain",
            f"screenshot --filename {existing}",
        ])
        result = run_cli(binary, ["run", overwrite], directory)
        require(result["rc"] == 2 and existing.read_bytes() == b"must remain unchanged",
                f"run screenshot overwrote an existing file: {result}")
        wrong_not = script(directory, "wrong-not.bkit", [
            f"open {U}/plain",
            'expect text "ok" --not',
        ])
        result = run_cli(binary, ["run", wrong_not], directory)
        require(result["rc"] != 0, f"expect --not claimed success for present text: {result}")
    finally:
        cleanup(binary, directory)
        shutil.rmtree(directory, ignore_errors=True)


def run_parsing_and_secrets(binary):
    directory = tempfile.mkdtemp(prefix="q", dir="/tmp")
    secret = "qa-secret-" + secrets.token_hex(8)
    try:
        path = script(directory, "parse.bkit", [
            "# comment before commands",
            "open ${QA_BASE}/quote",
            "",
            "  # indented comment",
            'expect text \'Hello "world" # not comment\'',
            "expect selector #o",
        ])
        result = run_cli(binary, ["run", path], directory, env={"QA_BASE": U})
        require(result["rc"] == 0, f"quoting/comments/variable failed: {result}")

        missing = script(directory, "missing.bkit", [
            "open ${QA_MISSING_VAR}/plain",
            'expect text "ok"',
        ])
        result = run_cli(binary, ["run", missing], directory)
        require(result["rc"] != 0 and "QA_MISSING_VAR" in (result["stdout"] + result["stderr"]),
                f"missing variable not rejected clearly: {result}")
        empty = script(directory, "empty.bkit", [
            "open ${QA_EMPTY_VAR}/plain",
            'expect text "ok"',
        ])
        result = run_cli(binary, ["run", empty], directory, env={"QA_EMPTY_VAR": ""})
        require(result["rc"] != 0 and "QA_EMPTY_VAR" in (result["stdout"] + result["stderr"]),
                f"empty variable not rejected clearly: {result}")

        secret_run = script(directory, "secret.bkit", [
            f"open {U}/input",
            "fill #i ${QA_SECRET}",
            "expect selector #i",
        ])
        result = run_cli(binary, ["run", secret_run], directory, env={"QA_SECRET": secret})
        require(result["rc"] == 0, f"secret run failed: {result}")
        combined = result["stdout"] + result["stderr"]
        require(secret not in combined, f"secret leaked to run output: {result}")
        # ADR-0021: a secret must not be echoed even by eval. Verify exact bytes
        # at our own HTTP fixture instead of requiring the CLI to reveal them.
        Fixture.received = b""
        value = run_cli(binary, ["eval", "fetch('/verify-secret',{method:'POST',body:document.querySelector('#i').value}).then(r=>r.ok)"], directory)
        require(value["rc"] == 0 and Fixture.received == secret.encode(),
                "environment value was not actually filled")

        report = pathlib.Path(directory) / "report"
        secret_test = script(directory, "secret-test.bkit", [
            'case "secret stays private"',
            f"open {U}/input",
            "fill #i ${QA_SECRET}",
            "expect selector #i",
        ])
        result = run_cli(binary, ["test", secret_test, "--workers", "1", "--report", report],
                         directory, env={"QA_SECRET": secret})
        require(result["rc"] == 0, f"secret test failed: {result}")
        require(secret not in (result["stdout"] + result["stderr"]),
                f"secret leaked to test output: {result}")
        for path in pathlib.Path(report).rglob("*"):
            if path.is_file():
                require(secret not in path.read_text(errors="replace"),
                        f"secret leaked into report file {path}")
    finally:
        cleanup(binary, directory)
        shutil.rmtree(directory, ignore_errors=True)


def test_isolation_and_preparation(binary):
    directory = tempfile.mkdtemp(prefix="q", dir="/tmp")
    try:
        path = script(directory, "isolation.bkit", [
            f"goto {U}/prep",
            'case "login in first case"',
            f"open {U}/login",
            'expect text "user"',
            'case "second case starts empty"',
            f"open {U}/me",
            'expect text "guest"',
        ])
        Fixture.hits["prep"] = 0
        report = pathlib.Path(directory) / "r1"
        result = run_cli(binary, ["test", path, "--workers", "1", "--report", report], directory)
        require(result["rc"] == 0, f"isolation/preparation test failed: {result}")
        require(Fixture.hits.get("prep") == 2,
                f"shared preparation did not rerun once per case: {Fixture.hits}")
        require(set(by_name(report).values()) == {"pass"}, f"unexpected results: {by_name(report)}")

        Fixture.hits["prep"] = 0
        report4 = pathlib.Path(directory) / "r4"
        result = run_cli(binary, ["test", path, "--workers", "4", "--report", report4], directory)
        require(result["rc"] == 0, f"parallel isolation/preparation failed: {result}")
        require(Fixture.hits.get("prep") == 2,
                f"parallel preparation count wrong: {Fixture.hits}")
    finally:
        cleanup(binary, directory)
        shutil.rmtree(directory, ignore_errors=True)


def test_reports_failures_artifacts(binary):
    directory = tempfile.mkdtemp(prefix="q", dir="/tmp")
    try:
        path = script(directory, "mixed.bkit", [
            'case "passing case"',
            f"open {U}/plain",
            'expect text "ok"',
            'case "failing case"',
            f"open {U}/plain",
            'expect text "absent"',
            'case "no expect is failure"',
            f"open {U}/plain",
            "click #o",
        ])
        report = pathlib.Path(directory) / "report"
        result = run_cli(binary, ["test", path, "--workers", "1", "--report", report], directory)
        require(result["rc"] == 1, f"failed test exit code not 1: {result}")
        rows = by_name(report)
        require(rows.get("passing case") == "pass", f"passing case not pass: {rows}")
        require(rows.get("failing case") in ("fail", "failed"), f"failing case not fail: {rows}")
        require(rows.get("no expect is failure") in ("fail", "failed"),
                f"case without expect was not failed: {rows}")
        tree = ET.parse(junit_file(report))
        root = tree.getroot()
        assert root is not None
        require(root.tag in ("testsuite", "testsuites"), f"unexpected JUnit root {root.tag}")
        suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
        tests = sum(int(s.attrib.get("tests", 0)) for s in suites)
        failures = sum(int(s.attrib.get("failures", 0)) + int(s.attrib.get("errors", 0)) for s in suites)
        require(tests == 3 and failures >= 2, f"JUnit counts tests={tests} failures={failures}")
        files = [p for p in report.rglob("*") if p.is_file()]
        images = [p for p in files if p.suffix.lower() in (".png", ".jpeg", ".jpg")]
        require(images, f"no screenshot artifact for failed cases: {files}")
        names = " ".join(p.name.lower() + " " + p.parent.name.lower() for p in files)
        require("snapshot" in names and "console" in names and "request" in names,
                f"missing snapshot/console/request artifacts: {names}")
    finally:
        cleanup(binary, directory)
        shutil.rmtree(directory, ignore_errors=True)


def test_junit_escaping(binary):
    directory = tempfile.mkdtemp(prefix="q", dir="/tmp")
    try:
        names = [
            "less < than & ampersand",
            "line one\nline two",
        ]
        lines = []
        for name in names:
            lines += [f'case "{name}"', f"open {U}/plain", 'expect text "ok"']
        path = script(directory, "escape.bkit", lines)
        report = pathlib.Path(directory) / "report"
        result = run_cli(binary, ["test", path, "--workers", "1", "--report", report], directory)
        require(result["rc"] == 0, f"escaping test failed: {result}")
        root = ET.parse(junit_file(report)).getroot()
        assert root is not None
        xml_names = [node.attrib.get("name", "") for node in root.iter("testcase")]
        require(len(xml_names) == 2, f"wrong JUnit testcase count: {xml_names}")
        require(any("<" in name and "&" in name for name in xml_names),
                f"special characters not preserved: {xml_names}")
        require(any("\n" in name for name in xml_names),
                f"newline in case name not preserved: {xml_names}")
    finally:
        cleanup(binary, directory)
        shutil.rmtree(directory, ignore_errors=True)


def test_workers_same_results(binary):
    directory = tempfile.mkdtemp(prefix="q", dir="/tmp")
    try:
        path = script(directory, "workers.bkit", [
            f"goto {U}/prep",
            'case "one"',
            f"open {U}/plain",
            'expect text "ok"',
            'case "two"',
            f"open {U}/login",
            'expect text "user"',
            'case "three fails"',
            f"open {U}/plain",
            'expect text "missing"',
            'case "four has no expect"',
            f"open {U}/plain",
            "eval 1+1",
        ])
        outcomes = []
        codes = []
        for workers in (1, 4):
            report = pathlib.Path(directory) / f"w{workers}"
            result = run_cli(binary, ["test", path, "--workers", str(workers), "--report", report],
                             directory, timeout=60)
            codes.append(result["rc"])
            outcomes.append(by_name(report))
        require(codes == [1, 1], f"worker exit codes differ: {codes}")
        require(outcomes[0] == outcomes[1], f"workers 1 and 4 disagree: {outcomes}")
        require(outcomes[0] == {
            "one": "pass", "two": "pass", "three fails": "fail", "four has no expect": "fail"
        }, f"unexpected worker outcomes: {outcomes[0]}")
    finally:
        cleanup(binary, directory)
        shutil.rmtree(directory, ignore_errors=True)


def test_hanging_case(binary):
    directory = tempfile.mkdtemp(prefix="q", dir="/tmp")
    try:
        path = script(directory, "hang.bkit", [
            'case "hangs then times out"',
            f"open {U}/never",
            "wait text NEVER_PRESENT --timeout 800",
            'expect text "never"',
            'case "after hang"',
            f"open {U}/plain",
            'expect text "ok"',
        ])
        report = pathlib.Path(directory) / "report"
        result = run_cli(binary, ["test", path, "--workers", "1", "--report", report],
                         directory, timeout=20)
        require(not result["timed_out"], f"test runner hung on a hanging case: {result}")
        require(result["rc"] == 1, f"hanging case exit code not 1: {result}")
        rows = by_name(report)
        require(rows.get("hangs then times out") == "fail", f"hang not failed: {rows}")
        require(rows.get("after hang") == "pass", f"later case did not run after hang: {rows}")
    finally:
        cleanup(binary, directory)
        shutil.rmtree(directory, ignore_errors=True)


def engine_pids(directory, test_pid):
    """Find only engines started by this test process or its private state root."""
    state = pathlib.Path(directory) / "s"
    pids = set()
    for file in state.rglob("pid"):
        with contextlib.suppress(OSError, ValueError):
            pids.add(int(file.read_text().strip()))
    ps = subprocess.check_output(["ps", "-axo", "pid=,ppid=,command="], text=True)
    children = {}
    commands = {}
    for line in ps.splitlines():
        bits = line.strip().split(None, 2)
        if len(bits) < 2:
            continue
        pid, ppid = int(bits[0]), int(bits[1])
        children.setdefault(ppid, []).append(pid)
        commands[pid] = bits[2] if len(bits) > 2 else ""
    roots = set(pids) | {test_pid}
    seen = set()
    while roots:
        pid = roots.pop()
        if pid in seen:
            continue
        seen.add(pid)
        roots.update(children.get(pid, ()))
    found = []
    for pid in seen:
        command = commands.get(pid, "")
        if pathlib.Path(command.split()[0]).name == "dormer" if command else False:
            found.append(pid)
    return found


def test_engine_killed(binary):
    directory = tempfile.mkdtemp(prefix="q", dir="/tmp")
    try:
        path = script(directory, "killed.bkit", [
            'case "engine dies while waiting"',
            f"open {U}/never",
            "wait text NEVER_PRESENT --timeout 10000",
            'expect text "never"',
            'case "after engine death"',
            f"open {U}/plain",
            'expect text "ok"',
        ])
        report = pathlib.Path(directory) / "report"
        state = pathlib.Path(directory) / "s"
        state.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, BKIT_STATE=str(state), BKIT_SESSION="qa")
        started = time.monotonic()
        process = subprocess.Popen(
            [str(binary), "test", str(path), "--workers", "1", "--report", str(report)],
            cwd=directory, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, start_new_session=True,
        )
        killed = []
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and process.poll() is None and not killed:
            killed = engine_pids(directory, process.pid)
            if not killed:
                time.sleep(0.05)
        require(killed, f"did not find a private engine to kill; state files: {list(state.rglob('*'))}")
        for pid in killed:
            os.kill(pid, signal.SIGKILL)
        try:
            stdout, stderr = process.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            stdout, stderr = process.communicate()
            raise AssertionError("bkit test hung after engine SIGKILL") from None
        result = {"rc": process.returncode, "stdout": stdout, "stderr": stderr,
                  "seconds": time.monotonic() - started}
        require(result["rc"] != 0, f"engine-killed test claimed success: {result}")
        rows = by_name(report)
        require(rows.get("engine dies while waiting") in ("fail", "failed"),
                f"engine-killed case not reported failed: {rows}")
        require(rows.get("after engine death") in ("fail", "failed"),
                f"case after engine death claimed success: {rows}")
    finally:
        cleanup(binary, directory)
        shutil.rmtree(directory, ignore_errors=True)


def test_exit_codes(binary):
    directory = tempfile.mkdtemp(prefix="q", dir="/tmp")
    try:
        passing = script(directory, "ok.bkit", [
            'case "ok"',
            f"open {U}/plain",
            'expect text "ok"',
        ])
        result = run_cli(binary, ["test", passing, "--workers", "1",
                                  "--report", pathlib.Path(directory) / "ok"], directory)
        require(result["rc"] == 0, f"all-pass exit not 0: {result}")

        failing = script(directory, "fail.bkit", [
            'case "fails"',
            f"open {U}/plain",
            'expect text "missing"',
        ])
        result = run_cli(binary, ["test", failing, "--workers", "1",
                                  "--report", pathlib.Path(directory) / "fail"], directory)
        require(result["rc"] == 1, f"case-failure exit not 1: {result}")

        for name, lines in {
            "unknown-command.bkit": ['case "bad"', f"open {U}/plain", "not-a-command x", 'expect text "ok"'],
            "bad-quote.bkit": ['case "unterminated', f"open {U}/plain", 'expect text "ok"'],
            "empty.bkit": ["# no cases at all"],
        }.items():
            path = script(directory, name, lines)
            result = run_cli(binary, ["test", path, "--workers", "1",
                                      "--report", pathlib.Path(directory) / name], directory)
            require(result["rc"] == 2, f"invalid spec {name} exit not 2: {result}")
            bad_run = run_cli(binary, ["run", path], directory)
            require(bad_run["rc"] == 2, f"invalid run {name} exit not 2: {bad_run}")
        missing = run_cli(binary, ["test", pathlib.Path(directory) / "absent.bkit"], directory)
        require(missing["rc"] == 2, f"missing test file exit not 2: {missing}")
        missing_run = run_cli(binary, ["run", pathlib.Path(directory) / "absent.bkit"], directory)
        require(missing_run["rc"] == 2, f"missing run file exit not 2: {missing_run}")
    finally:
        cleanup(binary, directory)
        shutil.rmtree(directory, ignore_errors=True)


def test_role_quotes_and_diagnostics(binary):
    """ADR-0009 amendment: quotes inside words and actionable case failures."""
    directory = tempfile.mkdtemp(prefix="q", dir="/tmp")
    try:
        role = script(directory, "role.bkit", [
            'case "quoted role"', f"open {U}/role",
            'click role=button[name="Tambah barang"]', 'expect text "added"',
        ])
        report = pathlib.Path(directory) / "role-report"
        result = run_cli(binary, ["test", role, "--workers", "1", "--report", report], directory)
        require(result["rc"] == 0, f"embedded role quotes/spaces failed: {result}")
        require("stopped" not in result["stdout"], "worker cleanup polluted test stdout")

        failing = script(directory, "diagnostic.bkit", [
            'case "missing receipt"', f"open {U}/plain", 'expect text "MISSING_QA_VALUE" --timeout 800',
        ])
        report = pathlib.Path(directory) / "failure-report"
        result = run_cli(binary, ["test", failing, "--workers", "1", "--report", report], directory)
        require(result["rc"] == 1, f"expect failure exit: {result}")
        terminal = result["stdout"] + result["stderr"]
        data = json.dumps(results_file(report))
        xml = junit_file(report).read_text()
        for label, text in (("terminal", terminal), ("results.json", data), ("JUnit", xml)):
            require("3" in text and "expect" in text and "MISSING_QA_VALUE" in text,
                    label + " omitted line/command/sought value: " + text)
            require("800" in text and ("wait" in text.lower() or "timeout" in text.lower()),
                    label + " omitted expectation budget/reason: " + text)
        require("stopped" not in result["stdout"], "failed worker cleanup polluted stdout")

        typo = script(directory, "typo.bkit", [f"open {U}/plain", "clik #b"])
        result = run_cli(binary, ["run", typo], directory)
        text = result["stdout"] + result["stderr"]
        require(result["rc"] == 2 and "clik" in text and "click" in text and "2" in text,
                "unknown command omitted normal suggestion/line: " + str(result))
    finally:
        cleanup(binary, directory)
        shutil.rmtree(directory, ignore_errors=True)


def test_failure_screenshot_secrets(binary):
    """Visible environment values must never enter runner screenshot pixels."""
    directory = tempfile.mkdtemp(prefix="q", dir="/tmp")
    secret = "VISIBLE_PRIVATE_" + secrets.token_hex(10)
    try:
        for page, expect_image in (("input", False), ("masked", True)):
            report = pathlib.Path(directory) / (page + "-report")
            path = script(directory, page + ".bkit", [
                'case "private failure"', f"open {U}/{page}",
                "fill #i ${QA_SCREENSHOT_SECRET}", 'expect text "not-present" --timeout 500',
            ])
            result = run_cli(binary, ["test", path, "--workers", "1", "--report", report],
                             directory, env={"QA_SCREENSHOT_SECRET": secret})
            require(result["rc"] == 1, f"private failure exit: {result}")
            pngs = list(report.rglob("*.png"))
            require(bool(pngs) is expect_image, "screenshot presence violated secret guard: " + str(pngs))
            files = [p for p in report.rglob("*") if p.is_file()]
            text = "\n".join(p.read_text(errors="replace") for p in files if p.suffix != ".png")
            terminal = result["stdout"] + result["stderr"]
            require(secret not in terminal + text, "environment value leaked to report or terminal")
            if not expect_image:
                receipts = [json.loads(p.read_text()) for p in files if p.name == "screenshot.json"]
                require(receipts and all(r.get("code") == "screenshot_omitted" for r in receipts), "omitted screenshot missing structured receipt")
                reason = receipts[0].get("message", "")
                require(reason.startswith("screenshot omitted:") and "environment" in reason, "screenshot omission missing privacy reason: " + str(receipts))
                require(reason in terminal and reason in json.dumps(results_file(report)) and reason in junit_file(report).read_text(), "screenshot omission reason absent from terminal/JSON/JUnit")
                names = " ".join(p.name for p in files)
                require("snapshot" in names and "console" in names and "request" in names, "safe text failure artifacts were discarded")
    finally:
        cleanup(binary, directory)
        shutil.rmtree(directory, ignore_errors=True)


def test_shadow_and_changed_secret_screenshots(binary):
    """ADR-0015: shadow content and post-input taint survive formatting/clearing."""
    directory = tempfile.mkdtemp(prefix="q", dir="/tmp")
    secret = "VisiblePrivate_" + secrets.token_hex(10)
    try:
        variants = {
            "shadow": [f"open {U}/shadow?value=${{QA_SCREENSHOT_SECRET}}"],
            "uppercase": [f"open {U}/uppercase", "fill #i ${QA_SCREENSHOT_SECRET}"],
            "cleared": [f"open {U}/input", "fill #i ${QA_SCREENSHOT_SECRET}", 'eval "document.querySelector(\'#i\').value=\'\'"'],
            "env-eval": [f"open {U}/plain", 'eval "document.body.textContent=\'${QA_SCREENSHOT_SECRET}\'"', 'eval "document.body.textContent=\'cleared\'"'],
        }
        for name, commands in variants.items():
            report = pathlib.Path(directory) / (name + "-report")
            path = script(directory, name + ".bkit", ['case "private pixels"', *commands, 'expect text "absent" --timeout 400'])
            Fixture.received = b""
            result = run_cli(binary, ["test", path, "--workers", "1", "--report", report], directory, env={"QA_SCREENSHOT_SECRET": secret})
            require(result["rc"] == 1, "secret failure case exit: " + str(result))
            if name == "uppercase":
                require(Fixture.received == secret.upper().encode(), "fixture did not actually transform the input")
            require(not list(report.rglob("*.png")), name + " leaked environment-derived pixels")
            omission = list(report.rglob("screenshot.json"))
            require(omission and all("screenshot_omitted" in p.read_text() for p in omission), name + " missing screenshot omission receipt")
            combined = result["stdout"] + result["stderr"] + json.dumps(results_file(report)) + junit_file(report).read_text()
            require("screenshot omitted" in combined and secret not in combined, name + " omission not explained or secret printed")
    finally:
        cleanup(binary, directory)
        shutil.rmtree(directory, ignore_errors=True)


def test_screenshot_privacy_navigation_and_base_url(binary):
    """ADR-0015: document taint ends at navigation; URL configuration is safe."""
    directory = tempfile.mkdtemp(prefix="q", dir="/tmp")
    secret = "PrivateNavigation_" + secrets.token_hex(10)
    try:
        variants = {
            "navigation-clears": [f"open {U}/input", "fill #i ${QA_SCREENSHOT_SECRET}", f"goto {U}/plain"],
            "base-url-only": ["open ${QA_BASE}/input", "goto ${QA_BASE}/input", "fill #i harmless"],
        }
        for name, commands in variants.items():
            report = pathlib.Path(directory) / (name + "-report")
            path = script(directory, name + ".bkit", ['case "safe new document"', *commands, 'expect text "absent" --timeout 400'])
            result = run_cli(binary, ["test", path, "--workers", "1", "--report", report], directory,
                             env={"QA_SCREENSHOT_SECRET": secret, "QA_BASE": U})
            require(result["rc"] == 1, "safe page failure exit: " + str(result))
            pngs = list(report.rglob("*.png"))
            require(pngs and all(p.read_bytes().startswith(b"\x89PNG\r\n\x1a\n") for p in pngs), name + " incorrectly suppressed safe screenshot")
            text = result["stdout"] + result["stderr"] + json.dumps(results_file(report))
            require("screenshot omitted" not in text, name + " incorrectly marked safe document tainted")
            require(secret not in text, "previous-document environment value leaked")
    finally:
        cleanup(binary, directory)
        shutil.rmtree(directory, ignore_errors=True)


CASES = {
    "run-pass-fail-and-expect": run_pass_and_fail,
    "run-quoting-comments-variables-secrets": run_parsing_and_secrets,
    "test-isolation-and-preparation": test_isolation_and_preparation,
    "test-reports-artifacts": test_reports_failures_artifacts,
    "test-junit-escaping": test_junit_escaping,
    "test-workers-1-and-4": test_workers_same_results,
    "test-hanging-case": test_hanging_case,
    "test-engine-killed": test_engine_killed,
    "test-exit-codes": test_exit_codes,
    "test-role-quotes-and-diagnostics-ADR-0009-amendment": test_role_quotes_and_diagnostics,
    "test-failure-screenshot-secret-guard": test_failure_screenshot_secrets,
    "test-shadow-and-changed-secret-screenshot-guard": test_shadow_and_changed_secret_screenshots,
    "test-screenshot-privacy-navigation-and-base-url": test_screenshot_privacy_navigation_and_base_url,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", default=os.environ.get("BKIT_BIN", str(ROOT / "build/bkit")))
    parser.add_argument("--output", type=pathlib.Path, required=True)
    parser.add_argument("--only", choices=tuple(CASES))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, callback in CASES.items():
        if args.only and name != args.only:
            continue
        load_start = load_gate.full()
        status, note = "PASS", ""
        started = time.monotonic()
        try:
            callback(args.binary)
        except Exception as exc:
            status, note = "FAIL", f"{type(exc).__name__}: {exc}"
        load_end = load_gate.full()
        if status == "FAIL" and load_gate.timing_inconclusive(note, load_start, load_end):
            status = "INCONCLUSIVE"
        row = {
            "scenario": name,
            "engine": MODE,
            "status": status,
            "note": note,
            "seconds": round(time.monotonic() - started, 3),
            "load_start": load_start,
            "load_end": load_end,
        }
        rows.append(row)
        (args.output / (name + ".json")).write_text(json.dumps(row, indent=2))
        print(f"{status}: {name}: {note}", flush=True)
    (args.output / "summary.json").write_text(json.dumps(rows, indent=2))
    counts = {status: sum(row["status"] == status for row in rows)
              for status in ("PASS", "FAIL", "INCONCLUSIVE")}
    print(f"{MODE} counts: {counts}")
    return int(bool(counts["FAIL"] or counts["INCONCLUSIVE"]))


if __name__ == "__main__":
    raise SystemExit(main())
