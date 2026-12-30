#!/usr/bin/env python3
"""ADR-0014/0020: real login, profile cleanup, popup tabs, and downloaded bytes."""

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import time

import load_gate
from engine_mode import ENGINE, MODE
from parallel import good, require
from parity import PAGES, Driver, U

PAGES["popup-download"] = '<a id=b target=_blank href="/dl">Open download page</a>'
PAGES["popup-attachment"] = '<a id=b target=_blank href="/file">Open attachment</a>'
POPUP_WARNING = "popup downloads are not saved by this engine"


def stopped(k):
    good(k, "kill")
    deadline = time.monotonic() + 8
    socket = k.d / "sessions/parity/sock"
    while socket.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    require(not socket.exists(), "session did not finish cleanup within 8s after kill")


def login_shared(k):
    good(k, "open", U + "/login")
    good(k, "tab-new", U + "/me")
    require(k.value("document.querySelector('#o').textContent") == "user", "new tab lost shared login")
    good(k, "tab-new", U + "/me", "--isolated")
    require(k.value("document.querySelector('#o').textContent") == "guest", "isolated tab inherited login")
    good(k, "--tab", "default", "goto", U + "/me")
    require(json.loads(good(k, "--tab", "default", "eval", "document.querySelector('#o').textContent")["stdout"]) == "user", "isolated tab changed shared login")


def profiles_contain(profile):
    request = json.dumps({"v": 2, "id": 1, "name": "preview_profiles", "arguments": {}}) + "\n"
    result = subprocess.run([ENGINE, "session"], input=request, capture_output=True, text=True, timeout=15)
    require(result.returncode == 0, "profile query failed")
    require(result.stdout.strip(), "profile query returned no result")
    value = json.loads(result.stdout.splitlines()[0])
    require("error" not in value.get("result", {}), "profile query returned error")
    return profile in result.stdout


def removed_after_kill(k):
    good(k, "open", U + "/plain")
    path = k.d / "sessions/parity/profile"
    profile = path.read_text().strip()
    require(path.stat().st_mode & 0o077 == 0, "profile metadata not private")
    require(profiles_contain(profile), "profile was not created in engine")
    good(k, "eval", "localStorage.setItem('qa-profile','present')")
    stopped(k)
    require(not profiles_contain(profile), "profile survived kill")
    good(k, "open", U + "/plain")
    require(k.value("localStorage.getItem('qa-profile')") is None, "new session inherited old localStorage")
    require(path.read_text().strip() != profile, "nonpersistent session reused profile")


def persistent(k):
    good(k, "open", U + "/plain", "--persistent")
    path = k.d / "sessions/parity/profile"
    profile = path.read_text().strip()
    good(k, "eval", "localStorage.setItem('qa-persistent','retained')")
    stopped(k)
    good(k, "open", U + "/plain", "--persistent")
    require(path.read_text().strip() == profile, "persistent UUID changed")
    require(k.value("localStorage.getItem('qa-persistent')") == "retained", "persistent localStorage lost")
    stopped(k)
    # Reopen without persistence to remove only this test's retained profile.
    good(k, "open", U + "/plain")
    require(k.value("localStorage.getItem('qa-persistent')") is None, "ordinary reopen kept persistent data")


def local_root(k):
    (k.d / "index.html").write_text('<h1>Local isolated</h1>')
    good(k, "open", "kit://app/index.html", "--root", str(k.d))
    require(k.value("document.querySelector('h1').textContent") == "Local isolated", "local root with profile was rejected")


def popups(k):
    good(k, "open", U + "/popup")
    good(k, "click", "#b")
    tabs = json.loads(good(k, "--json", "tabs")["stdout"])
    require(len(tabs["tabs"]) == 2 and "default" in tabs["tabs"], "popup absent from tabs: " + str(tabs))
    popup = next(tab for tab in tabs["tabs"] if tab != "default")
    result = good(k, "--tab", popup, "eval", "document.title")
    require(json.loads(result["stdout"]) == "inner", "popup routed to wrong page: " + str(result))


def download_rows(k):
    payload = json.loads(good(k, "--json", "downloads")["stdout"])
    require(isinstance(payload.get("downloads"), list), "download list missing: " + str(payload))
    return payload["downloads"]


def downloads(k):
    good(k, "open", U + "/dl")
    good(k, "click", "#b")
    rows = download_rows(k)
    require(len(rows) == 1, "download not tracked: " + str(rows))
    item = rows[0]
    path = pathlib.Path(item["path"])
    require(item["status"] == "finished" and path.read_bytes() == b"a,b\n1,2\n", "download bytes/status incorrect: " + str(item))
    require(path.parent.stat().st_mode & 0o077 == 0, "download folder not private")
    stopped(k)
    require(not path.exists(), "default download survived kill")


def wait_download(k):
    good(k, "open", U + "/dl")
    good(k, "click", "#b")
    before = len(download_rows(k))
    good(k, "eval", "(()=>{setTimeout(()=>location.href='/file',500);return true})()")
    result = k.go(["--timeout", "4000", "wait", "download"])
    require(result["rc"] == 0, "wait download did not receive completion: " + str(result))
    rows = download_rows(k)
    require(len(rows) == before + 1 and rows[-1]["status"] == "finished", str(rows))
    require(pathlib.Path(rows[-1]["path"]).read_bytes() == b"a,b\n1,2\n", "wait download bytes incorrect")


