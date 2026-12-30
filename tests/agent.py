#!/usr/bin/env python3
"""ADR-0021 agent regressions. Later-step requirements are PENDING, never PASS.

Each context-table row and each already-good invariant has its own named case.
Run --only NAME to isolate a case; --rounds defaults to the required 24 cold-open
rounds. Receipts stay outside the repository under --output. These are authored
QA checks, not an independent verifier's attestation or the manual model trial.
"""

import argparse
import ast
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
from concurrent.futures import ThreadPoolExecutor

import load_gate
from action_wait import CASES as ACTION_CASES
from page_read import CASES as PAGE_CASES
from parity import PAGES, ROOT, Driver, U
from repair_regressions import CASES as REPAIR_CASES
from round4_regressions import CASES as ROUND4_CASES
from safety_regressions import CASES as SAFETY_CASES

PAGES["sensitive-field"] = '<input id=p type=text><button>Save</button>'
PAGES["secret-url"] = "<h1>last page</h1>"
PAGES["sensitive-password"] = '<input id=p type=password><button>Save</button>'

# All ten context rows, followed by all four "already good" invariants.
PENDING = {}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def success(k, *args):
    r = k.go(list(args))
    require(r["rc"] == 0, f"{args}: exit {r['rc']}: {r['stderr']}")
    return r


def fixture_engine(k):
    """Reuse the existing deterministic engine-death fixture without importing its suite."""
    tree = ast.parse((ROOT / "tests/acceptance.py").read_text())
    source = next(
        ast.literal_eval(n.value)
        for n in tree.body
        if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "FAKE_DORMER" for t in n.targets)
    )
    directory = k.d / "bin"
    directory.mkdir()
    executable = directory / "dormer"
    source = source.replace(
        'if mode == "error_policy" and name == "preview_status":',
        'if mode == "rejected_act" and name == "preview_act":\n            send({"error": "Blocked by policy", "code": "policy", "outcome": "rejected"})\n            continue\n        if mode == "error_policy" and name == "preview_status":',
    )
    executable.write_text(source)
    executable.chmod(0o700)
    k.env["PATH"] = str(directory) + os.pathsep + k.env.get("PATH", "")
    k.env["FAKE_MODE_FILE"] = str(k.d / "mode")
    (k.d / "mode").write_text("normal")


def project_sessions(k, rounds):
    k.env.pop("BKIT_SESSION", None)
    first = k.d / "one"
    second = k.d / "two"
    for directory in (first, second):
        directory.mkdir()
        (directory / ".git").mkdir()
    original = k.d
    k.d = first
    a = success(k, "open", U + "/plain")
    k.d = second
    b = success(k, "open", U + "/plain")
    names = [re.search(r"^session:\s+(\S+)", r["stdout"], re.M) for r in (a, b)]
    try:
        require(all(names), "open must report session names")
        assert names[0] is not None and names[1] is not None
        require(
            names[0].group(1) != names[1].group(1),
            "different project folders shared a session",
        )
        success(k, "kill")
        k.d = first
        require(
            k.value("document.title") == "plain", "killing second project killed first"
        )
        nested = first / "nested"
        nested.mkdir()
        k.d = nested
        joined = success(k, "open", U + "/plain")
        require(
            names[0].group(1) in joined["stdout"] and "joined" in joined["stdout"],
            "nested directory did not join project session",
        )
    finally:
        for directory in (first, second):
            k.d = directory
            k.go(["kill"])
        k.d = original


def cold_open(k, rounds):
    for round_no in range(rounds):
        with ThreadPoolExecutor(8) as pool:
            opened = list(pool.map(lambda _: k.go(["open", U + "/plain"]), range(8)))
        require(
            all(r["rc"] == 0 for r in opened), f"round {round_no + 1}: cold open failed"
        )
        tabs = success(k, "tabs")
        require(
            len(tabs["stdout"].splitlines()) == 8,
            f"round {round_no + 1}: expected exactly eight tabs: {tabs['stdout']}",
        )
        success(k, "kill")


def json_errors(k, rounds):
    for args, exit_code, code in [
        (["goto", "x", "junk"], 2, "usage"),
        (["tab-list"], 2, "usage"),
        (["status"], 3, "no_session"),
    ]:
        r = k.go(["--json", *args])
        payload = json.loads(r["stdout"])
        require(
            r["rc"] == exit_code and payload["ok"] is False and payload["code"] == code,
            str(r),
        )
        require(
            payload["effect"] == "none" and isinstance(payload["next"], str),
            "missing safe retry metadata",
        )
    fixture_engine(k)
    success(k, "open", "http://fake.test/")
    (k.d / "mode").write_text("error_policy")
    r = k.go(["--json", "status"])
    payload = json.loads(r["stdout"])
    require(
        r["rc"] == 4 and payload["code"] == "policy" and payload["effect"] == "unknown",
        str(r),
    )
    (k.d / "mode").write_text("rejected_act")
    r = k.go(["--json", "click", "#x"])
    payload = json.loads(r["stdout"])
    require(
        r["rc"] == 4 and payload["code"] == "policy" and payload["effect"] == "none",
        str(r),
    )


