# Benchmarks

This page records the multi-tool benchmark for bkit and similar CLI browser automation
tools. The harness is [`benchmarks/bench.py`](../benchmarks/bench.py); raw output lives in
[`benchmarks/results.json`](../benchmarks/results.json) and
[`benchmarks/run-output.txt`](../benchmarks/run-output.txt). Exact per-tool command
mapping and the full caveat list are in [`benchmarks/README.md`](../benchmarks/README.md).

## Methodology

- **Fixture**: a local Python HTTP server on a random loopback port.
  - `/simple`: `button#btn` increments a counter in `#n` and sets `#out`; `input#i`;
    `checkbox#c`; `select#s` (`a`/`b`); `<p>READY</p>`; 1200 px spacer.
  - `/large`: 300-row table with 300 buttons.
- **Tools**: bkit (`build/bkit`, local Dormer fork engine), `playwright-cli` 0.1.25,
  `agent-browser` 0.27.0, `chrome-devtools-axi` 0.1.34. All run in per-session temporary
  directories with unique session names; cleanup closes each session before removing its
  temp directory.
- **Timing**: wall-clock around each CLI subprocess (`time.monotonic()`), including
  process spawn, IPC and engine/browser work. No source or configuration was modified for
  the benchmark.
- **Samples**:
  - cold open + close: n=5 fresh sessions;
  - warm commands: 2 warmups, n=15, alternating tool order per iteration;
  - large page: 2 warmups, n=8;
  - workflow: n=5 fresh sessions (open, snapshot, fill `#i` `hello`, click `#btn`, press
    Enter, eval, console, requests/network, screenshot, resize, close);
  - loop: 150 sequential `eval "1+1"` calls in a warm session;
  - semantics: fresh session per tool verifying `i=hello`, `n=1`, `c=true`, `s=b` where
    supported, plus PNG signature and IHDR dimensions.
- **Settings**: all tools run with default settle behavior (bkit action report settle;
  playwright-cli default 500 ms settle; agent-browser and chrome-devtools-axi defaults).
- **chrome-devtools-axi**: `click` and `fill` are measured as a fresh `snapshot` plus the
  action, because it requires `@uid` refs from the latest snapshot. It has no `check`,
  `select`, `goto`, `reload` or `status` commands.

## Environment

| Item | Value |
| ---- | ----- |
| Host | `macOS-26.6.2-arm64-arm-64bit` (arm64) |
| Load average (start) | [22.14, 39.55, 28.12] |
| Load average (end) | [19.59, 20.92, 22.7] |
| Python / Node | 3.12.0 / v22.24.0 |
| bkit | `bkit 0.1.0`, 2308977 bytes, sha256 `545cd5040ee9059da7de0e91a58fb483de5df90b19e176e964103e778a977df0` |
| Engine | local Dormer fork, 6586563 bytes, sha256 `e7e21faf7f72c59a740dac2e9e49a6768954e69b348400043b6b59eda80e384d` |
| playwright-cli | `0.1.25` |
| agent-browser | `agent-browser 0.27.0` |
| chrome-devtools-axi | `0.1.34` |
| Settings | cold n=5, warm n=15 (2 warmups), large n=8, workflow n=5, loop n=150 |

Note: the host was under high shared load during this run (load average 22–40 at
start, ~20 at end), so absolute latencies are higher than an idle machine; the
relative ordering and the harness are the reproducible part.

## Cold open and close

| Tool | Open median | Open p95 | Open mean | Open min | Open max | Close median | Close p95 | Close mean | Close min | Close max |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| bkit | 664.3 | 699.5 | 667.6 | 639.0 | 699.5 | 79.2 | 97.5 | 82.4 | 73.3 | 97.5 |
| playwright-cli | 1319.6 | 1555.6 | 1344.2 | 1151.4 | 1555.6 | 468.7 | 511.3 | 471.4 | 451.2 | 511.3 |
| agent-browser | 1327.0 | 1594.8 | 1366.9 | 1064.0 | 1594.8 | 347.1 | 427.2 | 363.6 | 341.0 | 427.2 |
| chrome-devtools-axi | 4097.8 | 4505.3 | 4126.9 | 3935.1 | 4505.3 | 290.2 | 345.4 | 294.6 | 233.7 | 345.4 |