def retained_downloads(k):
    directory = k.d / "retained"
    directory.mkdir()
    existing = directory / "1-r.csv"
    existing.write_text("do not overwrite")
    good(k, "open", U + "/dl", "--download-dir", str(directory))
    good(k, "click", "#b")
    good(k, "click", "#b")
    rows = download_rows(k)
    require(len(rows) == 2, "two downloads not tracked: " + str(rows))
    require(existing.read_text() == "do not overwrite", "existing download overwritten")
    paths = [pathlib.Path(row["path"]) for row in rows]
    require(len(set(paths)) == 2 and all(p.read_bytes() == b"a,b\n1,2\n" for p in paths), "downloads not uniquely saved")
    stopped(k)
    require(all(p.exists() for p in paths), "explicit download directory removed")


def popup_capability(k, action):
    """ADR-0020 amendment: disclose loss on PINNED; prove bytes on FORK."""
    listing = good(k, "downloads")
    payload = json.loads(good(k, "--json", "downloads")["stdout"])
    if MODE == "PINNED":
        require(POPUP_WARNING in listing["stdout"], "ADR-0020 amendment: downloads omitted popup limitation")
        require(payload.get("popup_downloads") is False, "ADR-0020 amendment: JSON omitted popup_downloads:false")
        require(POPUP_WARNING in action["stdout"], "ADR-0020 amendment: popup action omitted limitation")
        result = k.go(["--timeout", "1000", "wait", "download"])
        # ADR-0020 amendment: the client owns hard-deadline exit 5 and cannot
        # inspect engine capabilities; its distinct warning must name downloads.
        text = result["stdout"] + result["stderr"]
        require(result["rc"] == 5 and "popup downloads may not be saved by this engine" in text and "bkit downloads" in text, "ADR-0020 amendment: client timeout omitted limitation and next command: " + str(result))
    else:
        text = listing["stdout"] + action["stdout"]
        require(POPUP_WARNING not in text and "popup downloads may not be saved by this engine" not in text, "fork incorrectly claims popup downloads are lost")
        rows = payload["downloads"]
        require(len(rows) == 1 and rows[0]["status"] == "finished", "popup download not saved: " + str(rows))
        require(pathlib.Path(rows[0]["path"]).read_bytes() == b"a,b\n1,2\n", "popup download bytes incorrect")


def popup_attachment(k):
    good(k, "open", U + "/popup-attachment")
    popup_capability(k, good(k, "click", "#b"))


def popup_download(k):
    good(k, "open", U + "/popup-download")
    action = good(k, "click", "#b")
    tabs = json.loads(good(k, "--json", "tabs")["stdout"])["tabs"]
    require(len(tabs) == 2, "popup absent")
    popup = next(tab for tab in tabs if tab != "default")
    good(k, "--tab", popup, "click", "#b")
    if MODE == "PINNED":
        # ADR-0020 amendment: the pinned engine cannot save popup downloads; bkit must disclose.
        require(POPUP_WARNING in action["stdout"], "ADR-0020 amendment: popup action omitted limitation")
        listing = good(k, "downloads")
        require(POPUP_WARNING in listing["stdout"], "ADR-0020 amendment: downloads omitted popup limitation")
        payload = json.loads(good(k, "--json", "downloads")["stdout"])
        require(payload.get("popup_downloads") is False, "ADR-0020 amendment: JSON omitted popup_downloads:false")
        require(download_rows(k) == [], "ADR-0020 amendment: pinned engine unexpectedly saved a popup download")
    else:
        rows = download_rows(k)
        require(len(rows) == 1 and rows[0]["status"] == "finished", "popup download not saved: " + str(rows))
        require(pathlib.Path(rows[0]["path"]).read_bytes() == b"a,b\n1,2\n", "popup download bytes incorrect")


def popup_download_amendment(k):
    good(k, "open", U + "/popup-download")
    action = good(k, "click", "#b")
    tabs = json.loads(good(k, "--json", "tabs")["stdout"])["tabs"]
    require(len(tabs) == 2, "popup absent")
    popup = next(tab for tab in tabs if tab != "default")
    good(k, "--tab", popup, "click", "#b")
    popup_capability(k, action)


CASES = {
    "shared-login-and-isolated-tab": login_shared,
    "profile-removed-after-kill": removed_after_kill,
    "persistent-localStorage": persistent,
    "kit-app-isolated": local_root,
    "popup-becomes-tab": popups,
    "download-bytes-and-cleanup": downloads,
    "wait-next-download": wait_download,
    "explicit-download-dir-no-overwrite": retained_downloads,
    "popup-download": popup_download,
    "popup-download-ADR-0020-amendment": popup_download_amendment,
    "popup-attachment-ADR-0020-amendment": popup_attachment,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", default=os.environ.get("BKIT_BIN", str(pathlib.Path(__file__).resolve().parent.parent / "build/bkit")))
    parser.add_argument("--output", type=pathlib.Path, required=True)
    parser.add_argument("--only", choices=tuple(CASES))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, callback in CASES.items():
        if args.only and name != args.only:
            continue
        directory = tempfile.mkdtemp(prefix="bks-", dir="/tmp")
        k = Driver("bkit", args.binary, directory)
        status, note = "PASS", ""
        load_start = load_gate.full()
        try:
            callback(k)
        except Exception as exc:
            status, note = "FAIL", str(exc)
        finally:
            k.stop()
            load_end = load_gate.full()
            if status == "FAIL" and "ADR-0020 amendment" not in note and load_gate.timing_inconclusive(note, load_start, load_end):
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
