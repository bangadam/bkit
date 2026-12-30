#!/usr/bin/env python3
"""ADR-0019 CLI acceptance: queues, cancellation, tab identity, and exact effects."""

import argparse
import json
import os
import pathlib
import shutil
import signal
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

import load_gate
from engine_mode import MODE
from parity import PAGES, Driver, U

PAGES["parallel"] = """<script>window.clicks=0;window.ids=[]</script>
<button id=b onclick='window.clicks++;window.ids.push(document.title)'>Count</button>"""
CLIENTS = []


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def good(k, *args):
    row = k.go(list(args))
    require(row["rc"] == 0, str(row))
    return row


def setup(k, tabs=1):
    good(k, "open", U + "/parallel")
    for _ in range(tabs - 1):
        good(k, "tab-new", U + "/parallel")
    good(k, "tab-select", "default")
    for tab in ["default"] + ["t" + str(i) for i in range(1, tabs)]:
        good(k, "--tab", tab, "eval", "document.title=" + json.dumps(tab))


def launch(k, args):
    process = subprocess.Popen(k.base + args, cwd=k.d, env=k.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    CLIENTS.append((k, process, args))
    return process


def finish(k, process, args, timeout=8):
    out, err = process.communicate(timeout=timeout)
    row = {"args": args, "rc": process.returncode, "stdout": out, "stderr": err}
    k.log.append(row)
    CLIENTS.remove((k, process, args))
    return row


def block(k, tab="default", milliseconds=1200):
    args = ["--tab", tab, "--timeout", str(milliseconds), "wait", "text", "NEVER_PRESENT_QA"]
    process = launch(k, args)
    time.sleep(0.08)
    require(process.poll() is None, "wait exited before the concurrent probe")
    return process, args


def queued_deadlines(k, rounds, deadline):
    setup(k)
    good(k, "--no-report", "click", "#b")
    require(k.value("window.clicks") == 1, "positive control click did not land once")
    good(k, "eval", "window.clicks=0")
    for n in range(rounds):
        waiting, args = block(k, milliseconds=deadline + 400)
        result = k.go(["--timeout", str(deadline), "--no-report", "click", "#b"])
        require(result["rc"] == 5, f"round {n}: queued click: {result}")
        finish(k, waiting, args)
        require(k.value("window.clicks") == 0, f"round {n}: expired click reached page")
    good(k, "--no-report", "click", "#b")
    require(k.value("window.clicks") == 1, "positive control click did not land once")


def independent_tab(k, rounds):
    setup(k, 2)
    waiting, args = block(k, milliseconds=2000)
    result = k.go(["--tab", "t1", "eval", "document.title"])
    still_waiting = waiting.poll() is None
    finish(k, waiting, args)
    require(still_waiting, "tab B eval did not complete while tab A was still waiting")
    require(result["rc"] == 0 and json.loads(result["stdout"]) == "t1", str(result))
    require(result["seconds"] < 0.2, f"tab B eval blocked {result['seconds']:.3f}s (required <0.200s)")


def mixed_clients(k, rounds):
    setup(k, 4)
    tabs = ["default", "t1", "t2", "t3"]

    def client(index):
        tab = tabs[index % 4]
        for n in range(25):
            args = ["--tab", tab, "--no-report"]
            args += ["click", "#b"] if n % 2 else ["eval", "document.title"]
            result = k.go(args)
            require(result["rc"] == 0, f"client {index} command {n}: {result}")
            if n % 2 == 0:
                require(json.loads(result["stdout"]) == tab, f"wrong tab: {result}")

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(client, range(8)))
    for tab in tabs:
        result = good(k, "--tab", tab, "eval", "({n:window.clicks,ids:window.ids})")
        state = json.loads(result["stdout"])
        require(state == {"n": 24, "ids": [tab] * 24}, f"wrong or duplicate click on {tab}: {state}")


def selected_after_arrival(k, rounds):
    setup(k, 2)
    waiting, args = block(k)
    click_args = ["--no-report", "click", "#b"]
    click = launch(k, click_args)
    time.sleep(0.08)
    selected = good(k, "tab-select", "t1")
    require(selected["seconds"] < 0.2 and waiting.poll() is None, "tab-select was blocked behind the tab queue")
    result = finish(k, click, click_args)
    finish(k, waiting, args)
    require(result["rc"] == 0, str(result))
    for tab, count in (("default", 1), ("t1", 0)):
        result = good(k, "--tab", tab, "eval", "window.clicks")
        require(json.loads(result["stdout"]) == count, f"queued click redirected to {tab}: {result}")


