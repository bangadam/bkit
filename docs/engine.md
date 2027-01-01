# Engine Guide (Dormer)

bkit does not implement browser control itself. It drives **Dormer**, the WebKit
automation engine on macOS (the successor to `native-kit`), through a subprocess that
speaks newline-delimited JSON envelopes.

## Requirements

- macOS 14 or newer on Apple Silicon, with an active GUI login session.
- A `dormer` executable on `PATH`, or an explicit path for tests.
- The pinned upstream engine is `danielwh2/dormer` at commit `24a24bd` (ADR-0011).
- Building Dormer from source requires Rust (and the upstream build instructions);
  the exact toolchain is owned by the Dormer project.

## How bkit talks to the engine

- `bkit open` spawns `dormer session` and keeps the child alive inside the session
  daemon.
- Requests are envelopes: `{"v":2,"id":N,"name":TOOL,"arguments":{...}}`. Replies may
  arrive out of order and are matched by `id`.
- On `open`, the daemon runs `dormer list` and probes the engine schema. Capabilities
  are detected from the tool schema, not from a version number. The probe checks that
  all required web tools are present:

  `preview_open`, `preview_status`, `preview_close`, `preview_resize`,
  `preview_navigate`, `preview_evaluate`, `preview_act`, `preview_snapshot`,
  `scene_query`, `preview_capture`, `preview_trace`, `preview_wait_for`,
  `preview_back`, `preview_forward`, `preview_reload`, `preview_cookies`,
  `preview_events`, `preview_handoff`, `preview_send`, `preview_receive`,
  `preview_set_cookies`.

- Missing required tools fail `open` with `engine_unavailable` (exit 3) naming the
  missing tools.
- Optional capabilities are detected from the schema: `fill` action support,
  `preview_evaluate` with a locator (`read REF`), action identity guards
  (`expected_role`/`expected_name`), popup download inheritance, and download
  options. When a capability is absent, the command fails with `unsupported_backend`
  instead of faking behavior.

## Pinned engine vs local fork

The pinned engine (`danielwh2/dormer@24a24bd`) is the baseline. A local fork adds
extended capabilities while changes are being proposed upstream (ADR-0022). The CLI
probes for each capability, so the same binary works with either engine. The fork
is not public. Its current pin is `d4def1d02cdf29a423ef5e232cc437717e8f154e`, based
on `24a24bd`; see [ADR-0022](adr/0022-memakai-fork-engine-lokal.md).

| Capability | Pinned `24a24bd` | Local fork |
| ---------- | ---------------- | ---------- |
| Session daemon, stable refs, snapshot text, find, eval, screenshot PNG, console, requests | Yes | Yes |
| Action report settle and identity check | Yes | Yes |
| `type` real key events | DOM typing (`typed without key events`) | Real keys, focus-move protection, non-keyboard insertion |
| `fill` | DOM typing with clearing | Direct value assignment, not per-key typing |
| `press` keys | Enter, Tab, Escape, Space, arrows, with modifiers | Full keyboard, select-all/undo/redo, clipboard shortcuts refused |
| `screenshot REF` / `--full-page` | No (`unsupported_backend`) | Yes |
| `requests` detail (`request`, `response-body`) | Basic list (`status type "url"`) | Numbered, method/status, headers/bodies, fetch/XHR detail |
| `read REF` | `unsupported_backend` | Yes |
| `check`/`uncheck` verification, `fill --submit` | Yes | Yes |
| `state-save` / `state-load` | Schema-gated | Yes |
| Held dialogs (`open --hold-dialogs`, `dialog-accept`, `dialog-dismiss`) | No | Yes |
| Emulation, PDF, drag (`set-color-scheme`, `set-media`, `pdf`, `drag`) | No | Yes |
| Trace folder (`trace-start`/`trace-stop`) | Schema-gated | Yes |
| Video (`video-start`/`video-stop`, `mark`, `pointer`) | Schema-gated | Yes |
| Network mocks (`route`, `route-list`, `unroute`) | No | Yes |
| Popup downloads inherit directory | No (warning printed) | Yes |
| Upload named paths with optional `--upload-root` | Legacy relative/root/origin rules | Named paths, symlink escape rejected, 16 MiB per file |
| Local self-signed HTTPS (`open --trust-localhost`) | No | Yes (schema-gated) |

`unsupported_backend` is a deliberate answer, not a parser error: the CLI reports that
the connected engine does not provide the required capability.

## Choosing an engine

### Runtime (the `bkit` binary)

bkit resolves `dormer` from `PATH` when the daemon starts. To use a specific engine
without changing your shell:

