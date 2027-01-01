#!/usr/bin/env python3
"""ADR-0010: 30 observable gates, 21 P0 / 8 P1 / 1 P2.

Adapted from the measured h2h.py and gap.py fixtures. Run with --tool bkit,
--tool pw, or --tool both. A pass requires every command to exit zero and an
observable page/file effect. Missing features fail; these are capability gates.
Raw command receipts are saved under --output, outside the repository by default.
"""

import argparse
import http.server
import json
import os
import pathlib
import shutil
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from typing import TypedDict

from engine_mode import MODE, PATCHED
from load_gate import full as load_full
from load_gate import short as load_short


class Receipt(TypedDict):
    args: list[str]
    rc: int
    stdout: str
    stderr: str
    seconds: float
    load: dict


ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGES = {
    "late": "<div id=o></div><script>setTimeout(()=>{let b=document.createElement('button');b.id='b';b.textContent='B';b.onclick=()=>o.textContent='ok';document.body.append(b)},1500)</script>",
    "disabled": "<script>window.clicks=0</script><button id=b disabled onclick=\"window.clicks++;o.textContent='ok'\">B</button><div id=o></div><script>setTimeout(()=>b.disabled=false,1500)</script>",
    "covered": "<script>window.clicks=0;window.overlayClicks=0</script><button id=b onclick=\"window.clicks++;o.textContent='ok'\">B</button><div id=o></div><div id=c style='position:fixed;inset:0;background:#ccc' onclick=\"window.overlayClicks++;o.textContent='wrong'\"></div><script>setTimeout(()=>c.remove(),1500)</script>",
    "moving": "<style>@keyframes m{from{transform:translateX(0)}to{transform:translateX(600px)}}#b{animation:m 1.5s linear forwards;width:60px}</style><button id=b onclick=\"o.textContent='ok'\">B</button><div id=o></div>",
    "keys": "<input id=i><div id=o></div><script>let k=[];i.addEventListener('keydown',e=>{k.push(e.key);o.textContent=k.join(',')})</script>",
    "check": "<label><input type=checkbox id=i checked> x</label>",
    "dialog": "<button id=b onclick=\"document.getElementById('o').textContent=confirm('sure?')\">B</button><div id=o></div>",
    "frame": "<iframe id=f src='@OTHER@/inner' width=300 height=100></iframe><div id=o></div><script>onmessage=e=>o.textContent=e.data</script>",
    "inner": "<button id=b onclick=\"parent.postMessage('ok','*')\">Inner</button>",
    "popup": "<a id=b href='/inner' target=_blank>P</a>",
    "drag": "<div id=a draggable=true style='width:50px;height:50px;background:red'>A</div><div id=z style='width:90px;height:90px;background:blue'>Z</div><div id=o></div><script>a.ondragstart=e=>e.dataTransfer.setData('text/plain','ok');z.ondragover=e=>e.preventDefault();z.ondrop=e=>{e.preventDefault();o.textContent=e.dataTransfer.getData('text/plain')}</script>",
    "dark": "<div id=o></div><script>const m=matchMedia('(prefers-color-scheme: dark)');const f=()=>o.textContent=m.matches?'dark':'light';m.onchange=f;f()</script>",
    "net": "<button id=b onclick=\"fetch('/api',{method:'POST',body:'hello-body'}).then(r=>r.text()).then(t=>o.textContent=t)\">B</button><div id=o></div>",
    "tall": "<div id=e style='width:80px;height:40px;background:red'>E</div><div style='height:3000px'>x</div>",
    "plain": "<div id=o>ok</div>",
}