def disconnected_wait(k, rounds):
    setup(k)
    args = ["--timeout", "0", "wait", "text", "NEVER_PRESENT_QA"]
    waiting = launch(k, args)
    time.sleep(0.12)
    waiting.terminate()
    finish(k, waiting, args)
    result = k.go(["--timeout", "1500", "eval", "window.clicks"])
    require(result["rc"] == 0 and result["seconds"] < 0.2, f"disconnected wait was not cancelled: {result}")


def kill_waits(k, rounds):
    setup(k, 4)
    waits = [block(k, tab, 10000) for tab in ("default", "t1", "t2", "t3")]
    started = time.monotonic()
    result = k.go(["kill"])
    require(result["rc"] == 0 and time.monotonic() - started < 5, f"kill queued behind wait: {result}")
    for process, args in waits:
        reply = finish(k, process, args)
        require(reply["rc"] != 0, f"wait claimed success after kill: {reply}")


def engine_full_queue(k, rounds):
    setup(k, 4)
    waits = [block(k, tab, 10000) for tab in ("default", "t1", "t2", "t3")]
    clients = []
    for n in range(40):
        args = ["--tab", ["default", "t1", "t2", "t3"][n % 4], "--no-report", "click", "#b"]
        clients.append((launch(k, args), args))
    time.sleep(0.1)
    daemon = int((k.d / "sessions/parity/pid").read_text())
    children = subprocess.check_output(["pgrep", "-P", str(daemon)], text=True).split()
    require(len(children) == 1, f"expected one owned engine child, got {children}")
    os.kill(int(children[0]), signal.SIGKILL)
    for process, args in waits + clients:
        row = finish(k, process, args)
        require(row["rc"] != 0, f"command claimed success after engine death: {row}")


CASES = {
    "queued-deadline-1s-20": lambda k, rounds: queued_deadlines(k, rounds, 1000),
    "queued-deadline-2s-20": lambda k, rounds: queued_deadlines(k, rounds, 2000),
    "other-tab-under-200ms": independent_tab,
    "8-clients-4-tabs-200-commands": mixed_clients,
    "tab-resolved-on-arrival": selected_after_arrival,
    "client-killed-mid-wait": disconnected_wait,
    "kill-during-waits": kill_waits,
    "engine-killed-full-queue": engine_full_queue,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", default=os.environ.get("BKIT_BIN", str(pathlib.Path(__file__).resolve().parent.parent / "build/bkit")))
    parser.add_argument("--output", type=pathlib.Path, required=True)
    parser.add_argument("--only", choices=tuple(CASES))
    parser.add_argument("--rounds", type=int, default=20)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, callback in CASES.items():
        if args.only and name != args.only:
            continue
        directory = tempfile.mkdtemp(prefix="bkp-", dir="/tmp")
        k = Driver("bkit", args.binary, directory)
        status, note = "PASS", ""
        load_start = load_gate.full()
        try:
            callback(k, args.rounds)
        except Exception as exc:
            status, note = "FAIL", str(exc)
        finally:
            k.stop()
            for owner, process, command in list(CLIENTS):
                if owner is k:
                    if process.poll() is None:
                        process.terminate()
                    finish(k, process, command)
            load_end = load_gate.full()
            if status == "FAIL" and load_gate.timing_inconclusive(note, load_start, load_end):
                status = "INCONCLUSIVE"
            row = {"scenario": name, "engine": MODE, "status": status, "note": note, "commands": k.log, "load_start": load_start, "load_end": load_end}
            rows.append(row)
            (args.output / (name + ".json")).write_text(json.dumps(row, indent=2))
            shutil.rmtree(directory, ignore_errors=True)
        print(f"{status}: {name}: {note}", flush=True)
    (args.output / "summary.json").write_text(json.dumps(rows, indent=2))
    counts = {status: sum(row["status"] == status for row in rows) for status in ("PASS", "FAIL", "INCONCLUSIVE")}
    print(f"{MODE} counts: {counts}")
    return int(bool(counts["FAIL"] or counts["INCONCLUSIVE"]))


if __name__ == "__main__":
    raise SystemExit(main())