## Warm commands

Median CLI wall time in milliseconds; p95 in parentheses. n=15 after 2 warmups. The
chrome-devtools-axi `click` and `fill` rows are snapshot+action combined.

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

Full statistics per command and tool:

| Command | Tool | median | p95 | mean | min | max | n |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| snapshot | bkit | 11.8 | 13.3 | 12.1 | 9.8 | 20.6 | 15 |
| snapshot | playwright-cli | 262.1 | 323.6 | 272.3 | 244.8 | 325.6 | 15 |
| snapshot | agent-browser | 167.2 | 168.6 | 166.6 | 162.1 | 169.4 | 15 |
| snapshot | chrome-devtools-axi | 305.1 | 341.4 | 313.9 | 299.2 | 354.6 | 15 |
| eval | bkit | 10.4 | 13.7 | 10.9 | 9.0 | 15.7 | 15 |
| eval | playwright-cli | 765.3 | 799.1 | 772.2 | 743.9 | 809.4 | 15 |
| eval | agent-browser | 165.1 | 166.8 | 164.8 | 159.4 | 171.2 | 15 |
| eval | chrome-devtools-axi | 293.9 | 296.6 | 293.2 | 287.3 | 300.1 | 15 |
| click | bkit | 213.9 | 228.5 | 215.4 | 192.9 | 234.2 | 15 |
| click | playwright-cli | 825.8 | 882.6 | 830.9 | 783.5 | 902.9 | 15 |
| click | agent-browser | 169.1 | 176.1 | 172.2 | 166.7 | 210.4 | 15 |
| click | chrome-devtools-axi (snapshot+click) | 1077.2 | 1109.7 | 1089.7 | 1058.0 | 1176.6 | 15 |
| fill | bkit | 562.3 | 648.1 | 581.9 | 539.4 | 667.0 | 15 |
| fill | playwright-cli | 314.2 | 366.5 | 318.3 | 276.4 | 395.6 | 15 |
| fill | agent-browser | 167.3 | 174.8 | 168.6 | 164.0 | 182.0 | 15 |
| fill | chrome-devtools-axi (snapshot+fill) | 1057.1 | 1112.6 | 1068.9 | 1044.4 | 1117.3 | 15 |
| check | bkit | 564.2 | 659.5 | 578.0 | 521.8 | 675.0 | 15 |
| check | playwright-cli | 274.5 | 325.6 | 279.6 | 237.3 | 401.3 | 15 |
| check | agent-browser | 168.3 | 172.5 | 168.6 | 160.5 | 176.4 | 15 |
| check | chrome-devtools-axi | — | — | — | — | — | — |
| select | bkit | 571.6 | 593.3 | 572.7 | 549.9 | 594.4 | 15 |
| select | playwright-cli | 272.2 | 314.6 | 284.0 | 247.2 | 417.1 | 15 |
| select | agent-browser | 168.9 | 175.4 | 169.0 | 161.3 | 182.5 | 15 |
| select | chrome-devtools-axi | — | — | — | — | — | — |
| press | bkit | 546.5 | 561.7 | 548.5 | 516.0 | 667.9 | 15 |
| press | playwright-cli | 801.6 | 1512.3 | 1021.8 | 759.6 | 2995.6 | 15 |
| press | agent-browser | 175.4 | 184.4 | 174.9 | 163.1 | 186.1 | 15 |
| press | chrome-devtools-axi | 540.9 | 616.0 | 559.0 | 515.9 | 623.9 | 15 |
| requests | bkit | 13.2 | 17.7 | 13.2 | 9.3 | 18.3 | 15 |
| requests | playwright-cli | 365.0 | 512.2 | 415.1 | 295.4 | 1117.5 | 15 |
| requests | agent-browser | 166.6 | 177.1 | 168.1 | 162.3 | 186.2 | 15 |
| requests | chrome-devtools-axi | 114.0 | 256.8 | 158.1 | 90.9 | 670.1 | 15 |
| console | bkit | 11.3 | 67.5 | 20.4 | 9.5 | 97.0 | 15 |
| console | playwright-cli | 300.0 | 332.5 | 302.3 | 267.2 | 376.2 | 15 |
| console | agent-browser | 164.7 | 167.1 | 164.8 | 159.8 | 168.1 | 15 |
| console | chrome-devtools-axi | 101.2 | 121.0 | 106.8 | 89.0 | 155.7 | 15 |
| screenshot | bkit | 12.5 | 14.4 | 13.8 | 11.3 | 28.9 | 15 |
| screenshot | playwright-cli | 320.1 | 348.6 | 324.9 | 292.1 | 379.5 | 15 |
| screenshot | agent-browser | 187.7 | 197.4 | 188.9 | 178.5 | 202.1 | 15 |
| screenshot | chrome-devtools-axi | 131.2 | 151.7 | 135.1 | 118.2 | 158.0 | 15 |
| goto | bkit | 213.1 | 221.2 | 214.7 | 209.5 | 223.8 | 15 |
| goto | playwright-cli | 334.0 | 381.2 | 349.0 | 306.7 | 522.1 | 15 |
| goto | agent-browser | 190.9 | 212.7 | 196.7 | 182.3 | 270.7 | 15 |
| goto | chrome-devtools-axi | — | — | — | — | — | — |
| reload | bkit | 212.0 | 225.2 | 213.6 | 205.6 | 229.8 | 15 |
| reload | playwright-cli | 341.8 | 575.4 | 384.0 | 313.7 | 693.5 | 15 |
| reload | agent-browser | 194.8 | 206.5 | 196.5 | 185.0 | 212.4 | 15 |
| reload | chrome-devtools-axi | — | — | — | — | — | — |
| resize | bkit | 545.6 | 557.6 | 548.5 | 532.0 | 595.9 | 15 |
| resize | playwright-cli | 310.6 | 471.7 | 334.2 | 284.9 | 512.2 | 15 |
| resize | agent-browser | 166.8 | 172.9 | 172.3 | 162.4 | 252.0 | 15 |
| resize | chrome-devtools-axi | 99.7 | 107.2 | 99.6 | 90.4 | 119.6 | 15 |
| status | bkit | 10.6 | 11.4 | 10.4 | 8.8 | 11.6 | 15 |
| status | playwright-cli | — | — | — | — | — | — |
| status | agent-browser | — | — | — | — | — | — |
| status | chrome-devtools-axi | — | — | — | — | — | — |

