# Benchmarks

`bench.py` is a self-contained, stdlib-only harness that compares bkit with similar CLI
browser automation tools on one local HTTP fixture. It measures real CLI subprocess wall
time: process spawn, IPC, and the engine or browser work each tool performs. It does not
modify application source; all sessions, state roots and screenshots live in temporary
directories under `/tmp` and are cleaned up (session close before `rmtree`).

## Tools compared

| Tool | Version in the recorded run | Browser engine | Session model |
| ---- | --------------------------- | -------------- | ------------- |
| bkit | `build/bkit` (v0.1.0) | WebKit via Dormer (local fork) | Session daemon; `BKIT_STATE` + `BKIT_SESSION=bench` per session; close with `kill` |
| playwright-cli | 0.1.25 | Chromium (default headless) | `playwright-cli -s=<unique>`; close with `close` |
| agent-browser | 0.27.0 | Chromium (default headless) | `AGENT_BROWSER_SESSION=<unique>`; close with `close` |
| chrome-devtools-axi | 0.1.34 | Chrome via chrome-devtools-mcp | `CHROME_DEVTOOLS_AXI_SESSION=<unique>`; stop with `stop` |

Excluded on purpose:

- **browser-use** is an LLM-driven TUI/agent that needs a model API and does not expose a
  comparable per-command CLI surface.
- **bnk** is the raw engine JSONL tool (`bnk session`), not a browser CLI for agents.

## Fixture

A Python `ThreadingHTTPServer` on a random loopback port serves:

- `/simple`: `button#btn` (increments a counter in `#n` and sets `#out`), `input#i`,
  `checkbox#c`, `select#s` (`a`/`b`), `<p>READY</p>`, and a 1200 px spacer.
- `/large`: a 300-row table with 300 buttons, plus `<p>READY LARGE</p>`.

## Metrics

1. **Cold open + close** (n=5, fresh session each time): `open URL`, then close
   (`kill` / `close` / `stop`).
2. **Warm per-command latency** (2 warmups, n=15, alternating tool order per iteration):
   one long-lived session per tool; median, p95, mean, min, max.
3. **Large page** (n=8): `snapshot` and `eval` (`document.querySelectorAll("table tr").length`)
   on `/large`, after 2 warmups.
4. **Workflow** (n=5, fresh session): `open`, `snapshot`, `fill #i hello`, `click #btn`,
   `press Enter`, `eval` (`document.querySelector("#i").value + "|" +
   document.querySelector("#n").textContent`), `console`, `requests`/`network`,
   `screenshot`, `resize 800 600`, close.
5. **Loop** (150 sequential evals): `eval "1+1"` in a warm session; per-call stats and
   total wall time.
6. **Semantics**: fresh session per tool; fill `#i` with `hello`, click `#btn`, check
   `#c`, select `#s` `b` (where supported); verify `i=hello`, `n=1`, `c=true`, `s=b`
   (chrome-devtools-axi verifies `i=hello`, `n=1` only), and validate the screenshot PNG
   signature and IHDR dimensions.
7. **Meta**: platform, load averages, tool versions, binary hashes and sizes.

## Run it

```sh
python3 benchmarks/bench.py \
  --bkit build/bkit \
  --engine /path/to/dir/containing/dormer \
  --out benchmarks/results.json
```

- `--bkit` defaults to `build/bkit`.
- `--engine DIR` prepends `DIR` to `PATH` for bkit sessions only (the daemon resolves
  `dormer` from `PATH`). It must contain an executable `dormer`.
- `--tools` selects a comma-separated subset (default: all four tools).
- `--cold-n`, `--warm-n`, `--warmups`, `--large-n`, `--workflow-n`, `--loop-n` override
  sample counts (defaults: 5, 15, 2, 8, 5, 150).

The harness exits non-zero if any measured command returns a non-zero exit code, times
out, or if any semantics check fails. Errors are recorded in `results.json` under
`errors`.

## Exact command mapping

| Logical command | bkit | playwright-cli | agent-browser | chrome-devtools-axi |
| --------------- | ---- | -------------- | ------------- | ------------------- |
| `snapshot` | `snapshot` | `snapshot` | `snapshot` | `snapshot` |
| `eval` | `eval EXPR` | `eval EXPR` | `eval EXPR` | `eval EXPR` |
| `click` | `click #btn` | `click #btn` | `click #btn` | `snapshot`, then `click @<uid>` (combined) |
| `fill` | `fill #i TEXT` | `fill #i TEXT` | `fill #i TEXT` | `snapshot`, then `fill @<uid> TEXT` (combined) |
| `check` | `check #c` | `check #c` | `check #c` | — (no command) |
| `select` | `select #s b` | `select #s b` | `select #s b` | — (no command) |
| `press` | `press Enter` | `press Enter` | `press Enter` | `press Enter` |
| `requests` | `requests` | `requests` | `network requests` | `network` |
| `console` | `console` | `console` | `console` | `console` |
| `screenshot` | `screenshot --filename PATH` | `screenshot --filename=PATH` | `screenshot PATH` | `screenshot PATH` |
| `goto` | `goto URL` | `goto URL` | `open URL` | — (no command) |
| `reload` | `reload` | `reload` | `reload` | — (no command) |
| `resize` | `resize 800 600` | `resize 800 600` | `set viewport 800 600` | `resize 800 600` |
| `status` | `status` | — (no command) | — (no command) | — (no command) |
| close | `kill` | `close` | `close` | `stop` |
| cold open | `open URL` | `open URL` | `open URL` | `open URL` |

