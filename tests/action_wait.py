"""Page-side safety receipts for ADR-0012 and ADR-0021 step 3."""

import json
import re
import time

from parity import PAGES, U

PAGES.update({
    "once-disabled": "<script>window.clicks=0</script><button id=b disabled onclick='window.clicks++'>Save</button><script>setTimeout(()=>b.disabled=false,1500)</script>",
    "once-covered": "<script>window.clicks=0;window.overlayClicks=0</script><button id=b onclick='window.clicks++'>Save</button><div id=cover style='position:fixed;inset:0;background:white' onclick='window.overlayClicks++'></div><script>setTimeout(()=>cover.remove(),1500)</script>",
    "once-renamed": "<script>window.clicks=0</script><button id=b disabled onclick='window.clicks++'>Delete Budi</button>",
    "once-slow": "<script>window.clicks=0</script><button id=b onclick='window.clicks++;let end=Date.now()+1200;while(Date.now()<end){}'>Save</button>",
    "once-double": "<script>window.clicks=0</script><button onclick='window.clicks++'>Save</button><button onclick='window.clicks++'>Save</button>",
    "report-form": "<input id=i aria-label=Name><button id=b onclick=\"setTimeout(()=>{o.textContent='Saved';console.error('page error')},150)\">Save</button><div id=o role=alert></div>",
    "report-static": "<button id=b>Save</button><p>Static</p>",
    "report-late": "<button id=b onclick=\"setTimeout(()=>o.textContent='Late result',850)\">Save</button><div id=o role=alert></div>",
    "report-secret": "<input id=i aria-label=Name><button>Save</button>",
    "once-checkbox": "<script>window.clicks=0;window.changes=0</script><label><input id=c type=checkbox checked onclick='window.clicks++' onchange='window.changes++'> Agree</label>",
    "once-coordinate": "<style>body{margin:0}#b{position:absolute;left:0;top:0;width:120px;height:120px}</style><script>window.clicks=0</script><button id=b onclick='window.clicks++'>Point</button>",
})


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def success(k, *args):
    result = k.go(list(args))
    require(result["rc"] == 0, str(result))
    return result


def once_ready(k, rounds, page):
    success(k, "open", U + "/" + page)
    # Start the clock after open/settling; readiness must happen during click.
    success(k, "eval", "(()=>{b.disabled=true;setTimeout(()=>b.disabled=false,1500);return true})()" if page == "once-disabled" else "(()=>{let c=document.createElement('div');c.id='cover2';c.style='position:fixed;inset:0;background:white';c.onclick=()=>window.overlayClicks++;document.body.append(c);setTimeout(()=>c.remove(),1500);return true})()")
    success(k, "click", "#b")
    require(k.value("window.clicks") == 1, "ready target did not receive exactly ONE click")
    if page == "once-covered":
        require(k.value("window.overlayClicks") == 0, "overlay received an unintended click")


def disabled(k, rounds):
    once_ready(k, rounds, "once-disabled")


def covered(k, rounds):
    once_ready(k, rounds, "once-covered")


def renamed_wait(k, rounds):
    success(k, "open", U + "/once-renamed")
    scene = success(k, "snapshot")["stdout"]
    target = re.search(r'^(e\d+) button "Delete Budi"', scene, re.M)
    assert target is not None, scene
    success(k, "eval", "(()=>{setTimeout(()=>b.textContent='Delete Siti',350);setTimeout(()=>b.disabled=false,1500);return true})()")
    result = k.go(["--json", "click", target.group(1)])
    require(result["rc"] == 6 and json.loads(result["stdout"])["code"] == "stale_ref", str(result))
    require(k.value("window.clicks") == 0, "renamed target received a click while retrying")


def slow_handler(k, rounds):
    success(k, "open", U + "/once-slow")
    result = k.go(["--timeout", "700", "click", "#b"])
    # A timeout may occur before acknowledgment, but the action must never repeat.
    require(result["rc"] in (0, 4, 5), str(result))
    time.sleep(1.3)
    require(k.value("window.clicks") == 1, "slow handler received zero or multiple clicks")


def double_role(k, rounds):
    success(k, "open", U + "/once-double")
    result = k.go(["--json", "click", 'role=button[name="Save"]'])
    require(result["rc"] == 4 and json.loads(result["stdout"])["code"] == "ambiguous_target", str(result))
    require(k.value("window.clicks") == 0, "ambiguous role clicked a button")