```sh
PATH="/path/to/engine-dir:$PATH" bkit open https://example.com
```

or put the engine directory on `PATH` for the session. The daemon and all commands in
that session use the same engine; changing `PATH` later does not affect a running
daemon.

### Test suites

The Python suites share `tests/engine_mode.py`:

- **PINNED mode (default)**: resolution order is
  1. `BKIT_PINNED_ENGINE` (must be an absolute path to an existing file),
  2. `dormer` on `PATH`,
  3. otherwise a `SystemExit` explaining how to install Dormer or set
     `BKIT_PINNED_ENGINE`.
- **PATCHED mode** (`--engine-patched` on the suite command line): requires
  `BKIT_PATCHED_ENGINE=/absolute/path/to/dormer`; used to test fork-only capabilities
  separately.

Example:

```sh
BKIT_PINNED_ENGINE=/path/to/dormer python3 tests/smoke_05.py
BKIT_PATCHED_ENGINE=/path/to/fork-dormer python3 tests/agent.py --engine-patched --binary build/bkit --output /tmp/agent-patched
```

Report PINNED and PATCHED results separately. Parity cases that need fork-only
capabilities are `DEFERRED_PATCHED` under PINNED and do not count as passing the
parity gate.

## Environment variables

| Variable | Used by | Meaning |
| -------- | ------- | ------- |
| `PATH` | `bkit` runtime | Where the daemon finds `dormer`. |
| `BKIT_PINNED_ENGINE` | Test suites | Absolute path to the pinned engine binary. |
| `BKIT_PATCHED_ENGINE` | Test suites (`--engine-patched`) | Absolute path to a fork engine binary. |
| `BKIT_BIN` | Test suites | Path to the `bkit` binary under test (default `build/bkit`). |
| `BKIT_STATE` | `bkit` runtime | State root; also used to keep session paths short. |
| `BKIT_SESSION` | `bkit` runtime | Default session name. |

The benchmark harness accepts `--engine DIR` and prepends `DIR` to `PATH` for bkit
sessions only; see [benchmarks/README.md](../benchmarks/README.md).

## Engine limits that shape the CLI

- **WebKit only.** There is no Chromium, Firefox or multi-browser support.
- **macOS 14+ Apple Silicon only**, with a GUI login session for background WebKit.
- **`data:` URLs are rejected.** Fixtures must be served over loopback HTTP.
- **Console text from `eval`.** `console.error` inside `preview_evaluate` loses its
  text to `"Script error."`; console calls from page scripts are recorded intact.
- **Typing depends on the engine.** PINNED `type` inserts through the DOM without
  key events, and `fill` uses that path with clearing. FORK `type` sends real key
  events with focus checks; text outside the keyboard uses insertion without IME
  composition. FORK `fill` sets the value directly. `--native` is not a typing
  option; the engine chooses the typing implementation. Native clicks are trusted.
- **Engine timeout precision.** The engine's own wait timeout is coarse; the CLI
  client deadline (ADR-0006) is authoritative.
- **Cross-origin frames** are handled by the fork with explicit truncation markers;
  unsupported frames are marked and skipped rather than silently dropped.

### A committed page that is still loading

The CLI checks each navigation tool's live `dormer list` schema for `allowLoading`; it never infers support from a version. When advertised, it sends `allowLoading:true` on open/navigate/reload/back/forward. The engine may return normal status with `loading:true` after its navigation deadline only if that same navigation committed a body with content. It keeps the resource load alive. A missing main document still fails.

Finite navigation budgets reserve 750 ms, including the engine's extra 250 ms body probe, before the client deadline. Storage setup and pre-navigation observation consume the original deadline. The default remains 15000 ms; `--timeout 2500` offers an earlier usable-page result at the cost of less time for slow resources. No new flag or healthy-page sleep is added. Unlimited mode retains the engine's 60000 ms contract cap.

The public pinned engine does not advertise this property. It still fails at the deadline, with advice to wait for the resource or use an engine that advertises `allowLoading`, and to inspect tabs before retrying. With the fork, the page stays usable when a script, image, stylesheet or iframe hangs after the body has content. A script that hangs in the head stops WebKit before any body exists, so that navigation still fails at the deadline and a fresh `open` leaves no tab. A stylesheet that hangs in the head, or an almost empty page, is kept but not drawn yet: input is refused with an explanation, and `eval` and `read` work. Going back or forward to a page whose load was interrupted succeeds and reports `loading:false`, because WebKit restores it without fetching the missing resource again.
