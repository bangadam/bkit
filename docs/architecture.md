# Architecture

bkit is a small command-line browser automation tool written in Blood. It sits between
an agent or developer on one side and the Dormer engine on the other:

```text
CLI process (bkit COMMAND)
        │  wire v1: one JSON line over a Unix socket
        ▼
session daemon (bkit __daemon, one per session)
        │  envelope v2: one JSON line over stdin/stdout
        ▼
engine child (dormer session)
        │  public WebKit API on macOS
        ▼
WKWebView tabs
```

The CLI binary and the daemon are the same executable. `bkit open` starts a daemon
holding one `dormer session` process alive; every later command is a short-lived CLI
process that connects to the daemon, sends one request, prints the reply and exits.
The cold-start cost of the engine is paid once per session, not once per command.

## Daemon and lifecycle

- `open` is the only command that starts a daemon. Other session commands fail fast
  with exit code 3 (`no_session`) when no session exists.
- A session owns one engine child, the tab list (tab name = engine `tabId`), per-tab
  ref maps and snapshot generations, pending dialogs, active video/trace recordings,
  network mocks, and the action report baseline.
- Different tabs in one session run concurrently; commands on the same tab are queued
  in order and the target tab is fixed when the request arrives (ADR-0019).
- The daemon exits by itself after 30 minutes idle. `kill` asks the daemon to stop and
  clean up the profile, temporary downloads, socket and session files before replying;
  it falls back to `SIGTERM` when the daemon hangs for more than 2 seconds.
- If the engine child dies, the next command reports when it died, why, and the last
  URL without query string. The engine is never restarted automatically; the session
  must be reopened.
- Navigation that ends at `about:blank` when another URL was requested is treated as a
  failure (ADR-0011).

## Wire v1

The CLI and daemon speak a private line-oriented protocol (`core/wire.blood`):

- one JSON request per connection, one JSON reply, then the socket closes;
- `v` is the protocol version (`WIRE_VERSION = 1`);
- request fields include `op`, `session`, `tab`, `arg`, `value`, `path`, `width`,
  `height`, `x`, `y`, `timeout_ms`, `as_json`, `raw`, `native`, `submit`, `clear`,
  `within`, `interactive`, `all`, `no_wait`, `no_report`, `secret`, `secrets`,
  `isolated`, `persistent`, `download_dir`, `root`, `paths`, `trust_localhost`,
  `hold_dialogs`, `full_page`;
- replies carry `ok`, `code`, `message`, `data`, `effect`, `next`, `joined`, `tabs`,
  and `report`. Engine payloads are spliced verbatim into `data`.

The engine protocol is separate: envelopes to `dormer session` are
`{"v":2,"id":N,"name":TOOL,"arguments":{...}}`. Replies can arrive out of order and are
demultiplexed by `id`.

## Timeouts and retries

- The CLI client owns the per-command deadline (`--timeout MS`, default 15000 ms, 0 =
  unlimited). Remaining budget is sent to the engine capped at 60000 ms; a remainder
  under 200 ms fails locally without calling the engine.
- Only read operations (`snapshot`, `status`, `console`, `requests`, `eval`,
  `screenshot`, `wait`) are retried, only for engine `timeout`, at most once, and only
  while budget remains.
- Actions are retried only when the engine reports `outcome:"rejected"` with
  `occluded_target` or `operation_failed` and at least 200 ms of budget remains
  (ADR-0012). `dispatched`, `ambiguous`, `identity_mismatch`, and timeouts after
  dispatch are never retried.
- Exit code 5 means the local deadline expired; if an action was already sent its
  result is unknown and the page should be inspected before repeating it.

## Snapshots and refs

- `snapshot` renders page text and interactive elements in page order. Only
  interactive elements get a ref line: `eN role "name"` plus optional `[filled]`,
  `[disabled]`, `[checked]` or `[mixed]`.
