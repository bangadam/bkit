# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html)
once it reaches 1.0. While alpha, minor versions may change the command contract.

## [Unreleased]

### Added

- **Pages that never finish loading stay usable.** `open`, `tab-new`, `goto`, `reload`,
  `back` and `forward` succeed with `still loading` when a resource hangs after the page
  already has content, instead of failing and losing the tab. A script that hangs in the
  page's head still fails, because the browser has no content yet. Needs the engine fork;
  the public engine still fails, with a clearer message.
- **`late change:` line.** When a page rewrites a field after the action was reported,
  the next page command says so once. Nothing is stored in the page.

### Changed

- `fill`, `select`, `resize` and a `check` that is already satisfied no longer wait
  500 ms when bkit has verified the result itself.
- Input on a page WebKit has not drawn yet is refused with an explanation instead of a
  timeout.

### Fixed

- `fill`, `select`, `check` and `uncheck` report the value after the page has reacted,
  and say so when it differs from the requested one.
- An action after an `open` that left no tab answers `no_tab` at once instead of
  waiting for its whole deadline.

## [0.1.1] - 2026-12-31

### Fixed

- Install exactly Blood 0.0.19 in CI and document explicit installation. Selecting
  `BLOOD_TOOLCHAIN` does not download a missing toolchain.
- Fetch the locked `regex` package before checking. Without it, a machine with an
  empty Blood cache failed at `blood check`.
- Check the exact CLI version in CI; update checkout to v6 and upload-artifact to v7.
- Document the private local fork requirement near the top of the README and
  distinguish pinned DOM typing from fork key events and direct `fill`.
- Correct ADR implementation statuses while keeping the real-agent trial and
  adoption gate open. Record fork pin `ebede87f662e8ffc4e56dfa26c8564d4a780bc30`
  and its private backup without publishing a backup URL.
- Correct the stable-ref description: unchanged elements retain refs across snapshots.

## [0.1.0] - 2026-12-30

Initial public alpha release of the bkit CLI, packaged as an open-source repository.

### Added

- **Session daemon CLI** written in Blood 0.0.19 on top of the Dormer engine
  (WebKit on macOS 14+ Apple Silicon). `bkit open` starts a daemon holding one
  `dormer session` process; later commands talk to it over a Unix socket.
- **Stable element refs**: `snapshot` prints page text and interactive elements with
  `eN role "name"` refs; refs go stale on navigation or DOM replacement and are
  rejected with `stale_ref` (exit 6) before any action is sent.
- **Inspection commands**: `snapshot`, `read`, `find`, `eval`, `screenshot`,
  `console`, `requests`, `request`, `response-body`, `wait`, `status`.
- **Action commands**: `click`, `dblclick`, `hover`, `right-click`, `type`, `fill`,
  `check`, `uncheck`, `press`, `select`, `scroll`, `upload`, `drag`, plus dialog
  handling (`open --hold-dialogs`, `dialog-accept`, `dialog-dismiss`).
- **Navigation and tabs**: `goto`, `back`/`go-back`, `forward`/`go-forward`,
  `reload`, `resize`, `tabs`, `tab-new`, `tab-select`, `tab-close`, `close`,
  `--tab NAME`, and parallel work across tabs.
- **Downloads and state**: `downloads`, `wait download`, `state-save`, `state-load`,
  `open --persistent`, `open --download-dir`, `tab-new --isolated`.
- **E2E evidence**: `video-start`/`video-stop` (MP4 H.264 with `.timeline.jsonl`),
  `mark`, `pointer`, `trace-start`/`trace-stop` (timeline, per-step PNGs, console,
  requests), and a Swift frame decoder (`tests/video_positions.swift`).
- **Network mocks**: `route`, `route-list`, `unroute` for fetch/XHR with `[mock]`
  provenance in requests, timeline and runner output.
- **Script and test runner**: `bkit run FILE` and `bkit test PATH... [--workers N]
  [--report DIR]` with `expect text|selector|url`, JUnit XML, `results.json`, and
  failure artifacts.
- **Agent ergonomics**: default action change reports, `--json`/`--raw` unbounded
  output, `--timeout`, project-derived session names, strict flag validation, and
  `skills/bkit/SKILL.md`.
- **Documentation**: English README, command reference, architecture, engine guide,
  design decision overview, benchmarks, ADR/spec records (Indonesian), glossary.
- **Community files and CI**: contributing guide, Contributor Covenant 2.1, security
  policy, issue templates, pull request template, GitHub Actions CI on macOS 15
  (Apple Silicon), and MIT license.
- **Benchmark harness**: `benchmarks/bench.py` comparing bkit with `playwright-cli`,
  `agent-browser` and `chrome-devtools-axi` on a local HTTP fixture.

### Known limitations

- WebKit only, macOS 14+ Apple Silicon only, with an active GUI login session.
- No Chromium/Firefox multi-browser support and no Playwright `run-code` API.
- `data:` URLs are rejected by the engine; fixtures must be served over loopback HTTP.
- `type`/`fill` use DOM events (`isTrusted === false`).
- `read REF` requires the local Dormer fork; the pinned engine returns
  `unsupported_backend`.
- Several extended capabilities (full keyboard, PDF, emulation, dialogs, trace,
  video, mocks, state save/load) require the local Dormer fork.

[0.1.1]: https://github.com/bangadam/bkit/releases/tag/v0.1.1
[0.1.0]: https://github.com/bangadam/bkit/tree/c1533754875eb9c3f35bb10d5f17420d36dd930e