class H(http.server.BaseHTTPRequestHandler):
    def log_message(s, format, *args):
        pass

    def send(s, b, h=()):
        s.send_response(200)
        for k, v in h:
            s.send_header(k, v)
        s.send_header("Content-Length", str(len(b)))
        s.end_headers()
        s.wfile.write(b)

    def do_POST(s):
        s.rfile.read(int(s.headers.get("Content-Length", 0)))
        s.send(b"real", [("X-Probe", "hdr"), ("Content-Type", "text/plain")])

    def do_GET(s):
        if s.path == "/qa-binary":
            return s.send(b"\x00\xff\x01", [("Content-Type", "application/octet-stream")])
        if s.path == "/qa-slow":
            time.sleep(0.3)
            return s.send(b"slow", [("Content-Type", "text/plain")])
        if s.path == "/file":
            return s.send(
                b"a,b\n1,2\n",
                [
                    ("Content-Type", "text/csv"),
                    ("Content-Disposition", 'attachment; filename="r.csv"'),
                ],
            )
        p = s.path.strip("/").split("?")[0]
        if p == "login":
            return s.send(
                b"<p>in",
                [
                    ("Set-Cookie", "sid=1; HttpOnly; Path=/"),
                    ("Content-Type", "text/html"),
                ],
            )
        if p == "logout":
            return s.send(
                b"<p>out",
                [
                    ("Set-Cookie", "sid=; Max-Age=0; Path=/"),
                    ("Content-Type", "text/html"),
                ],
            )
        if p == "me":
            return s.send(
                (
                    "<div id=o>%s</div>"
                    % (
                        "user"
                        if "sid=1" in (s.headers.get("Cookie") or "")
                        else "guest"
                    )
                ).encode(),
                [("Content-Type", "text/html")],
            )
        s.send(
            (
                f"<!doctype html><title>{p}</title>"
                + PAGES.get(p, "none").replace("@OTHER@", OTHER)
            ).encode(),
            [("Content-Type", "text/html")],
        )


