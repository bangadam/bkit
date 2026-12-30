"""J1-J3: truthful snapshots, verified checkbox state, and ref identity races."""

import json
import re
from concurrent.futures import ThreadPoolExecutor

from parity import PAGES, U

PAGES.update({
    "j-mixed": """<h1>Important data</h1><button>Save</button>
<label><input type=checkbox id=c>Mixed choice</label>
<script>c.indeterminate=true</script>""",
    "j-inert": '<div role=checkbox aria-checked=false tabindex=0 id=c>Agree</div>',
    "j-rename": """<button id=b onclick='window.hits.push(this.textContent)'>Delete Budi</button>
<script>window.hits=[];function arm(d){b.disabled=true;setTimeout(()=>{
b.textContent='Delete Siti';b.disabled=false},d);return true}</script>""",
})


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def good(k, *args):
    row = k.go(list(args))
    require(row["rc"] == 0, str(row))
    return row["stdout"]


def mixed_snapshot(k, rounds):
    good(k, "open", U + "/j-mixed")
    text = good(k, "snapshot")
    require('heading "Important data"' in text and 'button "Save"' in text, "mixed checkbox hid heading/button: " + repr(text))
    require("checkbox" in text and "[mixed]" in text, text)
    require("Important data" in good(k, "find", "Important data"), "mixed checkbox hid find results")
    text = good(k, "check", "#c")
    require("changes: unknown" not in text, "mixed checkbox broke action report: " + text)
    require(k.value("document.querySelector('#c').checked") is True, "check did not set native checkbox")
    require(k.value("document.querySelector('#c').indeterminate") is False, "check left checkbox mixed")


def malformed_scene(k, rounds):
    from agent import fixture_engine
    fixture_engine(k)
    executable = k.d / "bin/dormer"
    source = executable.read_text()
    needle = 'if name == "scene_query":\n        return'
    require(source.count(needle) == 1, "fake scene fixture changed")
    source = source.replace(needle, 'if name == "scene_query":\n        bad = os.environ["FAKE_MODE_FILE"] + ".badscene"\n        if os.path.exists(bad):\n            with open(bad) as stream:\n                return json.load(stream)\n        return')
    executable.write_text(source)
    good(k, "open", "http://fake.test/scene")
    marker = k.d / "mode.badscene"
    for scene in ({"sceneId": "missing-nodes"}, {"nodes": "not-an-array"}, {"nodes": [
        {"nodeKey": "one", "role": "heading", "name": "Important data"},
        {"nodeKey": "two", "role": "checkbox", "name": "Bad state", "state": {"checked": "invalid"}},
    ]}):
        marker.write_text(json.dumps(scene))
        row = k.go(["--json", "snapshot"])
        require(row["rc"] != 0, "malformed scene claimed success (full command receipt saved)")
        require(json.loads(row["stdout"]).get("code") == "malformed_reply", "malformed scene omitted explicit error code")


def inert_checkbox(k, rounds):
    good(k, "open", U + "/j-inert")
    row = k.go(["--json", "check", "#c"])
    require(row["rc"] == 4, f"inert checkbox claimed success: exit {row['rc']} instead of 4 (full command receipt saved)")
    payload = json.loads(row["stdout"])
    require(payload.get("code") == "operation_failed" and payload.get("effect") == "unknown", str(payload))
    require(k.value("document.querySelector('#c').getAttribute('aria-checked')") == "false", "fixture state changed")
    # Already-false uncheck is a successful no-op; a subsequent check must still fail.
    good(k, "uncheck", "#c")
    row = k.go(["--json", "check", "#c", "--no-report"])
    require(row["rc"] == 4 and json.loads(row["stdout"]).get("effect") == "unknown", str(row))


def honest_rejection(row):
    """ADR-0012 amendment / ADR-0006: a safe rejection may be stale_ref, a rejected
    operation_failed (target disabled), or the client deadline under load."""
    payload = json.loads(row["stdout"])
    if row["rc"] == 6:
        return payload.get("code") == "stale_ref"
    if row["rc"] == 4:
        return (
            payload.get("code") == "operation_failed"
            and payload.get("effect") == "none"
            and payload.get("data", {}).get("outcome") == "rejected"
        )
    if row["rc"] == 5:
        return payload.get("code") == "timeout"
    return False


def rename_wait(k, rounds):
    """201 delays spanning 0..1500 ms; independent tabs, no more than 3 clients."""
    good(k, "open", U + "/j-rename")
    for tab in ("race1", "race2"):
        good(k, "open", U + "/j-rename", "--tab", tab)

    def run_tab(tab, delays):
        results = []
        for delay in delays:
            prefix = ["--tab", tab]
            # Restore the observed identity before taking a fresh snapshot.
            row = k.go(prefix + ["eval", "(()=>{b.disabled=false;b.textContent='Delete Budi';window.hits=[];return true})()"])
            require(row["rc"] == 0, str(row))
            row = k.go(prefix + ["snapshot"])
            require(row["rc"] == 0, str(row))
            match = re.search(r'(e\d+) button "Delete Budi"', row["stdout"])
            require(match is not None, str(row))
            assert match is not None
            row = k.go(prefix + ["eval", f"arm({delay})"])
            require(row["rc"] == 0, str(row))
            click = k.go(prefix + ["click", match.group(1), "--timeout", "3000", "--no-report", "--json"])
            state = k.go(prefix + ["eval", "JSON.stringify(window.hits)"])
            require(state["rc"] == 0, str(state))
            hits = json.loads(json.loads(state["stdout"]))
            results.append({"delay": delay, "click": click, "hits": hits, "tab": tab})
        return results

    delays = [i * 1500 // 200 for i in range(201)]
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(run_tab, tab, delays[i::3]) for i, tab in enumerate(("default", "race1", "race2"))]
        rows = [row for future in futures for row in future.result()]
    require(len(rows) == 201 and len({r["delay"] for r in rows}) == 201, "race coverage incomplete")
    wrong = [r for r in rows if r["hits"] != []]
    require(not wrong, f"{len(wrong)}/201 wrong clicks: " + str([{key: r[key] for key in ('delay', 'hits', 'tab')} for r in wrong]))
    failures = [r for r in rows if not honest_rejection(r["click"])]
    require(not failures, f"{len(failures)}/201 renames not honestly rejected; delays: " + str([r['delay'] for r in failures]))


CASES = {
    "J1 mixed checkbox preserves snapshot find and reports": mixed_snapshot,
    "J1 malformed scene is an explicit failure": malformed_scene,
    "J2 201 rename while waiting runs never click changed identity": rename_wait,
    "J3 inert checkbox fails with unknown effect": inert_checkbox,
}