Notes:

- **chrome-devtools-axi** requires `@uid` refs from the latest snapshot for `click` and
  `fill`, so those rows are measured as a fresh `snapshot` plus the action and labelled
  `click (snapshot+click)` / `fill (snapshot+fill)`. The workflow includes the same two
  extra snapshots for this tool. Its snapshot UIDs are parsed with
  `uid=(\S+) button "Go"` and `uid=(\S+) textbox`.
- **agent-browser** has no `goto`: navigation is `open URL` on the existing session.
  Network requests are `network requests`, and viewport resize is `set viewport 800 600`.
- **playwright-cli** accepts `screenshot --filename=PATH`; `goto`, `reload` and `resize`
  are native commands.
- **bkit** uses `screenshot --filename PATH`; closing a session is `kill`.
- Every logical command in `results.json` is also stored under `meta.command_mapping`,
  generated from the harness itself.

## Results

Recorded run: 2026-12-30T11:16:20Z on `macOS-26.6.2-arm64-arm-64bit` under high shared load
(load average [22.14, 39.55, 28.12] at start, [19.59, 20.92, 22.7] at end). bkit
`build/bkit` sha256 `545cd5040ee9059da7de0e91a58fb483de5df90b19e176e964103e778a977df0`; engine sha256
`e7e21faf7f72c59a740dac2e9e49a6768954e69b348400043b6b59eda80e384d`. Full statistics are in
[`docs/benchmarks.md`](../docs/benchmarks.md); raw data is in
[`results.json`](results.json) and [`run-output.txt`](run-output.txt). All commands
returned exit code 0, no timeouts occurred, and all semantics checks passed.

### Cold open and close (ms, n=5)

| Tool | Open median | Open p95 | Open mean | Open min | Open max | Close median | Close p95 | Close mean | Close min | Close max |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| bkit | 664.3 | 699.5 | 667.6 | 639.0 | 699.5 | 79.2 | 97.5 | 82.4 | 73.3 | 97.5 |
| playwright-cli | 1319.6 | 1555.6 | 1344.2 | 1151.4 | 1555.6 | 468.7 | 511.3 | 471.4 | 451.2 | 511.3 |
| agent-browser | 1327.0 | 1594.8 | 1366.9 | 1064.0 | 1594.8 | 347.1 | 427.2 | 363.6 | 341.0 | 427.2 |
| chrome-devtools-axi | 4097.8 | 4505.3 | 4126.9 | 3935.1 | 4505.3 | 290.2 | 345.4 | 294.6 | 233.7 | 345.4 |

### Warm commands (median ms, p95 in parentheses, n=15)

| Command | bkit | playwright-cli | agent-browser | chrome-devtools-axi |
| --- | ---: | ---: | ---: | ---: |
| snapshot | 11.8 (13.3) | 262.1 (323.6) | 167.2 (168.6) | 305.1 (341.4) |
| eval | 10.4 (13.7) | 765.3 (799.1) | 165.1 (166.8) | 293.9 (296.6) |
| click | 213.9 (228.5) | 825.8 (882.6) | 169.1 (176.1) | 1077.2 (1109.7) |
| fill | 562.3 (648.1) | 314.2 (366.5) | 167.3 (174.8) | 1057.1 (1112.6) |
| check | 564.2 (659.5) | 274.5 (325.6) | 168.3 (172.5) | — |
| select | 571.6 (593.3) | 272.2 (314.6) | 168.9 (175.4) | — |
| press | 546.5 (561.7) | 801.6 (1512.3) | 175.4 (184.4) | 540.9 (616.0) |
| requests | 13.2 (17.7) | 365.0 (512.2) | 166.6 (177.1) | 114.0 (256.8) |
| console | 11.3 (67.5) | 300.0 (332.5) | 164.7 (167.1) | 101.2 (121.0) |
| screenshot | 12.5 (14.4) | 320.1 (348.6) | 187.7 (197.4) | 131.2 (151.7) |
| goto | 213.1 (221.2) | 334.0 (381.2) | 190.9 (212.7) | — |
| reload | 212.0 (225.2) | 341.8 (575.4) | 194.8 (206.5) | — |
| resize | 545.6 (557.6) | 310.6 (471.7) | 166.8 (172.9) | 99.7 (107.2) |
| status | 10.6 (11.4) | — | — | — |

### Large page (ms, n=8)