## Large page (300 rows, 300 buttons)

n=8 after 2 warmups.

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

## Workflow

Fresh session per iteration (n=5): open, snapshot, fill `#i` `hello`, click `#btn`, press
Enter, eval `document.querySelector("#i").value + "|" + document.querySelector("#n").textContent`,
console, requests/network, screenshot, resize 800×600, close. For chrome-devtools-axi,
fill and click each include a fresh snapshot.

| Tool | median | p95 | mean | min | max | n |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| bkit | 2344.1 | 2657.1 | 2403.2 | 2280.8 | 2657.1 | 5 |
| playwright-cli | 5486.3 | 5964.5 | 5596.0 | 5385.1 | 5964.5 | 5 |
| agent-browser | 3163.7 | 11181.1 | 4805.9 | 2898.5 | 11181.1 | 5 |
| chrome-devtools-axi | 8688.7 | 10210.1 | 8837.7 | 7825.4 | 10210.1 | 5 |

## Loop: 150 sequential evals

`eval "1+1"` in a warm session; per-call stats and total wall time for all 150 calls.

| Tool | total ms | per-call median | per-call p95 | per-call mean | per-call min | per-call max | n |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| bkit | 1553.0 | 10.0 | 13.4 | 10.3 | 8.3 | 20.8 | 150 |
| playwright-cli | 124468.1 | 754.3 | 1113.4 | 829.5 | 726.8 | 2211.0 | 150 |
| agent-browser | 25560.8 | 166.3 | 191.6 | 170.3 | 159.9 | 267.6 | 150 |
| chrome-devtools-axi | 47441.4 | 295.5 | 432.1 | 316.2 | 280.4 | 921.2 | 150 |