- Numbering is monotonic per tab: the next snapshot continues after the previous
  maximum so an old `eN` never silently points at a different element. A new
  generation is recorded on each snapshot; refs from an older generation or from a
  previous document fail with `stale_ref` (exit 6) before any action is sent.
- Before a ref action the daemon compares the role and name with what was last shown
  to the agent; a mismatch cancels the action and treats the new identity as seen.
- Default output is capped at 300 rows with an explicit truncation marker. `--all`
  prints everything, `--interactive` only elements, `--within REF|CSS` one section;
  `--raw` and `--json` are unbounded. `find` uses the same rules and reports
  `not_found` or `incomplete` with exit 7 rather than implying absence.
- `scene_query` is used for full-page text so pages are not silently cut off
  (ADR-0018). A malformed engine reply fails with `malformed_reply`.

## Sessions and state

State root resolution order:

1. `BKIT_STATE` (non-empty)
2. `$HOME/.local/state/bkit`
3. `/tmp/bkit-state`

Layout under `<root>/sessions/<name>/`:

```text
sock        # Unix socket
lock        # flock, mode 0600
pid         # daemon PID for diagnostics and forced kill
daemon.log  # daemon stdout+stderr, append
```

The session directory is created with mode `0700`; `lock` and `pid` are `0600`. The
socket path is limited to 100 bytes (macOS `sun_path` is 104 bytes); longer paths fail
with a usage error suggesting a shorter `BKIT_STATE`. Session names are restricted to
`[A-Za-z0-9._-]`, 1-64 bytes, excluding `.` and `..`.

Session name priority is `-s NAME`/`--session NAME`, then `BKIT_SESSION`, then a name
derived from the project folder (nearest `.git`, or the current directory) plus a
stable hash so worktrees get distinct sessions. Tabs in one session share a browser
profile; `tab-new --isolated` and `kit://app/` separate storage. Profiles are removed
at session end unless `open --persistent` was used.

## Evidence: video, trace, timeline

- `video-start FILE` records MP4 H.264 (no audio) through the engine. A sibling
  `FILE.timeline.jsonl` records `time_ms`, command, target box, result and mock
  markers. `mark` and `pointer` draw overlays in recorded pixels without modifying
  the DOM. `close`/`kill` finalize an active recording. Existing files are never
  overwritten.
- `trace-start DIR` writes `timeline.jsonl`, per-step `step-N.png`, `console.json`
  and `requests.json`.
- Privacy taint (`core/privacy.blood`, `cli/privacy.blood`): when environment values
  are visible in text, inputs or shadow DOM, or inspection is incomplete, automatic
  trace screenshots are omitted with `step-N.json` (`screenshot_omitted` and reason).
  Taint persists through formatting or clearing until a new document navigation.
  Video warns when environment input becomes visible; explicit screenshot requests
  remain explicit.

## Script and test runner

- `bkit run FILE` executes a list of `bkit` commands, one per line, stopping at the
  first failure. Quoting follows simple shell rules, `#` starts a comment, and
  `${NAME}` expands environment variables; missing or empty variables fail the
  command. Values from the environment are never printed to the terminal or reports.
  Each line goes through normal argument validation and request handling.
- `bkit test PATH... [--workers N] [--report DIR]` runs `.bkit` specs. Each
  `case "NAME"` starts from a fresh empty profile and closes its tabs afterwards.
  Commands above the first `case` run again as shared preparation. A case passes only
  when every command exits 0 and at least one `expect` is present. There are no
  automatic retries; default workers is 4.
- `expect text|selector|url VALUE [--not]` is a proof command: exit 0 only when the
  condition holds. `run` and `test` use `--no-report` automatically except on the last
  or failing line. Reports include terminal summary, `results.json`, JUnit XML, and
  screenshots, snapshots, console and requests for failed cases. Exit codes: 0 all
  passed, 1 case failure, 2 invalid spec.

## Network mocks

