<p align="center">
  <img src="assets/logo.svg" alt="bkit" width="240">
</p>

<p align="center">
  <a href="https://github.com/bangadam/bkit/actions/workflows/ci.yml"><img src="https://github.com/bangadam/bkit/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT"></a>
  <a href="https://github.com/anomalyco/blood"><img src="https://img.shields.io/badge/Blood-0.0.19-orange.svg" alt="Blood 0.0.19"></a>
  <a href="#requirements"><img src="https://img.shields.io/badge/macOS-14%2B%20Apple%20Silicon-lightgrey.svg" alt="macOS 14+ Apple Silicon"></a>
</p>

**bkit is a fast, scriptable browser automation CLI for macOS, built on Blood and the
Dormer WebKit engine.** It gives agents and developers a small terminal command surface
with stable element refs, explicit sessions, change reports, evidence capture and a
built-in script runner.

> **Status: alpha (v0.1.1).** bkit is pre-1.0 software built on Blood 0.0.19 (itself
> pre-alpha). The command contract, output formats and engine integration may change.
> bkit is **not** a drop-in Playwright replacement: it is WebKit-only on macOS, and
> `playwright-cli` remains the tool for final Chromium evidence (ADR-0010).

> **Engine availability:** full keyboard typing, `read REF`, PDF, emulation, held
> dialogs, trace/video, mocks and state save/load require the local Dormer fork.
> The fork is not public. The pinned public engine supports the baseline commands;
> see the [capability matrix](docs/engine.md#pinned-engine-vs-local-fork) before
> choosing a workflow.

## Features

- **Fast repeated commands.** A session daemon holds one `dormer session` process
  alive, so warm commands avoid the engine cold start. In the local benchmark, warm
  `snapshot`/`eval` take ~10 ms of CLI wall time versus hundreds of milliseconds for
  Node-based CLIs.
- **Stable refs with staleness checks.** `bkit snapshot` prints page text and
  interactive elements as `e1 button "Save"`, `e2 textbox "Name"`. Unchanged elements
  keep their refs across snapshots. Navigation, removed elements, or changed
  role/name invalidate refs (`stale_ref`, exit 6) before an action is sent.
- **Action change reports.** After an action, bkit prints the URL, changed rows
  (`+`, `~`, `-`) and console errors, so an agent can see the effect without another
  snapshot.
- **Explicit sessions and parallel tabs.** Sessions are named per project (or `-s`),
  tabs in one session share a login profile, different tabs run concurrently, and
  `--tab NAME` targets a tab without moving focus.
- **Readable page inspection.** `snapshot`, `read`, `find`, `eval`, `console`,
  `requests`, `wait` and `status`, with bounded text output, `--json`/`--raw`
  unbounded output, and explicit truncation markers.
- **Evidence and mocks.** MP4 video with a timeline and element/pointer overlays,
  trace folders with per-step screenshots, and fetch/XHR mocks with `[mock]`
  provenance.
- **Script and test runner.** `bkit run FILE` executes a list of bkit commands;
  `bkit test PATH...` runs `.bkit` specs with isolated profiles, `expect` proof
  commands, workers, `results.json` and JUnit XML.
- **Secrets-aware.** `--env` values are redacted from reports and traces, `state-save`
  files are `0600` and never overwritten, password inputs are refused, and
  page content is always treated as data.
- **Honest limits.** Unsupported engine capabilities fail with `unsupported_backend`
  instead of being faked.

## How it works

```text
bkit COMMAND  ──wire v1 (Unix socket)──▶  session daemon  ──envelope v2 (JSONL)──▶  dormer session  ──▶  WebKit
```

- `bkit` is one small Blood binary. `open` starts a per-session daemon that owns one
  `dormer session` child and the tab list; every other command is a short-lived client
  that sends one JSON line and prints the reply.
- The daemon keeps per-tab ref maps and snapshot generations, action reports, dialogs,
  active video/trace recordings and network mocks.
- On `open`, bkit probes the engine schema from `dormer list` and checks the required
  web tools. Optional capabilities (fill, real key events, PDF, emulation, mocks,
  video/trace, state save/load, ...) are detected from the schema.
- Engine errors are passed through with distinct exit codes. Read-only commands retry
  once on `timeout`; actions retry only after a rejected `occluded_target` or
  `operation_failed` outcome while budget remains.

See [docs/architecture.md](docs/architecture.md) for the full design.

## Requirements

- **macOS 14+ on Apple Silicon**, with an active GUI login session.
- **[Blood](https://github.com/anomalyco/blood) 0.0.19** on `PATH` (`blood --version`).
- **Dormer engine** (`dormer`) on `PATH`. The pinned upstream engine is
  [`danielwh2/dormer@24a24bd`](https://github.com/danielwh2/dormer); bkit probes its
  schema and works with it. A local fork adds extended features (full keyboard, real
  key events, PDF, emulation, held dialogs, trace/video, mocks, `read REF`, state
  save/load, and more); see [docs/engine.md](docs/engine.md) for the capability matrix.
- **Rust** only if you build Dormer from source (follow the upstream instructions).
- **Python 3** for the test suites and benchmark harness.

For tests, point the suites at an engine with `BKIT_PINNED_ENGINE=/absolute/path/to/dormer`
(or put `dormer` on `PATH`). See [Testing](#testing).

## Build and install

```sh
curl -fsSL https://blood-lang.org/install.sh -o /tmp/blood-install.sh
sh /tmp/blood-install.sh --version 0.0.19
export PATH="$HOME/.blood/bin:$PATH"
export BLOOD_TOOLCHAIN=0.0.19
blood --version                 # must print blood 0.0.19
blood pkg fetch                 # once per machine: fetch the locked regex package
blood check
blood test
blood build bkit.main --release -o build/bkit
```

The installer accepts `--version 0.0.19` to install that exact toolchain.
If you already have Blood, you can instead run `blood toolchain install 0.0.19`.
`BLOOD_TOOLCHAIN=0.0.19` selects an installed toolchain; it does not install it.

The binary is written to `build/bkit` (about 2.3 MB in release mode). Optionally link it
somewhere on your `PATH`:

```sh
ln -s "$PWD/build/bkit" ~/.local/bin/bkit
```

## Quickstart

```sh
bkit open http://127.0.0.1:8000/             # start daemon + tab (default about:blank)
bkit snapshot                                # page text + e1 button "Go", e2 textbox "Name", ...
bkit click e1                                # act on a ref; prints a change report
bkit fill e2 "hello" --submit                # clear, fill, press Enter
bkit eval "document.querySelector('#n').textContent"
bkit screenshot --filename shot.png          # refuses to overwrite an existing file
bkit wait text "READY" --timeout 5000
bkit status                                  # url, title, viewport, active tab
bkit close                                   # close the tab, keep the session
bkit kill                                    # stop daemon and clean up the session
```

Session name priority is `-s NAME`, then `BKIT_SESSION`, then a project-folder hash.
State lives in `$BKIT_STATE` → `$HOME/.local/state/bkit` → `/tmp/bkit-state`; session
directories are `0700` and socket paths must stay within 100 bytes (macOS `sun_path`).

## Command overview

| Area | Commands |
| ---- | -------- |
| Session | `open`, `close`, `kill`, `status`, `tabs`, `tab-new`, `tab-select`, `tab-close`, `list`, `downloads`, `wait` |
| Navigation | `goto`, `back`/`go-back`, `forward`/`go-forward`, `reload`, `resize` |
| Inspection | `snapshot`, `read`, `find`, `eval`, `screenshot`, `console`, `requests`, `request`, `response-body`, `pdf`, `set-color-scheme`, `set-media` |
| Actions | `click`, `dblclick`, `hover`, `right-click`, `type`, `fill`, `check`, `uncheck`, `press`, `select`, `scroll`, `upload`, `drag`, `dialog-accept`, `dialog-dismiss`, `state-save`, `state-load` |
| Evidence | `video-start`, `video-stop`, `mark`, `pointer`, `trace-start`, `trace-stop` |
| Mocks | `route`, `route-list`, `unroute` |
| Runner | `run`, `test`, `expect` |
| Meta | `help`, `version` |

Full flags, arguments and exit codes are in [docs/commands.md](docs/commands.md).

## Scripts, runner, video and mocks

Run a file of bkit commands until the first failure (`#` comments, `${NAME}` from the
environment; environment values are never printed):

```sh
bkit run flow.bkit
```

Write proof-based specs and run them with isolated profiles, workers and reports:

```text
# cart.bkit
case "cart keeps items"
open ${BASE_URL}/cart
click role=button[name="Add"]
expect text "2 items"
```

```sh
bkit test cart.bkit --workers 4 --report /tmp/cart-report
```

Capture evidence around real interactions:

```sh
bkit video-start /tmp/proof.mp4     # MP4 H.264 + /tmp/proof.mp4.timeline.jsonl
bkit mark e3                        # draw element box in recorded pixels
bkit pointer on
bkit video-stop
bkit trace-start /tmp/trace         # timeline, step-N.png, console.json, requests.json
bkit trace-stop
```

Mock fetch/XHR traffic (marked `[mock]` everywhere; never valid as real E2E proof):

```sh
bkit route '**/api' --body '{"ok":true}' --status 201
bkit route-list
bkit unroute
```

## Benchmarks

`benchmarks/bench.py` compares bkit with similar CLI browser tools on one local HTTP
fixture, measuring real CLI subprocess wall time on a warm session (2 warmups, n=15,
alternating tool order), fresh-session cold open/close (n=5), a 300-row large page
(n=8), an 11-step workflow (n=5), and 150 sequential evals. The run below used bkit
`build/bkit` with the local Dormer fork engine on macOS arm64.

| Metric | bkit | playwright-cli | agent-browser | chrome-devtools-axi |
| --- | ---: | ---: | ---: | ---: |
| Cold open (median, n=5) | 664.3 ms | 1319.6 ms | 1327.0 ms | 4097.8 ms |
| Cold close (median, n=5) | 79.2 ms | 468.7 ms | 347.1 ms | 290.2 ms |
| Warm snapshot (median, n=15) | 11.8 ms | 262.1 ms | 167.2 ms | 305.1 ms |
| Warm eval (median, n=15) | 10.4 ms | 765.3 ms | 165.1 ms | 293.9 ms |
| Warm click (median, n=15) | 213.9 ms | 825.8 ms | 169.1 ms | 1077.2 ms * |
| Warm requests (median, n=15) | 13.2 ms | 365.0 ms | 166.6 ms | 114.0 ms |
| Warm screenshot (median, n=15) | 12.5 ms | 320.1 ms | 187.7 ms | 131.2 ms |
| Large-page snapshot (median, n=8) | 277.0 ms | 395.8 ms | 233.5 ms | 399.5 ms |
| Workflow, 11 steps (median, n=5) | 2344.1 ms | 5486.3 ms | 3163.7 ms | 8688.7 ms |
| 150 sequential evals (total) | 1.55 s | 124.47 s | 25.56 s | 47.44 s |

All four tools passed the semantics check (page effects `i=hello`, `n=1`, plus `c=true`, `s=b` where supported; valid PNG screenshot) with zero non-zero exits or timeouts. `*` chrome-devtools-axi `click`/`fill` are measured as a fresh `snapshot` plus the action because it requires `@uid` refs from the latest snapshot. The run took place under high shared-host load (load average 22–40); see [benchmarks/README.md](benchmarks/README.md) for caveats and the exact command mapping.

Full methodology, command mapping and caveats (shared host load, default settle
behavior, Chromium vs WebKit, snapshot-ref requirements) are in
[benchmarks/README.md](benchmarks/README.md) and [docs/benchmarks.md](docs/benchmarks.md).
Raw results: [`benchmarks/results.json`](benchmarks/results.json) and
[`benchmarks/run-output.txt`](benchmarks/run-output.txt).

## Documentation

- [Command reference](docs/commands.md)
- [Architecture](docs/architecture.md)
- [Engine guide](docs/engine.md)
- [Design decisions (English overview of ADRs)](docs/design-decisions.md)
- [ADR records](docs/adr/README.md) (Indonesian design records)
- [Benchmarks](docs/benchmarks.md)
- [Glossary](docs/glossary.md) (Indonesian)
- [Contributing](CONTRIBUTING.md), [Code of Conduct](CODE_OF_CONDUCT.md), [Security](SECURITY.md), [Changelog](CHANGELOG.md)
- [Agent skill](skills/bkit/SKILL.md)
- [Annotated proof video driver for the annotated-e2e-acceptance skill](integrations/annotated-e2e-acceptance/README.md)

## Testing

CI runs `blood check`, `blood test`, the release build and the `SKILL.md` example parser
check on macOS 15 (Apple Silicon). Integration suites need a real Dormer engine:

```sh
BKIT_BIN=build/bkit python3 tests/smoke_05.py
python3 tests/acceptance.py
python3 tests/agent.py --binary build/bkit --output /tmp/agent-evidence
python3 tests/parity.py --gate --tool both --binary build/bkit --output /tmp/parity-evidence
python3 tests/skill.py --binary "$PWD/build/bkit" --file skills/bkit/SKILL.md --output /tmp/skill.json
```

- Suites default to the **PINNED** engine (resolution: `BKIT_PINNED_ENGINE`, then
  `dormer` on `PATH`). `--engine-patched` requires
  `BKIT_PATCHED_ENGINE=/absolute/path/to/dormer` and tests fork-only features
  separately; report PINNED and PATCHED results separately.
- `tests/skill.py` runs the binary from a temporary directory, so pass an absolute
  `--binary` path (or omit it for the default `build/bkit`).
- `tests/video_positions.swift` decodes recorded MP4 frames to verify motion rather
  than trusting frame counts or hashes.
- The benchmark harness needs all compared tools installed; see
  [benchmarks/README.md](benchmarks/README.md).

## Limitations

- **WebKit only, macOS only.** macOS 14+ Apple Silicon with an active GUI login
  session. No Chromium, Firefox, Edge, or multi-browser support.
- **Alpha software.** Built on Blood 0.0.19 (pre-alpha); command surface and behavior
  may change before 1.0.
- **No Playwright compatibility claim and no `run-code`.** bkit exposes a small,
  explicit command surface; `playwright-cli` remains the tool for final Chromium
  evidence.
- **Engine-dependent features.** On the pinned engine, `type` uses DOM insertion
  and reports `typed without key events`; `fill` uses that path with clearing. On
  the fork, `type` sends real key events (non-keyboard text uses insertion), while
  `fill` sets the value directly;
  `data:` URLs are rejected (use loopback HTTP fixtures); `console.error` from `eval`
  loses its text; `read REF`, full keyboard, PDF, emulation, held dialogs, trace,
  video, mocks and state save/load require the local Dormer fork and fail with
  `unsupported_backend` on the pinned engine.
- **Runner is deliberately not a language.** No branches, loops or functions inside
  `.bkit` specs; use shell or Python that calls `bkit`.
- **Socket path limit.** If `<state-root>/sessions/<name>/sock` exceeds 100 bytes,
  commands fail with usage exit 2 and suggest a shorter `BKIT_STATE`.

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) and follow the
[Code of Conduct](CODE_OF_CONDUCT.md). For security issues, use the private process in
[SECURITY.md](SECURITY.md). Design decisions are recorded in [docs/adr/](docs/adr/);
existing ADRs are preserved as Indonesian design records, and
[docs/design-decisions.md](docs/design-decisions.md) provides an English overview.

## License

[MIT](LICENSE) © 2026 Muhammad Meganata Adam.

## Acknowledgements

- [Blood](https://github.com/anomalyco/blood) — the language and compiler (MIT,
  Copyright 2026 Anomaly).
- [Dormer](https://github.com/danielwh2/dormer) — the WebKit automation engine (MIT,
  Copyright 2026 Daniel White).
- [Playwright CLI](https://github.com/microsoft/playwright-cli),
  [agent-browser](https://github.com/vercel-labs/agent-browser) and
  [chrome-devtools-axi](https://github.com/brookcs3/chrome-devtools-axi) — the tools
  compared in the benchmark.