class S(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        pass


def srv():
    s = S(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s.server_port


OTHER = f"http://localhost:{srv()}"
U = f"http://127.0.0.1:{srv()}"
OUTPUT_TEXT = "document.getElementById('o').textContent"


def case(name, page, pw, bk, expr=OUTPUT_TEXT, want="ok", raw=None):
    return {
        "name": name,
        "page": page,
        "pw": pw,
        "bkit": bk,
        "expr": expr,
        "want": want,
        "raw": raw,
    }


C = [
    case(
        "wait: element appears after 1.5s (css)",
        "late",
        [["click", "#b"]],
        [["click", "#b"]],
    ),
    case(
        "wait: element enabled after 1.5s",
        "disabled",
        [["click", "#b"]],
        [["click", "#b"]],
    ),
    case(
        "wait: overlay gone after 1.5s", "covered", [["click", "#b"]], [["click", "#b"]]
    ),
    case("wait: element moving 1.5s", "moving", [["click", "#b"]], [["click", "#b"]]),
    case(
        "type fires keydown per key",
        "keys",
        [["click", "#i"], ["type", "ab"]],
        [["click", "#i"], ["type", "ab"]],
        want="a,b",
    ),
    case(
        "press letter a",
        "keys",
        [["click", "#i"], ["press", "a"]],
        [["click", "#i"], ["press", "a"]],
        want="a",
    ),
    case(
        "press Backspace",
        "keys",
        [["click", "#i"], ["press", "Backspace"]],
        [["click", "#i"], ["press", "Backspace"]],
        want="Backspace",
    ),
    case(
        "uncheck is idempotent",
        "check",
        [["uncheck", "#i"], ["uncheck", "#i"]],
        [["uncheck", "#i"], ["uncheck", "#i"]],
        "String(document.getElementById('i').checked)",
        "false",
    ),
    case(
        "accept confirm dialog",
        "dialog",
        [["click", "#b"], ["dialog-accept"]],
        [["click", "#b"], ["dialog-accept"]],
        want="true",
    ),
    case(
        "click inside cross-origin iframe",
        "frame",
        [["click", "#f >> internal:control=enter-frame >> #b"]],
        [["click", "#f #b"]],
    ),
    case("drag and drop", "drag", [["drag", "#a", "#z"]], [["drag", "#a", "#z"]]),
    case(
        "emulate dark mode",
        "dark",
        [["set-color-scheme", "light"], ["set-color-scheme", "dark"]],
        [["set-color-scheme", "light"], ["set-color-scheme", "dark"]],
        want="dark",
    ),
    case(
        "mock response body",
        "net",
        [["route", "**/api", "--body=mocked"], ["click", "#b"]],
        [["route", "**/api", "--body=mocked"], ["click", "#b"]],
        want="mocked",
    ),
    case(
        "login cookie reaches second tab",
        "login",
        [["tab-new", U + "/me"]],
        [["tab-new", U + "/me"]],
        want="user",
    ),
    case(
        "save and reload login state",
        "login",
        [
            ["state-save", "@D@/s.json"],
            ["cookie-clear"],
            ["state-load", "@D@/s.json"],
            ["goto", U + "/me"],
        ],
        [
            ["state-save", "@D@/s.json"],
            ["cookie-clear"],
            ["state-load", "@D@/s.json"],
            ["goto", U + "/me"],
        ],
        want="user",
    ),
    case(
        "POST visible with method and status",
        "net",
        [["click", "#b"], ["requests"]],
        [["click", "#b"], ["requests"]],
        raw=("POST", "200"),
    ),
    case(
        "read a response body",
        "net",
        [["click", "#b"], ["requests"], ["response-body", "2"]],
        [["click", "#b"], ["response-body", "2"]],
        raw=("real",),
    ),
    case(
        "target=_blank opens a usable tab",
        "popup",
        [["click", "#b"], ["tab-list"]],
        [["click", "#b"], ["tabs"]],
        raw=("inner|t1",),
    ),
    case(
        "screenshot of one element",
        "tall",
        [["screenshot", "#e", "--filename=@D@/e.png"]],
        [["screenshot", "#e", "--filename", "@D@/e.png"]],
        raw=("PNG:80x40",),
    ),
    case(
        "full page screenshot",
        "tall",
        [["screenshot", "--full-page", "--filename=@D@/e.png"]],
        [["screenshot", "--full-page", "--filename", "@D@/e.png"]],
        raw=("PNGTALL",),
    ),
    case(
        "record a video",
        "plain",
        [["video-start", "@D@/v.webm"], ["goto", U + "/tall"], ["video-stop"]],
        [["video-start", "@D@/v.webm"], ["video-stop"]],
        raw=("FILE",),
    ),
    case(
        "record a trace",
        "plain",
        [["tracing-start"], ["goto", U + "/tall"], ["tracing-stop"]],
        [["tracing-start"], ["tracing-stop"]],
        raw=("trace",),
    ),
    case(
        "run a script (run-code)",
        "plain",
        [["run-code", "async page => await page.getByText('ok').innerText()"]],
        [["run-code", "async page => await page.getByText('ok').innerText()"]],
        raw=("ok",),
    ),
    case(
        "target by role and name",
        "net",
        [["click", "getByRole('button', { name: 'B' })"]],
        [["click", 'role=button[name="B"]']],
        want="real",
    ),
]

# P0/P1/P2 memberships are the accepted ADR-0010 table, not measured estimates.
P1 = {10, 11, 16, 19, 20, 21, 22, 29}
P2 = {12}
PAGES.update(
    {
        "text": "<h1>Tagihan</h1><p>Total: Rp 125.000</p><table><tr><td>Obat</td><td>3</td></tr></table><button>Bayar</button>",
        "big": "<table id=t></table><script>for(let i=0;i<500;i++){let r=t.insertRow();r.insertCell().textContent='Pasien '+i;let b=document.createElement('button');b.textContent='Buka '+i;b.onclick=()=>document.title='open'+i;r.insertCell().append(b)}</script>",
        "dl": "<a id=b href='/file' download='r.csv'>D</a>",
        "up": '<input id=f type=file multiple onchange="o.textContent=[...this.files].map(x=>x.name).join()"><div id=o></div>',
    }
)
C.extend(
    [
        case(
            "read and find plain text",
            "text",
            [["snapshot"], ["find", "125.000"]],
            [["snapshot"], ["find", "125.000"]],
            raw=("125.000",),
        ),
        case(
            "500 buttons without silent truncation",
            "big",
            [["snapshot"]],
            [["snapshot"], ["snapshot", "--all"]],
            raw=("Buka 499",),
        ),
        case(
            "download saved",
            "dl",
            [["click", "#b"]],
            [["click", "#b"]],
            raw=("DOWNLOAD",),
        ),
        case(
            "upload two files",
            "up",
            [["click", "#f"], ["upload", "@D@/a.txt", "@D@/b.txt"]],
            [["upload", "#f", "a.txt", "b.txt"]],
            want="a.txt,b.txt",
        ),
        case("other tab free while wait runs", "plain", [], [], raw=("PARALLEL",)),
        case("self-signed local HTTPS", "plain", [], [], "location.protocol", "https:"),
        case("ADR-0013 iframe by role", "frame", [["click", "#f >> internal:control=enter-frame >> #b"]], [["click", 'role=button[name="Inner"]']]),
        case("ADR-0013 held confirm dialog", "dialog", [["click", "#b"], ["dialog-accept"]], [["click", "#b"], ["dialog-accept"]], want="true"),
        case("ADR-0020 absolute multi upload", "up", [["click", "#f"], ["upload", "@D@/a.txt", "@D@/b.txt"]], [["upload", "#f", "@D@/a.txt", "@D@/b.txt"]], want="a.txt,b.txt"),
        case("ADR-0020 trusted local HTTPS", "plain", [], [], "location.protocol", "https:"),
        case("ADR-0015 bkit run quoted script", "plain", [["run-code", "async page => await page.evaluate(() => { document.title='script-ran'; })"]], [["run", "script.bkit"]], "document.title", "script-ran"),
        case("ADR-0016 route mock body", "net", [["route", "**/api", "--body=mocked"], ["click", "#b"]], [["route", "**/api", "--body", "mocked"], ["click", "#b"]], want="mocked"),
        case("ADR-0015 decoded MP4 motion", "parity-video", [["video-start", "@D@/v.webm"], ["video-stop"]], [["video-start", "@D@/v.mp4"], ["eval", "new Promise(r=>setTimeout(()=>r(true),1400))"], ["video-stop"]], raw=("DECODED_POSITIONS",)),
        case("ADR-0015 trace folder", "net", [["tracing-start"], ["click", "#b"], ["tracing-stop"]], [["trace-start", "@D@/trace"], ["eval", "console.error('trace-parity')"], ["click", "#b"], ["trace-stop"]], raw=("TRACE_FOLDER",)),
    ]
)


PAGES['parity-video'] = '<style>body{margin:0}#m{width:60px;height:60px;background:red;animation:m 1s infinite alternate linear}@keyframes m{to{transform:translateX(450px)}}</style><div id=m></div>'


class Driver:
    """Isolated session and a receipt for every command, including cleanup."""

    def __init__(self, tool, binary, directory):
        self.tool = tool
        self.d = pathlib.Path(directory)
        self.env = dict(os.environ, BKIT_STATE=str(self.d), BKIT_SESSION="parity")
        self.base = (
            ["playwright-cli", "-s=p" + self.d.name[-10:]] if tool == "pw" else [binary]
        )
        self.log = []

    def go(self, args, timeout=25) -> Receipt:
        args = [a.replace("@D@", str(self.d)) for a in args]
        start = time.monotonic()
        try:
            r = subprocess.run(
                self.base + args,
                cwd=self.d,
                env=self.env,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            row: Receipt = {
                "args": args,
                "rc": r.returncode,
                "stdout": r.stdout,
                "stderr": r.stderr,
                "seconds": 0,
                "load": load_short(),
            }
        except subprocess.TimeoutExpired:
            row = {
                "args": args,
                "rc": 124,
                "stdout": "",
                "stderr": "command timed out; not retried",
                "seconds": 0,
                "load": load_short(),
            }
        row["seconds"] = time.monotonic() - start
        self.log.append(row)
        return row

    def value(self, expression):
        r = self.go((["--raw"] if self.tool == "pw" else []) + ["eval", expression])
        if r["rc"]:
            return None
        try:
            return json.loads(r["stdout"])
        except ValueError:
            return r["stdout"].strip()

    def stop(self):
        return self.go(["close" if self.tool == "pw" else "kill"])


def png_size(path):
    b = path.read_bytes()
    if b[:8] != b"\x89PNG\r\n\x1a\n":
        return (0, 0)
    return struct.unpack(">II", b[16:24])


# ADR-0011 amendment: engine extensions are a separate, explicit test lane.
ENGINE_EXTENSION = {4, 5, 6, 8, 9, 10, 11, 15, 16, 18, 19, 30, 31, 32, 33, 35, 36, 37}


def run_case(tool, binary, ix, output, https):
    c = C[ix]
    load_start = load_full()
    if tool == 'bkit' and ix in GATE_MAPPING:
        replacement = GATE_MAPPING[ix]
        result = dict(tool=tool, scenario=c['name'], engine=MODE,
                      tier='P2' if ix in P2 else 'P1' if ix in P1 else 'P0',
                      status='SUPERSEDED', observed=False, replacement_row=replacement,
                      note=f'ADR command form replaces this row with row {replacement}; replacement remains in the gate',
                      commands=[], load_start=load_start, load_end=load_full())
        (output / f'{tool}-{ix:02}.json').write_text(json.dumps(result, indent=2))
        return result
    if tool == "bkit" and ix in ENGINE_EXTENSION and not PATCHED:
        result = {
            "tool": tool, "scenario": c["name"], "engine": MODE,
            "tier": "P2" if ix in P2 else "P1" if ix in P1 else "P0",
            "status": "DEFERRED_PATCHED", "observed": False,
            "note": "ADR-0011: requires explicit --engine-patched lane", "commands": [],
            "load_start": load_start, "load_end": load_full(),
        }
        (output / f"{tool}-{ix:02}.json").write_text(json.dumps(result, indent=2))
        return result
    d = pathlib.Path(tempfile.mkdtemp(prefix="pq", dir="/tmp"))
    k = Driver(tool, binary, d)
    observed = False
    note = ""
    try:
        (d / "a.txt").write_text("alpha")
        (d / "b.txt").write_text("beta")
        url = (https if ix in (29, 33) else U) + "/" + c["page"]
        # Upload policy is an explicit capability prerequisite, not a silent fallback.
        opening = ["open", url]
        if ix == 27 and tool == "bkit":
            opening += ["--upload-root", str(d), "--lock-origin", U]
        if ix == 31 and tool == "bkit":
            opening += ["--hold-dialogs"]
        if ix == 33 and tool == "bkit":
            opening += ["--trust-localhost"]
        k.go(opening)
        actions = c[tool]
        if ix == 14:
            # ADR-0014: prove an empty new session BEFORE restoring login.
            actions = [
                ["goto", U + "/login"],
                ["state-save", "@D@/s.json"],
                *([["kill"], ["open", U + "/me"]] if tool == "bkit" else [["cookie-clear"], ["goto", U + "/me"]]),
            ]
        if ix == 16 and tool == "pw":
            actions = [["click", "#b"], ["requests"], ["response-body", "2"]]
        if ix == 22:
            (d / "script.js").write_text(
                "async page => { await page.evaluate(() => document.title='script-ran'); }"
            )
            (d / "script.bkit").write_text("eval document.title='script-ran'\n")
            actions = (
                [["run-code", "--filename=script.js"]]
                if tool == "pw"
                else [["run", "script.bkit"]]
            )
        if ix == 34:
            (d / "script.js").write_text(
                "async page => { await page.evaluate(() => document.title='script-ran'); }"
            )
            (d / "script.bkit").write_text("eval \"document.title='script-ran'\"\nexpect text \"ok\"\n")
            actions = (
                [["run-code", "--filename=script.js"]]
                if tool == "pw"
                else [["run", "script.bkit"]]
            )
        if ix in (1, 2):
            # Reset readiness AFTER open so report settling cannot consume the wait.
            k.go(["eval", "(()=>{b.disabled=true;setTimeout(()=>b.disabled=false,1500);return true})()" if ix == 1 else "(()=>{let c=document.createElement('div');c.style='position:fixed;inset:0;background:white';c.onclick=()=>window.overlayClicks++;document.body.append(c);setTimeout(()=>c.remove(),1500);return true})()"])
        for a in actions:
            k.go(a)
        if ix == 11:
            # Both transitions must be visible; host dark mode cannot yield a pass.
            k.go(["set-color-scheme", "light"])
            light = k.value(OUTPUT_TEXT)
            k.go(["set-color-scheme", "dark"])
            observed = light == "light" and k.value(OUTPUT_TEXT) == "dark"
        elif ix == 14:
            guest = k.value(OUTPUT_TEXT)
            k.go(["state-load", str(d / "s.json")])
            k.go(["goto", U + "/me"])
            observed = guest == "guest" and k.value(OUTPUT_TEXT) == "user"
        elif ix in (22, 34):
            observed = k.value("document.title") == "script-ran"
        elif ix == 28:
            k.go(["tab-new", U + "/plain"])
            first, second = ("0", "1") if tool == "pw" else ("default", "t1")
            if tool == "pw":
                # Exercise two actual pages concurrently in the browser context.
                k.go([
                    "run-code",
                    "async page => { const [a,b]=page.context().pages(); "
                    "await a.evaluate(()=>{document.title='waiting';setTimeout(()=>document.title='ready',2000)}); "
                    "await Promise.all([a.waitForFunction(()=>document.title==='ready'), "
                    "(async()=>{const start=Date.now();await b.evaluate(()=>1+1); "
                    "await b.evaluate(ms=>document.title='parallel:'+ms,Date.now()-start)})()]); }",
                ])
                k.go(["tab-select", second])
                title = k.value("document.title")
                observed = isinstance(title, str) and title.startswith("parallel:") and int(title.split(":")[1]) < 1000
            else:
                k.go(
                    [
                        "--tab=" + first,
                        "eval",
                        "(()=>{setTimeout(()=>document.title='ready',2500); return true})()",
                    ]
                )
                waiter = ["--tab=" + first, "wait", "text", "ok"]
                # A delayed text condition prevents an immediate-success false pass.
                k.go(
                    [
                        "--tab=" + first,
                        "eval",
                        "(()=>{document.body.textContent='waiting'; setTimeout(()=>document.body.textContent='ready',2000); return true})()",
                    ]
                )
                waiter[-1] = "ready"
                with ThreadPoolExecutor(2) as pool:
                    a = pool.submit(k.go, waiter)
                    time.sleep(0.2)
                    b = k.go(["--tab=" + second, "eval", "1+1"])
                    a.result()
                observed = (
                    b["rc"] == 0 and b["seconds"] < 1 and json.loads(b["stdout"]) == 2
                )
        elif ix in (18, 19):
            sizes = [png_size(p) for p in d.glob("*.png")]
            ratio = k.value('window.devicePixelRatio') if ix == 18 else 1
            expected = (round(80 * ratio), round(40 * ratio))
            observed = expected in sizes if ix == 18 else any(h > 2500 for _, h in sizes)
            if not observed:
                note = f'PNG sizes {sizes}; expected {expected} at devicePixelRatio={ratio}'
        elif ix == 36 and tool == 'bkit':
            from evidence import decode
            decoded = decode(d / 'v.mp4')
            positions = [x for x in decoded['redPositions'] if x >= 0]
            observed = len(positions) >= 10 and len(set(positions)) >= 8 and max(positions) - min(positions) > 100
        elif ix == 37 and tool == 'bkit':
            folder = d / 'trace'
            timeline = [json.loads(line) for line in (folder / 'timeline.jsonl').read_text().splitlines()]
            console = (folder / 'console.json').read_text()
            requests = (folder / 'requests.json').read_text()
            observed = len(timeline) >= 2 and len(list(folder.glob('step-*.png'))) == len(timeline) and 'trace-parity' in console and '200' in requests and '/api' in requests
        elif ix == 20:
            # Stop must produce a real video file, not just a message saying "saved".
            observed = any(
                p.stat().st_size > 1000 and p.read_bytes()[:4] == b"\x1aE\xdf\xa3"
                for p in d.rglob("*.webm")
            )
        elif ix == 21:
            traces = [p for p in d.rglob("*.trace") if p.is_file() and p.stat().st_size > 50]
            zips = [p for p in d.rglob("*.zip") if zipfile.is_zipfile(p) and any(n.endswith(".trace") for n in zipfile.ZipFile(p).namelist())]
            observed = bool(traces or zips)
        elif ix == 26:
            time.sleep(0.5)
            observed = any(p.read_bytes() == b"a,b\n1,2\n" for p in d.rglob("*.csv"))
        elif ix in (24, 25):
            text = "\n".join(r["stdout"] for r in k.log)
            for p in d.rglob("*.yml"):
                text += p.read_text()
            # ADR-0021 point 20: bounded stdout spills the remainder to a session file.
            for p in d.rglob("output-*.txt"):
                text += p.read_text()
            observed = (
                "125.000" in text
                if ix == 24
                else (
                    "Buka 499" in text
                    and text.count("Buka ") >= 500
                    and (tool != "bkit" or "rows remain" in k.log[-2]["stdout"])
                )
            )
        elif ix == 15:
            text = "\n".join(r["stdout"] for r in k.log)
            for p in d.rglob("*.log"):
                text += p.read_text()
            observed = (
                "POST" in text and "200" in text and k.value(OUTPUT_TEXT) == "real"
            )
        elif ix == 17:
            if tool == "pw":
                k.go(["tab-select", "1"])
            else:
                listing = k.go(["--json", "tabs"])
                tabs = json.loads(listing["stdout"])["tabs"]
                popup = next(tab for tab in tabs if tab != "default")
                k.go(["tab-select", popup])
            observed = (
                k.value("document.querySelector('button')?.textContent") == "Inner"
            )
        elif ix == 16:
            observed = "real" in k.log[-1]["stdout"] and k.value(OUTPUT_TEXT) == "real"
        else:
            time.sleep(0.4)
            observed = str(k.value(c["expr"])) == c["want"]
            if ix in (1, 2):
                observed = observed and k.value("window.clicks") == 1
                if ix == 2:
                    observed = observed and k.value("window.overlayClicks") == 0
    except Exception as exc:
        note = str(exc)
    finally:
        k.stop()
        ok = observed and all(r["rc"] == 0 for r in k.log)
        failed = [r for r in k.log if r["rc"]]
        if failed:
            note = (
                f"{failed[0]['args']}: exit {failed[0]['rc']} "
                + failed[0]["stderr"][:150]
            )
        result = {
            "tool": tool,
            "engine": MODE,
            "scenario": c["name"],
            "tier": "P2" if ix in P2 else "P1" if ix in P1 else "P0",
            "status": "PASS" if ok else "FAIL",
            "observed": observed,
            "note": note,
            "commands": k.log,
            "load_start": load_start, "load_end": load_full(),
        }
        (output / f"{tool}-{ix:02}.json").write_text(json.dumps(result, indent=2))
        shutil.rmtree(d, ignore_errors=True)
    return result


# ADR-0010 still has exactly 30 gates. Accepted ADR command forms map to those rows.
GATE_MAPPING = {8: 31, 9: 30, 12: 35, 20: 36, 21: 37, 22: 34, 29: 33}


def run_gate_case(tool, binary, ix, output, https):
    source = GATE_MAPPING.get(ix, ix) if tool == 'bkit' else ix
    row = run_case(tool, binary, source, output, https)
    row.update(gate_row=ix, source_row=source, tier='P2' if ix in P2 else 'P1' if ix in P1 else 'P0')
    (output / f'{tool}-gate-{ix:02}.json').write_text(json.dumps(row, indent=2))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tool", choices=("bkit", "pw", "both"), default="both")
    parser.add_argument(
        "--binary", default=os.environ.get("BKIT_BIN", str(ROOT / "build/bkit"))
    )
    parser.add_argument(
        "--output",
        type=pathlib.Path,
        default=pathlib.Path(tempfile.mkdtemp(prefix="parity-evidence-")),
    )
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--gate", action="store_true", help="Exactly 30 ADR-0010 rows using the accepted ADR command mapping")
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--stop", type=int, default=None)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    certdir = pathlib.Path(tempfile.mkdtemp(prefix="pqcert", dir="/tmp"))
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            str(certdir / "key.pem"),
            "-out",
            str(certdir / "cert.pem"),
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
        ],
        check=True,
        capture_output=True,
    )
    server = S(("127.0.0.1", 0), H)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certdir / "cert.pem", certdir / "key.pem")
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    https = f"https://localhost:{server.server_port}"
    results = []
    try:
        tools = ("bkit", "pw") if args.tool == "both" else (args.tool,)
        for tool in tools:
            with ThreadPoolExecutor(args.workers) as pool:
                rows = list(
                    pool.map(
                        lambda ix, tool=tool: (run_gate_case if args.gate else run_case)(
                            tool, args.binary, ix, args.output, https
                        ),
                        range(args.start, min(args.stop, 30 if args.gate else len(C)) if args.stop is not None else (30 if args.gate else len(C))),
                    )
                )
            results.extend(rows)
            if args.gate:
                print('ADR-0010 30-row mapping: 8→31 hold dialogs; 9→30 iframe role; 12→35 route --body; 14→new empty session; 20→36 MP4 decoded positions; 21→37 trace folder; 22→34 quoted bkit run; 29→33 trust-localhost', flush=True)
            for row in rows:
                print(
                    f"{tool} {row['tier']} {row['status']:4} {row['scenario']}: {row['note']}",
                    flush=True,
                )
            for tier in ("P0", "P1", "P2"):
                selected = [r for r in rows if r["tier"] == tier]
                print(
                    f"{tool} {tier}: {sum(r['status'] == 'PASS' for r in selected)}/{len(selected)}",
                    flush=True,
                )
        (args.output / "summary.json").write_text(json.dumps(results, indent=2))
        print(f"Evidence: {args.output}")
    finally:
        server.shutdown()
        shutil.rmtree(certdir)
    return 0 if all(r["status"] in ('PASS', 'SUPERSEDED') for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
