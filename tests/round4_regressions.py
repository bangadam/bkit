"""Brief-4 H1-H6 through the CLI boundary; no application internals imported."""

import json
import re

from engine_mode import PATCHED
from parity import PAGES, U

PAGES.update({
    "h-form": """<label>Name <input id=i value=old></label>
<select id=s aria-label=Choice><option value=a>A</option><option value=b>B</option></select>
<label><input id=c type=checkbox>Agree</label><button id=b onclick='this.remove()'>Remove</button>
<form onsubmit='event.preventDefault();window.submits=(window.submits||0)+1'><input id=f></form>""",
    "h-huge": "<p>" + "qa-full-text " * 100000 + "END_OF_HUGE_READ</p>",
})


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def good(k, *args):
    row = k.go(list(args))
    require(row["rc"] == 0, str(row))
    return row["stdout"]


def fill_pinned(k, rounds):
    good(k, "open", U + "/h-form")
    good(k, "fill", "#i", "fresh")
    require(k.value("document.querySelector('#i').value") == "fresh", "fill did not replace")
    good(k, "fill", "#f", "final", "--submit")
    require(k.value("window.submits") == 1, "fill --submit did not submit exactly once")
    require(k.value("document.querySelector('#f').value") == "final", "submit changed input")


def target_states(k, rounds):
    good(k, "open", U + "/h-form")
    text = good(k, "fill", "#i", "fresh")
    require("textbox" in text and "fresh" in text, "fill report omitted target/value: " + text)
    text = good(k, "type", "#i", "XY")
    # PATCHED type clears then types; PINNED fallback selects all and types.
    expected = "XY"
    require("textbox" in text and expected in text, "type report omitted final target/value: " + text)
    text = good(k, "select", "#s", "b")
    require("combobox" in text and ('"b"' in text or '"B"' in text), "select report omitted selected value: " + text)
    for action, wanted in (("check", True), ("check", True), ("uncheck", False)):
        text = good(k, action, "#c")
        require("checkbox" in text, "check report omitted target: " + text)
        require(k.value("document.querySelector('#c').checked") is wanted, "incorrect checked state")


def unknown_url(k, rounds):
    from agent import fixture_engine
    fixture_engine(k)
    executable = k.d / "bin/dormer"
    source = executable.read_text()
    source = source.replace(
        'if name == "scene_query":\n        return',
        'if name == "scene_query":\n        if os.path.exists(os.environ["FAKE_MODE_FILE"] + ".unknown"):\n            return {"error":"report unavailable","code":"operation_failed"}\n        return',
    )
    executable.write_text(source)
    good(k, "open", "http://fake.test/report")
    (k.d / "mode.unknown").touch()
    text = good(k, "click", "#b")
    require("changes: unknown" in text and 'url: "http://fake.test/report"' in text, text)


def help_arguments(k, rounds):
    result = k.go(["fill", "#i", "--help"])
    require(result["rc"] == 2, "help beside argument claimed success: " + str(result))
    require(k.go(["click", "--help"])["rc"] == 0, "command help failed")
    good(k, "open", U + "/h-form")
    good(k, "fill", "#i", "--", "--help")
    require(k.value("document.querySelector('#i').value") == "--help", "literal --help not filled")


def huge_read(k, rounds):
    good(k, "open", U + "/h-huge")
    text = good(k, "--raw", "read")
    require("END_OF_HUGE_READ" in text and text.count("qa-full-text") == 100000, "sliced read lost text")
    text = good(k, "--raw", "read", "p")
    require("END_OF_HUGE_READ" in text and text.count("qa-full-text") == 100000, "sliced element read lost text")


def removed_spacing(k, rounds):
    good(k, "open", U + "/h-form")
    good(k, "snapshot")
    text = good(k, "click", "#b")
    require(re.search(r"^- button ", text, re.M) is not None, "removed line has wrong spacing: " + text)
    require("-  button" not in text, text)


def ref_capability(k, rounds):
    good(k, "open", U + "/h-form")
    snapshot = good(k, "snapshot")
    target = re.search(r'(e\d+) textbox "Name"', snapshot)
    require(target is not None, snapshot)
    assert target is not None
    result = k.go(["--json", "read", target.group(1)])
    if PATCHED:
        require(result["rc"] == 0 and "old" in result["stdout"], str(result))
    else:
        payload = json.loads(result["stdout"])
        require(result["rc"] == 4 and payload["code"] == "unsupported_backend", str(result))


CASES = {
    "H1 fill fallback and submit exactly once": fill_pinned,
    "H2 input actions always report target state": target_states,
    "H3 unknown changes still report URL": unknown_url,
    "H4 help arguments cannot claim action success": help_arguments,
    "H5 full text over 1MiB reads in slices": huge_read,
    "H6 removed report lines use one space": removed_spacing,
    "pinned ref read capability degrades explicitly": ref_capability,
}
