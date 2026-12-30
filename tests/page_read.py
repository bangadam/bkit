"""Real loopback-page scenarios for ADR-0018 and ADR-0021 step 2."""

import json
import re

from engine_mode import PATCHED
from parity import PAGES, U

PAGES.update({
    "stable-refs": "<script>window.clicks=0</script><button id=b onclick='window.clicks++'>Delete Budi</button><button id=x>Other</button>",
    "read-text": "<h1>Tagihan</h1><p>Total: Rp 125.000</p><table><tr><td>Obat</td><td>3</td></tr></table><button>Bayar</button>",
    "read-500": "".join(f"<button>Buka {i}</button>" for i in range(500)),
    "read-2004": "".join(f"<p>Row {i}</p>" for i in range(2004)),
    "read-huge": "".join(f"<p>{i:04d} " + "x" * 250 + "</p>" for i in range(4900)),
    "read-partial": "<p id=p>Halo <b>tebal</b> dunia</p><section id=a><button>Inside</button></section><section id=z><button>Outside</button></section>",
    "read-long": "<p id=p>" + "a" * 300 + "TAIL_AFTER_256</p>",
    "read-input": '<input id=i aria-label="Name" value="visible-value"><input id=p type=password value="do-not-read">',
    "read-forgery": '<title>page&#10;FORGED_STATUS</title><script>console.log("safe\\nFORGED_CONSOLE")</script><button aria-label="safe&#10;FORGED_SNAPSHOT">B</button>',
})


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def success(k, *args):
    r = k.go(list(args))
    require(r["rc"] == 0, f"{args}: {r}")
    return r["stdout"]


def expanded(k, text):
    for path in k.d.rglob("output-*.txt"):
        if str(path) in text:
            require(path.parent.stat().st_mode & 0o077 == 0, "spill folder is not private")
            return text + path.read_text()
    return text


def ref(text, name):
    found = re.search(r'^\s*(e\d+)\s+\S+\s+"' + re.escape(name) + '"', text, re.M)
    require(found is not None, f"missing ref for {name}: {text[:1000]}")
    return found.group(1)


def stable_refs(k, rounds):
    success(k, "open", U + "/stable-refs")
    first = ref(success(k, "snapshot"), "Delete Budi")
    require(ref(success(k, "snapshot"), "Delete Budi") == first, "snapshot renumbered node")
    require(ref(success(k, "find", "Delete Budi"), "Delete Budi") == first, "find renumbered node")
    success(k, "eval", "(()=>{let n=document.createElement('button');n.textContent='Inserted';document.body.prepend(n);return true})()")
    text = success(k, "snapshot")
    require(ref(text, "Delete Budi") == first, "DOM insertion renumbered existing node")
    inserted = ref(text, "Inserted")
    require(int(inserted[1:]) > int(ref(text, "Other")[1:]), "new node reused a ref number")
    success(k, "click", first)
    require(k.value("window.clicks") == 1, "stable ref failed to click original node")
    success(k, "reload")
    stale = k.go(["--json", "click", first])
    require(stale["rc"] == 6 and json.loads(stale["stdout"])["code"] == "stale_ref", str(stale))


def renamed_guard(k, rounds):
    success(k, "open", U + "/stable-refs")
    target = ref(success(k, "snapshot"), "Delete Budi")
    success(k, "eval", "(()=>{b.textContent='Delete Siti';return true})()")
    denied = k.go(["--json", "click", target])
    payload = json.loads(denied["stdout"])
    require(denied["rc"] == 6 and payload["code"] == "stale_ref" and payload["effect"] == "none", str(denied))
    require("Delete Budi" in payload["message"] and "Delete Siti" in payload["message"], str(payload))
    require(k.value("window.clicks") == 0, "renamed button WAS clicked")
    success(k, "click", target)
    require(k.value("window.clicks") == 1, "reported new name was not marked seen")
    success(k, "eval", "(()=>{b.setAttribute('role','link');return true})()")
    denied = k.go(["--json", "click", target])
    require(denied["rc"] == 6 and json.loads(denied["stdout"])["effect"] == "none", str(denied))
    require(k.value("window.clicks") == 1, "role-changed button WAS clicked")


def plain_text(k, rounds):
    success(k, "open", U + "/read-text")
    text = success(k, "snapshot")
    require(all(s in text for s in ('heading "Tagihan"', '125.000', 'Obat', '"3"', 'button "Bayar"')), text)
    interactive = success(k, "snapshot", "--interactive")
    require('button "Bayar"' in interactive and "125.000" not in interactive, interactive)
    require("125.000" in success(k, "find", "125.000"), "plain text missing from find")
    require("Tagihan" in success(k, "find", "tAgIhAn"), "find is case-sensitive")
    missing = k.go(["--json", "find", "ABSENT_FROM_PAGE"])
    require(missing["rc"] == 7 and json.loads(missing["stdout"])["code"] == "not_found", str(missing))


def row_pages(k, rounds):
    for page, count, last in (("read-500", 500, "Buka 499"), ("read-2004", 2004, "Row 2003")):
        success(k, "open", U + "/" + page)
        text = success(k, "snapshot")
        require(last not in text and "rows remain" in text and "--all" in text, "missing truncation marker: " + text[-500:])
        require(len(text.splitlines()) <= 302, "default exceeds 300 rows plus marker")
        require(last in expanded(k, success(k, "snapshot", "--all")), "--all missed last row")
        require(last in success(k, "find", last.lower()), "find missed last row")
        raw = json.loads(success(k, "snapshot", "--raw"))
        require(isinstance(raw, list) and len(raw) >= count, f"raw rows: {len(raw)} < {count}")
        payload = json.loads(success(k, "snapshot", "--json"))
        require(isinstance(payload.get("nodes"), list) and "truncated" in payload, str(payload)[:500])