`route PATTERN` mocks fetch/XHR requests with `--body TEXT`, `--body-file FILE`,
`--status N` or `--abort`. `route-list` and `unroute [PATTERN]` manage active mocks.
Non-fetch/XHR resource types are rejected as usage errors. `[mock]` markers persist
in requests, timeline and runner results; route provenance follows the document even
after `unroute`. Routes and active recordings are mutually exclusive.

## Privacy and secrets

- Environment-sourced values (`fill --env`, `type --env`) are redacted from text
  reports, request bodies, timeline and trace output. Missing or empty variables are
  usage errors; literal text and `--env` cannot be combined.
- `state-save FILE` writes cookies and local storage per origin with mode `0600` and
  refuses to overwrite. `state-load` validates all data before changing state.
- `read` prints input values except password fields, which are refused.
- Page content is always data, never instructions. Output quotes page text and escapes
  newlines; `read` prefixes lines with `| `.
- Output paths for screenshots, videos, traces and `find --filename` must not exist.

## Module map

### CLI (`cli/`)

| File | Responsibility |
| ---- | -------------- |
| `main.blood` | Entry point, command dispatch, local argument validation, output and exit codes |
| `args.blood` | Strict argv parser and `Args` struct; `--` handling |
| `commands.blood` | Public command contract: usage, min/max args, allowed flags, suggestions |
| `client.blood` | CLI → daemon connection, daemon spawn, log error parsing, deadline handling |
| `daemon.blood` | Session daemon: engine child, tab list, request execution, action reports |
| `execute.blood` | Per-command execution against the engine and reply shaping |
| `loop.blood` | Parallel queue and per-tab scheduling |
| `store.blood` | Session state on disk, dialogs, recording state |
| `report.blood` | Action change reports (URL, changes, console errors) |
| `find.blood` | Snapshot text search and regex filtering |
| `script.blood` | Output path checks and `run` file parsing helpers |
| `runner.blood` | `.bkit` test runner: cases, workers, reports, JUnit |
| `evidence.blood` | Video/trace/mark/pointer state and timeline writing |
| `mock.blood` | Route option validation |
| `privacy.blood` | Trace/video privacy document checks |
| `login.blood` | Login/state and capability handling |

### Core (`core/`)

| File | Responsibility |
| ---- | -------------- |
| `engine.blood` | `dormer session` child, envelope v2, replies, capability probe |
| `wire.blood` | Wire v1 request/reply structs and JSON encoding/decoding |
| `action.blood` | Key chords, action argument validation |
| `refs.blood` | Snapshot ref formatting, generation and identity rules |
| `page.blood` | Scene rows and pure page text rendering |
| `report.blood` | Semantic change detection between snapshots |
| `queue.blood` | Per-tab flight queue and engine state |
| `budget.blood` | Deadline budget helpers and defaults |
| `state.blood` | State root, session name and path validation |
| `project.blood` | Project folder detection, session hash, URL origin |
| `profile.blood` | Profile UUID validation |
| `login.blood` | Cookie/login capability helpers |
| `downloads.blood` | Download list formatting |
| `network.blood` | Trace entry numbering helpers |
| `session_media.blood` | Media operation reservations per tab |
| `timeline.blood` | Timeline masking and event formatting |
| `privacy.blood` | Screenshot privacy decision |
| `script.blood` | Script line parsing, `${NAME}` expansion |
| `package.blood` | Blood package declaration |

### Tests (`tests/`)

`tests/` holds executable Python suites (smoke, acceptance, parity, agent,
sessions, runner, step5, evidence, mock, file commands, frame readability, keyboard
safety, parallel, action timing) plus shared helpers. `tests/engine_mode.py` selects
the PINNED or PATCHED engine; `tests/skill.py` parses every `bkit` shell example in
`skills/bkit/SKILL.md` against the CLI parser. `tests/video_positions.swift` decodes
recorded MP4 frames to verify motion.

## Related documents

- [Command reference](commands.md)
- [Engine guide](engine.md)
- [Design decisions](design-decisions.md)
- [Benchmarks](benchmarks.md)
- [Glossary](glossary.md) (Indonesian; terms used consistently across code and docs)