def no_wait(k, rounds):
    success(k, "open", U + "/once-renamed")
    result = k.go(["--no-wait", "click", "#b"])
    require(result["rc"] == 4 and result["seconds"] < 1.5, str(result))
    require(k.value("window.clicks") == 0, "no-wait dispatched disabled button")


def checkbox_state(k, rounds):
    success(k, "open", U + "/once-checkbox")
    success(k, "check", "#c")
    require(k.value("window.clicks") == 0, "check clicked an already-checked box")
    success(k, "uncheck", "#c")
    success(k, "uncheck", "#c")
    require(k.value("window.clicks") == 1 and k.value("window.changes") == 1, "uncheck did not click exactly once")
    require(k.value("document.getElementById('c').checked") is False, "checkbox state wrong")
    success(k, "check", "#c")
    require(k.value("window.clicks") == 2 and k.value("window.changes") == 2, "check did not click exactly once")
    require(k.value("document.getElementById('c').checked") is True, "checkbox did not become checked")


def coordinate_target(k, rounds):
    success(k, "open", U + "/once-coordinate")
    success(k, "click", "@40,40")
    require(k.value("window.clicks") == 1, "coordinate target did not click the button once")


def report_changes(k, rounds):
    success(k, "open", U + "/report-form")
    success(k, "snapshot")
    result = success(k, "--json", "click", "#b")
    payload = json.loads(result["stdout"])
    report = payload.get("report")
    require(isinstance(report, dict), "JSON action has no report object: " + str(payload))
    require(report.get("changed") is True and report.get("console_errors") == 1, str(report))
    require(any('Saved' in line for line in report["lines"]), str(report))
    require(k.value("document.getElementById('o').textContent") == "Saved", "report claimed an effect not present on page")
    result = success(k, "--no-report", "--json", "click", "#b")
    require("report" not in json.loads(result["stdout"]), "--no-report emitted report")


def report_static(k, rounds):
    success(k, "open", U + "/report-static")
    success(k, "snapshot")
    result = success(k, "click", "#b")
    require("no change within 500 ms" in result["stdout"], str(result))


def report_late(k, rounds):
    success(k, "open", U + "/report-late")
    success(k, "snapshot")
    result = success(k, "click", "#b")
    require("no change within 500 ms" in result["stdout"], str(result))
    time.sleep(0.5)
    result = success(k, "click", "#b")
    require("Late result" in result["stdout"], "late change was lost: " + str(result))


def env_value(k, rounds):
    import os
    secret = "qa-" + os.urandom(12).hex()
    success(k, "open", U + "/report-secret")
    k.env["QA_FILL_VALUE"] = secret
    result = success(k, "fill", "#i", "--env", "QA_FILL_VALUE")
    require(secret not in result["stdout"] + result["stderr"], "env value appeared in action output")
    success(k, "click", "#i")
    result = success(k, "type", "--env", "QA_FILL_VALUE")
    require(secret not in result["stdout"] + result["stderr"], "env value appeared in type output")
    for path in k.d.rglob("*"):
        if path.is_file():
            require(secret.encode() not in path.read_bytes(), "env value leaked to state/log file")
    for value in (None, ""):
        if value is None:
            k.env.pop("QA_FILL_VALUE", None)
        else:
            k.env["QA_FILL_VALUE"] = value
        result = k.go(["--json", "fill", "#i", "--env", "QA_FILL_VALUE"])
        require(result["rc"] == 2 and json.loads(result["stdout"])["code"] == "usage", str(result))


CASES = {
    "disabled after 1.5s receives exactly one click": disabled,
    "overlay after 1.5s receives exactly one click": covered,
    "renamed during wait receives zero clicks": renamed_wait,
    "slow handler short deadline is not repeated": slow_handler,
    "double role match receives zero clicks": double_role,
    "no-wait refuses disabled target": no_wait,
    "check and uncheck inspect state before clicking": checkbox_state,
    "coordinate target clicks once": coordinate_target,
    "action reply explains changes": report_changes,
    "static report says no change within 500 ms": report_static,
    "late report change appears next command": report_late,
    "env values never appear in output or state": env_value,
}