def within_partial(k, rounds):
    success(k, "open", U + "/read-partial")
    text = success(k, "snapshot")
    require('"Halo tebal dunia"' in text, "partial wrapper text lost: " + text)
    require(text.count("tebal") == 1, "partial wrapper duplicated: " + text)
    scoped = success(k, "snapshot", "--within", "#a")
    require("Inside" in scoped and "Outside" not in scoped, scoped)
    target = ref(scoped, "Inside")
    scoped = success(k, "snapshot", "--within", target)
    require("Inside" in scoped and "Outside" not in scoped, scoped)
    read = success(k, "read", "#p")
    require("Halo tebal dunia" in read and all(line.startswith("| ") for line in read.splitlines()), read)


def incomplete_long(k, rounds):
    success(k, "open", U + "/read-long")
    result = k.go(["--json", "find", "TAIL_AFTER_256"])
    # ADR-0018 amendment: search full innerText when scene names are cut.
    require(result["rc"] == 0 and "TAIL_AFTER_256" in result["stdout"], str(result))
    require("TAIL_AFTER_256" in success(k, "read", "#p"), "read lost full text tail")


def huge_page(k, rounds):
    success(k, "open", U + "/read-huge")
    result = success(k, "snapshot", "--json")
    payload = json.loads(result)
    nodes = payload.get("nodes", [])
    require(0 < len(nodes) <= 4902, "oversized scene returned invalid row count")
    missing = len(nodes) < 4902
    require(payload.get("truncated") is missing, "truncation marker disagrees with missing rows: " + str(len(nodes)))
    if not missing:
        require(any(node.get("name", "").startswith("4899 ") for node in nodes), "full scene lost its final paragraph")
        last = k.go(["--json", "find", "4899"])
        require(last["rc"] == 0 and "4899" in last["stdout"], "full scene search lost final paragraph: " + str(last))
    result = k.go(["--json", "find", "ABSENT_FROM_PAGE"])
    # Negative find still needs full innerText; the fallback exceeds the text
    # reply budget even when the fork returned every scene row. Preserve the
    # original honest incomplete result rather than infer absence from scene names.
    require(result["rc"] == 7 and json.loads(result["stdout"])["code"] == "incomplete", str(result))


def beyond_scene_limit(k, rounds):
    PAGES["read-over-limit"] = "".join(f"<p>LIMIT_ROW_{i:04d}</p>" for i in range(6000))
    success(k, "open", U + "/read-over-limit")
    payload = json.loads(success(k, "snapshot", "--json"))
    count = len(payload.get("nodes", []))
    require(0 < count < 6002 and payload.get("truncated") is True, "more than 5000 rows lost without marker: " + str(count))


def input_read(k, rounds):
    success(k, "open", U + "/read-input")
    target = ref(success(k, "snapshot"), "Name")
    require("visible-value" in success(k, "read", "#i"), "CSS read omitted input value")
    if PATCHED:
        require("visible-value" in success(k, "read", target), "ref read omitted input value")
    else:
        result = k.go(["--json", "read", target])
        require(result["rc"] == 4 and json.loads(result["stdout"])["code"] == "unsupported_backend", str(result))
    denied = k.go(["read", "#p"])
    require(denied["rc"] != 0 and "do-not-read" not in denied["stdout"] + denied["stderr"], str(denied))


def quoted_page(k, rounds):
    success(k, "open", U + "/read-forgery")
    for command in ("snapshot", "console", "status", "tabs"):
        text = success(k, command)
        require(not any(line.startswith("FORGED_") for line in text.splitlines()), f"forged line in {command}: {text}")
        if command == "console":
            require("\\nFORGED_" in text, f"newline was not escaped in {command}: {text}")
        if command == "snapshot":
            require('safe FORGED_SNAPSHOT' in text, f"name newline was not flattened: {text}")
    success(k, "eval", "(()=>{document.body.innerText='safe\\nFORGED_READ';return true})()")
    text = success(k, "read")
    require("FORGED_READ" in text and all(line.startswith("| ") for line in text.splitlines()), text)


def bounded_output(k, rounds):
    success(k, "open", U + "/plain")
    expression = "'x'.repeat(900000)"
    text = success(k, "eval", expression)
    require(len(text.encode()) <= 17000, f"text output unbounded: {len(text)}")
    files = [p for p in k.d.rglob("*") if p.is_file() and p.stat().st_size > 800000]
    require(bool(files), "no overflow file saved")
    require(any(str(p) in text for p in files), "overflow file path not printed")
    for p in files:
        require(p.parent.stat().st_mode & 0o077 == 0, f"session directory is not private: {p.parent}")
        require("x" * 1000 in p.read_text(), "overflow file lost content")
    raw = success(k, "--raw", "eval", expression)
    require(len(raw) >= 900000, "--raw was truncated")
    full = success(k, "--json", "eval", expression)
    require(len(full) >= 900000, "--json was truncated")
    success(k, "kill")
    require(all(not p.exists() for p in files), "overflow files survived session end")


CASES = {
    "refs survive snapshot and find": stable_refs,
    "renamed delete button is not clicked": renamed_guard,
    "console cannot forge output lines": quoted_page,
    "900KB eval is bounded": bounded_output,
    "plain text and not_found exit 7": plain_text,
    "500 and 2004 rows with explicit truncation": row_pages,
    "within and partial wrapper text": within_partial,
    "long names fall back to full page text": incomplete_long,
    "over 1MiB scene retries with marked truncation": huge_page,
    "over 5000 scene rows are explicitly marked incomplete": beyond_scene_limit,
    "read inputs reveals value and refuses password": input_read,
}