## Semantics

Each tool opens a fresh session on `/simple`, fills `#i` with `hello`, clicks `#btn`,
checks `#c`, selects `#s` `b` (when supported), reads the page state with `eval`, and
writes a PNG screenshot. All commands must exit 0, the page effects must match, and the
PNG must be valid.

| Tool | All rc 0 | Effects ok | Parsed page state | PNG | PNG bytes | PNG size |
| --- | --- | --- | --- | --- | ---: | --- |
| bkit | True | True | `{"i": "hello", "n": "1", "c": true, "s": "b"}` | True | 16292 | 1024x768 |
| playwright-cli | True | True | `{"i": "hello", "n": "1", "c": true, "s": "b"}` | True | 8647 | 1280x720 |
| agent-browser | True | True | `{"i": "hello", "n": "1", "c": true, "s": "b"}` | True | 8146 | 1280x577 |
| chrome-devtools-axi | True | True | `{"i": "hello", "n": "1", "c": false, "s": "a"}` | True | 48555 | 1200x2029 |

Median ratio versus bkit (higher means the other tool is slower; below 1× means bkit's default action report settle made bkit slower for that command):

| Command | playwright-cli / bkit | agent-browser / bkit | chrome-devtools-axi / bkit |
| --- | ---: | ---: | ---: |
| snapshot | 22.3× | 14.2× | 25.9× |
| eval | 73.9× | 15.9× | 28.4× |
| click | 3.9× | 0.8× | 5.0× |
| fill | 0.6× | 0.3× | 1.9× |
| check | 0.5× | 0.3× | — |
| select | 0.5× | 0.3× | — |
| press | 1.5× | 0.3× | 1.0× |
| requests | 27.7× | 12.6× | 8.6× |
| console | 26.5× | 14.5× | 8.9× |
| screenshot | 25.6× | 15.0× | 10.5× |
| goto | 1.6× | 0.9× | — |
| reload | 1.6× | 0.9× | — |
| resize | 0.6× | 0.3× | 0.2× |
| status | — | — | — |

## Caveats

- Single shared macOS arm64 host; load averages are recorded in `results.json`. Tool
  order alternates per iteration, but timings are not isolated from other system load.
- Timings are wall-clock CLI subprocess time, not in-page JavaScript time or internal
  IPC latency.
- Default settle behavior differs by tool. bkit's default action report waits for page
  changes (150 ms quiet, 500 ms first change, 2 s overall; `--no-report` skips it);
  playwright-cli defaults to a 500 ms settle (`PLAYWRIGHT_MCP_TIMEOUT_SETTLE=0` skips
  it); agent-browser and chrome-devtools-axi use their own defaults.
- chrome-devtools-axi `click`/`fill` include a fresh snapshot to obtain `@uid` refs and
  are not single-call comparisons.
- bkit uses WebKit (Dormer); playwright-cli, agent-browser and chrome-devtools-axi use
  Chromium/Chrome. Snapshot/text costs and screenshot sizes are not directly comparable
  across rendering engines.
- This is not a formal benchmark: small sample sizes, one synthetic fixture, one host.
- browser-use is excluded (LLM-driven TUI requiring a model API); bnk is the raw engine
  JSONL tool, not a browser CLI.