| Command | Tool | median | p95 | mean | min | max | n |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| snapshot | bkit | 277.0 | 353.8 | 290.8 | 268.7 | 353.8 | 8 |
| snapshot | playwright-cli | 395.8 | 517.0 | 401.4 | 303.9 | 517.0 | 8 |
| snapshot | agent-browser | 233.5 | 992.6 | 329.8 | 227.2 | 992.6 | 8 |
| snapshot | chrome-devtools-axi | 399.5 | 585.5 | 428.9 | 363.1 | 585.5 | 8 |
| eval | bkit | 10.3 | 16.6 | 12.0 | 9.1 | 16.6 | 8 |
| eval | playwright-cli | 771.1 | 850.0 | 778.7 | 757.5 | 850.0 | 8 |
| eval | agent-browser | 165.7 | 178.5 | 167.0 | 160.8 | 178.5 | 8 |
| eval | chrome-devtools-axi | 302.7 | 318.8 | 304.0 | 289.6 | 318.8 | 8 |

### Workflow (ms, n=5)

| Tool | median | p95 | mean | min | max | n |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| bkit | 2344.1 | 2657.1 | 2403.2 | 2280.8 | 2657.1 | 5 |
| playwright-cli | 5486.3 | 5964.5 | 5596.0 | 5385.1 | 5964.5 | 5 |
| agent-browser | 3163.7 | 11181.1 | 4805.9 | 2898.5 | 11181.1 | 5 |
| chrome-devtools-axi | 8688.7 | 10210.1 | 8837.7 | 7825.4 | 10210.1 | 5 |

### Loop: 150 sequential evals

| Tool | total ms | per-call median | per-call p95 | per-call mean | per-call min | per-call max | n |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| bkit | 1553.0 | 10.0 | 13.4 | 10.3 | 8.3 | 20.8 | 150 |
| playwright-cli | 124468.1 | 754.3 | 1113.4 | 829.5 | 726.8 | 2211.0 | 150 |
| agent-browser | 25560.8 | 166.3 | 191.6 | 170.3 | 159.9 | 267.6 | 150 |
| chrome-devtools-axi | 47441.4 | 295.5 | 432.1 | 316.2 | 280.4 | 921.2 | 150 |

### Semantics

| Tool | All rc 0 | Effects ok | Parsed page state | PNG | PNG bytes | PNG size |
| --- | --- | --- | --- | --- | ---: | --- |
| bkit | True | True | `{"i": "hello", "n": "1", "c": true, "s": "b"}` | True | 16292 | 1024x768 |
| playwright-cli | True | True | `{"i": "hello", "n": "1", "c": true, "s": "b"}` | True | 8647 | 1280x720 |
| agent-browser | True | True | `{"i": "hello", "n": "1", "c": true, "s": "b"}` | True | 8146 | 1280x577 |
| chrome-devtools-axi | True | True | `{"i": "hello", "n": "1", "c": false, "s": "a"}` | True | 48555 | 1200x2029 |


## Caveats

- **Shared host load.** The benchmark runs on a single shared macOS arm64 host; load
  averages at start and end are recorded in `results.json` (`meta.load_avg_*`). Tool
  order alternates every iteration to reduce ordering bias, but timings are not
  isolated from other system activity.
- **Wall-clock CLI subprocess time.** Each sample wraps `subprocess.run` around the CLI
  binary, including process spawn, Node or daemon IPC, and engine/browser work. It does
  not isolate in-page JavaScript time or IPC inside the tool.
- **Default settle behavior.** All tools run with default settings.
  - bkit's default action report waits for the page to settle (150 ms quiet, 500 ms
    for the first change, 2 s overall), so static-page actions (`fill`, `check`,
    `select`, `press`, `resize`) take ~500 ms while visible-change actions (`click`,
    `goto`, `reload`) settle in ~200 ms. `--no-report` skips this wait.
  - playwright-cli defaults to a 500 ms settle after actions (`timeouts.settle ?? 500`),
    plus Node/CLI startup overhead per call. `PLAYWRIGHT_MCP_TIMEOUT_SETTLE=0` disables
    that settle.
  - agent-browser and chrome-devtools-axi have their own per-call Node/bridge overhead
    and action semantics; they are not tuned for this fixture.
- **Snapshot-ref requirement.** chrome-devtools-axi's `click`/`fill` rows are
  snapshot+action combined and should not be compared as single-call actions against
  tools that accept CSS selectors directly.
- **WebKit vs Chromium.** bkit drives WebKit through Dormer; the other three drive
  Chromium/Chrome. Rendering, accessibility trees and input paths differ, so
  snapshot/text cost is not directly comparable across engines.
- **Not a formal benchmark.** Sample sizes are small, the fixture is synthetic, and
  results describe this host and these versions only. Treat them as an order-of-magnitude
  comparison and a reproducible harness, not a statistical claim.
- **Semantics differ by tool.** chrome-devtools-axi has no `check` or `select` command,
  so its semantics check covers `i=hello` and `n=1` only. bkit, playwright-cli and
  agent-browser verify all four effects (`i`, `n`, `c`, `s`).
- **Screenshots differ by renderer.** PNG sizes and dimensions reflect each tool's
  default viewport and browser engine; the check only validates PNG signature and IHDR
  dimensions.