def sandbox_denied(k, rounds):
    success(k, "open", U + "/plain")
    profile = k.d / "deny.sb"
    profile.write_text("(version 1) (allow default) (deny network*)")
    result = subprocess.run(
        ["sandbox-exec", "-f", str(profile), *k.base, "--json", "status"],
        cwd=k.d,
        env=k.env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    k.log.append(
        {
            "args": ["sandbox-exec", "--json", "status"],
            "rc": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "seconds": 0,
        }
    )
    payload = json.loads(result.stdout)
    require(
        result.returncode == 3 and payload["code"] == "connect_failed", str(payload)
    )
    require(
        "sandbox" in payload["message"].lower(),
        "denial must explain sandbox Unix sockets",
    )


def engine_death(k, rounds):
    fixture_engine(k)
    success(k, "open", "http://fake.test/last?token=must-not-leak")
    (k.d / "mode").write_text("engine_death")
    first = k.go(["--json", "status"])
    payload = json.loads(first["stdout"])
    require(first["rc"] == 3 and payload["code"] == "engine_unavailable", str(first))
    time.sleep(0.2)
    second = k.go(["--json", "status"])
    payload = json.loads(second["stdout"])
    require(second["rc"] == 3 and payload["code"] == "no_session", str(second))
    message = payload["message"]
    require(
        "http://fake.test/last" in message
        and "must-not-leak" not in message
        and re.search(r"\d", message),
        "death note must include time, reason, and URL without query",
    )
    (k.d / "mode").write_text("normal")
    success(k, "open", "http://fake.test/new")
    # New daemon must clear the previous exit note.
    success(k, "kill")
    after = k.go(["--json", "status"])
    require(
        "http://fake.test/last" not in after["stdout"],
        "new daemon did not clear old death note",
    )


def shell_survival(k, rounds):
    # Kill exactly our own shell process group; the daemon must have detached.
    shell = subprocess.Popen(
        [
            "/bin/sh",
            "-c",
            '"$1" open "$2" > "$3"; exec /bin/sleep 30',
            "qa-shell",
            k.base[0],
            U + "/plain",
            str(k.d / "opened"),
        ],
        cwd=k.d,
        env=k.env,
        start_new_session=True,
    )
    try:
        until = time.monotonic() + 8
        while time.monotonic() < until:
            p = k.d / "opened"
            if p.exists() and "session:" in p.read_text():
                break
            time.sleep(0.05)
        os.killpg(shell.pid, signal.SIGTERM)
        shell.wait(timeout=5)
        require(
            k.value("document.title") == "plain", "daemon died with the shell group"
        )
    finally:
        if shell.poll() is None:
            os.killpg(shell.pid, signal.SIGTERM)
            shell.wait(timeout=5)


def piped_open(k, rounds):
    # capture_output uses pipes; leaked daemon descriptors would make this time out.
    success(k, "open", U + "/plain")
    require(
        k.value("document.title") == "plain", "piped open did not create a usable page"
    )


def restricted_write(k, rounds):
    profile = k.d / "write.sb"
    profile.write_text(
        f'(version 1) (allow default) (deny file-write*) (allow file-write* (subpath "{k.d.resolve()}"))'
    )
    base = k.base
    k.base = ["sandbox-exec", "-f", str(profile), *base]
    try:
        success(k, "open", U + "/plain")
        require(
            k.value("document.title") == "plain", "restricted-write sandbox lost page"
        )
    finally:
        k.base = base


def sensitive_field_redaction(k, rounds, page="sensitive-field"):
    secret = "qa-" + os.urandom(8).hex()
    success(k, "open", U + "/" + page)
    success(k, "fill", "#p", secret)
    outputs = [
        success(k, "snapshot")["stdout"],
        success(k, "--json", "snapshot")["stdout"],
    ]
    for path in k.d.rglob("*"):
        if path.is_file():
            outputs.append(path.read_bytes().decode(errors="replace"))
    require(
        all(secret not in text for text in outputs),
        "secret leaked into snapshot, JSON, or state",
    )


def password_field_redaction(k, rounds):
    sensitive_field_redaction(k, rounds, "sensitive-password")


def suggestions(k, rounds):
    for old, new in (
        ("tab-list", "tabs"),
        ("mousewheel", "scroll"),
        ("snapshop", "snapshot"),
    ):
        r = k.go([old])
        require(r["rc"] == 2 and new in r["stderr"], f"no suggestion for {old}: {r}")
    r = success(k, "help", "scroll")
    require("scroll" in r["stdout"] and "DX" in r["stdout"], str(r))


def close_text(k, rounds):
    success(k, "open", U + "/plain")
    success(k, "open", U + "/plain")
    r = success(k, "close")
    require(
        "1" in r["stdout"]
        and "session" in r["stdout"].lower()
        and ("running" in r["stdout"].lower() or "alive" in r["stdout"].lower()),
        str(r),
    )
    r = success(k, "close")
    require(
        "0" in r["stdout"]
        and ("running" in r["stdout"].lower() or "alive" in r["stdout"].lower()),
        str(r),
    )
    success(k, "tabs")


def strict_arguments(k, rounds):
    for args in (
        ["goto", U, "junk"],
        ["snapshot", "--submit", "--clear"],
        ["open", U, "--lock-origin", "http://other.example"],
        ["press", "Tab", "--modifiers", "Shift"],
        ["tab-new", "--tab=X"],
        ["tab-close", "default", "--tab=X"],
        ["kill", "--timeout", "1000"],
    ):
        r = k.go(["--json", *args])
        require(r["rc"] == 2 and json.loads(r["stdout"])["code"] == "usage", str(r))
        require(
            not (k.d / "sessions").exists(), "invalid argv contacted or started daemon"
        )


def unwritable_state(k, rounds):
    root = k.d / "not-a-directory"
    root.write_text("occupied")
    k.env["BKIT_STATE"] = str(root)
    r = k.go(["--json", "open"])
    require(
        r["rc"] != 0
        and str(root) in r["stdout"] + r["stderr"]
        and "BKIT_STATE" in r["stdout"] + r["stderr"],
        str(r),
    )
    k.env["BKIT_STATE"] = str(k.d)


def open_metadata(k, rounds):
    first = success(k, "open", U + "/plain")["stdout"]
    second = success(k, "open", U + "/plain")["stdout"]
    require("session: parity" in first and "new" in first and "1 tabs" in first, first)
    require("session: parity" in second and "joined" in second and "2 tabs" in second, second)
    third = success(k, "open", U + "/plain")["stdout"]
    require("session: parity" in third and "joined" in third and "3 tabs" in third, third)


CASES = {
    "project folders isolate sessions": project_sessions,
    "8 cold opens in 24 rounds": cold_open,
    "JSON errors on stdout": json_errors,
    "sandbox denies Unix socket": sandbox_denied,
    "engine death preserves explanation": engine_death,
    "daemon survives killed shell group": shell_survival,
    "piped open does not hang": piped_open,
    "sandbox permits only one writable folder": restricted_write,
    "sensitive text input absent from snapshots and state": sensitive_field_redaction,
    "password input absent from snapshots and state": password_field_redaction,
    "unknown command suggestions and help": suggestions,
    "close explains surviving session": close_text,
    "ignored arguments fail before daemon": strict_arguments,
    "unwritable root names path and BKIT_STATE": unwritable_state,
    "open reports joined and tab count": open_metadata,
}


CASES.update(PAGE_CASES)
CASES.update(ACTION_CASES)
CASES.update(REPAIR_CASES)
CASES.update(ROUND4_CASES)
CASES.update(SAFETY_CASES)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--binary", default=os.environ.get("BKIT_BIN", str(ROOT / "build/bkit"))
    )
    parser.add_argument(
        "--output",
        type=pathlib.Path,
        default=pathlib.Path(tempfile.mkdtemp(prefix="agent-evidence-")),
    )
    parser.add_argument("--only", choices=tuple(CASES))
    parser.add_argument("--rounds", type=int, default=24)
    parser.add_argument("--start", type=int, default=0, help="First case index, for bounded batches")
    parser.add_argument("--stop", type=int, default=None, help="Exclusive last case index")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, point in PENDING.items():
        if args.only:
            continue
        rows.append(
            {"scenario": name, "status": "PENDING", "point": point[0], "note": point[1]}
        )
        print(f"PENDING ADR-0021 point {point[0]}: {name}", flush=True)
    for name, callback in list(CASES.items())[args.start:args.stop]:
        if args.only and args.only != name:
            continue
        d = tempfile.mkdtemp(prefix="aq", dir="/tmp")
        k = Driver("bkit", args.binary, d)
        k.env["BKIT_SESSION"] = "parity"
        status, note = "PASS", ""
        load_start = load_gate.full()
        try:
            callback(k, args.rounds)
        except Exception as exc:
            status, note = "FAIL", str(exc)
        finally:
            k.stop()
            load_end = load_gate.full()
            if status == "FAIL" and load_gate.timing_inconclusive(note, load_start, load_end):
                status = "INCONCLUSIVE"
            row = {"scenario": name, "status": status, "note": note, "commands": k.log, "load_start": load_start, "load_end": load_end}
            rows.append(row)
            (
                args.output / (re.sub(r"[^a-z0-9]+", "-", name.lower()) + ".json")
            ).write_text(json.dumps(row, indent=2))
            shutil.rmtree(d, ignore_errors=True)
        print(f"{status}: {name}: {note}", flush=True)
    (args.output / "summary.json").write_text(json.dumps(rows, indent=2))
    counts = {
        status: sum(r["status"] == status for r in rows)
        for status in ("PASS", "FAIL", "INCONCLUSIVE", "PENDING")
    }
    print(f"Counts: {counts}; evidence: {args.output}")
    # Pending requirements and inconclusive high-load runs keep the gate closed.
    return 1 if counts["FAIL"] or counts["PENDING"] or counts["INCONCLUSIVE"] else 0


if __name__ == "__main__":
    sys.exit(main())
