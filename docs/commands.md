# Command Reference

```text
bkit [-s NAME] [--json] [--raw] [--timeout MS] COMMAND [ARGS...]
```

The command contract lives in `cli/commands.blood`. Every command accepts only the
flags listed for it; unused flags and wrong argument counts fail with `usage` (exit 2)
before the daemon is contacted. `--` ends option parsing; everything after it is
positional (`bkit fill '#i' -- '--help'`).

## Global options

| Option | Meaning |
| ------ | ------- |
| `-s NAME`, `-s=NAME`, `--session NAME`, `--session=NAME` | Session name. Priority: flag, `BKIT_SESSION`, project-folder-hash. Names: `[A-Za-z0-9._-]`, 1-64 bytes, not `.` or `..`. Not accepted by `help`, `version`. |
| `--tab NAME`, `--tab=NAME` | Target one tab for this command without changing the active tab. Not accepted by `help`, `version`, `list`, `kill`, `tabs`, `tab-select`, `tab-new`, `tab-close`. |
| `--json` | Print the full reply as JSON, including failures: `ok`, `code`, `message`, `effect`, `next`, `data`. Not accepted by `help`, `version`. |
| `--raw` | Print raw engine payload without truncation for `snapshot`, `find`, `eval`, `console`, `requests`, `read`, `request`, `response-body`. |
| `--timeout MS` | Per-command deadline in milliseconds (default 15000; 0 = unlimited). Not accepted by `kill`, `list`, `help`, `version`. |
| `--no-report` | Skip the page-change report after an action or navigation. Not accepted by `kill`, `list`, `help`, `version`. |
| `--no-wait` | Limit actions to a single attempt (actions only). |
| `--width W`, `--height H` | Initial viewport for `open`. |
| `--filename PATH` | Output file for `screenshot` or `find`. |
| `--upload-root DIR`, `--lock-origin URL` | Upload root directory and origin lock (see `open`, `upload`). |
| `--dom`, `--native` | Override the input path for actions (`click`/`dblclick` accept `--dom`; `hover`/`right-click`/`scroll` accept `--native`). |
| `--persistent`, `--download-dir DIR`, `--isolated` | Profile and download options fixed at `open`/`tab-new`. |
| `-h`, `--help`, `bkit help [COMMAND]` | Show help. `--version` / `-V` prints the version. |

Text output is bounded to 16 KiB per command; remaining text is saved in a private
file under the session directory and the path is printed. `--json` and `--raw` are
never truncated.

## Session lifecycle

| Command | Arguments / flags | Description |
| ------- | ----------------- | ----------- |
| `open` | `[URL] [--tab ID] [--width W] [--height H] [--upload-root DIR] [--lock-origin URL] [--persistent] [--download-dir DIR] [--root DIR] [--trust-localhost] [--hold-dialogs]` | Start the session daemon and open a new tab (default `about:blank`). Repeated `open` adds a tab; `--tab ID` names it. Prints session name, new/joined status and tab count. |
| `close` | — | Close the active tab and keep the session alive. |
| `kill` | — | Stop the daemon and clean up profile, temporary downloads, socket and session files. Falls back to `SIGTERM` if the daemon hangs > 2 s. |
| `status` | — | Print URL, title, viewport and active tab name. |
| `tabs` | — | List tabs. Popups appear as tabs with IDs printed here. |
| `tab-new` | `[URL] [--isolated]` | Open a new tab (shared profile by default; `--isolated` separates storage). |
| `tab-select` | `ID` | Select the active tab. |
| `tab-close` | `[ID]` | Close a tab (default active). |
| `list` | — | List sessions with state on disk. Does not start a daemon or probe liveness. |
| `downloads` | — | List downloads: number, name, size, status, path. |
| `wait` | `CONDITION [VALUE]` | Wait without sleeping: `selector SEL`, `text TEXT`, `url URL`, `network_idle`, `download`. |

`open --persistent` keeps the profile after the session ends; `open --download-dir DIR`
retains downloads without overwriting existing files. Tabs in one session share a
login profile; `tab-new --isolated` and `kit://app/` use separate storage.

## Navigation

| Command | Arguments | Description |
| ------- | --------- | ----------- |
| `goto` | `URL` | Navigate the active tab. |
| `back` / `go-back` | — | Go back. |
| `forward` / `go-forward` | — | Go forward. |
| `reload` | — | Reload the active tab. |
| `resize` | `WIDTH HEIGHT` | Resize the viewport in CSS pixels. |

When the engine advertises `allowLoading` in its tool schema, `open`, `tab-new`,
`goto`, `reload`, `back`, and `forward` can exit 0 with a committed body while a
resource is still pending. Text prints `still loading`; `--json` has the boolean
`loading:true`, also observable with `status`. The tab and resource load remain
alive. After resource completion, status reports `loading:false`. Healthy pages
add no line or fixed delay. A main document without body content still fails.

The default remains 15 seconds. Navigation, metadata, and page reporting share
one remaining deadline, reserving 400 ms for reply delivery and another 750 ms
before the engine's navigation timer for its body probe and post-navigation work.
Back or forward to an interrupted page exits successfully with a readable restored body and the engine's actual `loading` status, which may be `false` because WebKit restores the page without fetching the missing resource again.

A loading status does not wait for a title. If reporting cannot finish, the
navigation result survives with `changes: unknown`; inspect the page separately. Use the existing
`--timeout 2500` for an earlier result; it also reduces the time allowed for slow
resources. No separate short-wait flag is needed. `--timeout 0` retains the engine's
60-second contract cap. The public pinned engine lacks this capability and still fails;
the error advises waiting for the resource or using an engine with `allowLoading`,
and inspecting existing tabs before repeating navigation.

A retained body does not guarantee input readiness. Before click/fill/hover/type,
a loading page must produce an animation frame within a bounded observation.
Otherwise the command refuses input with `operation_failed`, explains that the
page is still loading and has not been drawn, and advises waiting or using
eval/read. Painted pages remain usable while resources load. After a failed open
leaves no tab, input returns `no_tab` immediately.

## Inspection

| Command | Arguments / flags | Description |
| ------- | ----------------- | ----------- |
| `snapshot` | `[--raw] [--interactive] [--within REF\|CSS] [--all]` | Print page text and interactive elements (`eN role "name"` with `[filled]`, `[disabled]`, `[checked]`, `[mixed]`). Default 300 rows with truncation marker; `--all` all rows, `--interactive` elements only, `--within` one section. `--raw` prints raw `scene_query` JSON rows; `--json` prints the full payload. |
| `read` | `[REF\|CSS] [--raw]` | Full text of one section, each line prefixed with a pipe and a space. Inputs print their value; password fields are refused. `read REF` needs the local fork. |
| `find` | `[TEXT] [--regex PATTERN] [--filename PATH] [--within REF\|CSS] [--interactive] [--all] [--raw]` | Case-insensitive search over all rows. No match: `not_found` (exit 7); truncated result: `incomplete` (exit 7). |
| `eval` | `EXPR [--raw]` | Evaluate a JavaScript expression and print its JSON value. Quote expressions containing spaces. |
| `screenshot` | `[REF\|CSS] [--filename PATH] [--full-page]` | Write a PNG. Element crops and full-page capture need the fork; full-page temporarily changes viewport height. Refuses to overwrite existing files. |
| `console` | `[--clear] [--raw]` | Print console entries with level and quoted text. `--clear` empties after printing. |
| `requests` | `[--clear] [--raw]` | Print network requests. On the pinned engine: `status type "url"`; the fork adds numbers, method/status, headers/bodies, truncation/binary/abort markers and fetch/XHR detail. |
| `request` | `NUMBER [--raw]` | Show headers, bodies and flags for one fetch/XHR request (fork). |
| `response-body` | `NUMBER [--raw]` | Show one response body (fork). |
| `pdf` | `FILE` | Save the page as PDF (fork). |
| `set-color-scheme` | `light\|dark\|system` | Emulate color scheme (fork). |
| `set-media` | `screen\|print\|default` | Emulate CSS media type (fork). |

## Actions

`REF` is an `eN` ref from an earlier snapshot, or a CSS selector. An unchanged element keeps its ref across snapshots; navigation, removal or a changed role or name makes it stale.

| Command | Arguments / flags | Description |
| ------- | ----------------- | ----------- |
| `click` | `REF [--dom]` | Click using the native path by default; `--dom` forces DOM events. |
| `dblclick` | `REF [--dom]` | Double-click (native default). |
| `hover` | `REF [--native]` | Hover (DOM default; `--native` opts in). |
| `right-click` | `REF [--native]` | Right-click (DOM default). |
| `type` | `[REF] TEXT` or `[REF] --env NAME` | Type text. Fork sends real keys to `REF` and insertion for non-keyboard text; the pinned engine types via DOM and reports `typed without key events`. `--native` is rejected. |
| `fill` | `REF TEXT [--submit]` or `REF --env NAME [--submit]` | Clear then fill; `--submit` adds Enter. |
| `check` / `uncheck` | `REF` | Read state first, click only when needed, verify the final state. Non-reacting checkbox fails `operation_failed` with `effect:"unknown"`; `[mixed]` is treated as uncertain. |
| `press` | `KEY` | Press a key; modifiers joined by `+` (e.g. `Shift+Tab`). The fork accepts the full keyboard; the pinned engine accepts Enter, Tab, Escape, Space and arrows. |
| `select` | `REF VALUE` | Select a `select` option by value. |
| `scroll` | `DX DY [--native]` | Scroll the page (DOM default). |
| `upload` | `REF FILE...` | Upload files; up to 16 MiB per file. With `--upload-root`, symlinks escaping the root are rejected. The pinned engine keeps relative-filename and root/origin-lock rules. |
| `drag` | `SOURCE DESTINATION` | Drag and drop using untrusted DOM events (fork). |
| `dialog-accept` | `[TEXT]` | Answer a held alert/confirm/prompt (requires `open --hold-dialogs`, fork). |
| `dialog-dismiss` | — | Dismiss a held dialog (fork). |
| `state-save` | `FILE` | Save cookies and local storage per origin, mode `0600`, never overwrites. |
| `state-load` | `FILE` | Restore saved state; validates all data before changing state. |

`open --trust-localhost` permits invalid certificates only for `localhost`,
`*.localhost`, `127.0.0.1` and `::1` (requires engine schema support).

## Evidence, video, trace and mocks

| Command | Arguments / flags | Description |
| ------- | ----------------- | ----------- |
| `video-start` | `FILE` | Record MP4 H.264 (no audio) plus sibling `FILE.timeline.jsonl`. Refuses existing files and active mocks. |
| `video-stop` | — | Finalize the video and report frozen-frame warnings. |
| `mark` | `REF\|CSS` | Draw an element box in recorded pixels. |
| `pointer` | `on\|off` | Draw a pointer in recorded pixels. |
| `trace-start` | `DIR` | Start trace: `timeline.jsonl`, per-step PNGs, `console.json`, `requests.json`. |
| `trace-stop` | — | Finish the active trace. |
| `route` | `PATTERN --body TEXT\|--body-file FILE [--status N]` or `PATTERN --abort` | Mock fetch/XHR requests, including frames. Other resource types are rejected. |
| `route-list` | — | List active fetch/XHR mocks. |
| `unroute` | `[PATTERN]` | Remove one or all fetch/XHR mocks. |

## Scripts and test runner

| Command | Arguments / flags | Description |
| ------- | ----------------- | ----------- |
| `run` | `FILE` | Execute a file of `bkit` commands, one per line, stopping at the first failure. `#` comments; `${NAME}` expands environment variables (missing/empty fails). |
| `test` | `PATH... [--workers N] [--report DIR]` | Run `.bkit` specs. Each `case "NAME"` gets a fresh profile; shared preparation repeats. A case needs at least one `expect`. Default 4 workers (1-32). |
| `expect` | `text\|selector\|url VALUE [--not]` | Proof command: exit 0 only when the condition holds. |

Example spec:

```text
# cart.bkit
case "cart keeps items"
open ${BASE_URL}/cart
click role=button[name="Add"]
expect text "2 items"

case "guest is rejected"
open ${BASE_URL}/admin
expect text "Sign in"
```

`run` and `test` use `--no-report` automatically except on the last or failing line.

Reports wait for 150 ms without a scene change, with a 500 ms first-change window and a 2 s cap. Verified `fill`, `select`, `check`, `uncheck`, and viewport resize effects start the quiet window immediately. A `check` or `uncheck` that sends no action skips settling. Masked fields, `--env`, unreadable values, failed verification, and `fill --submit` retain the 500 ms first-change window. Other actions and navigation keep their existing windows. The no-change line names the window used. Target state is read again after settling; a mismatch with the requested value or checked state is stated explicitly.

For ordinary readable fill/select/check/uncheck targets, the daemon remembers one verified target per tab in memory, with no added page globals. CSS targets retain the selector and the engine's `documentId` from the action report's scene; snapshot refs retain native scene identity. Before the next action, snapshot, find, read, wait, or status on that tab, it compares the unique current selector match in the same document, including a replacement element. A changed value prints `late change: "#field" value: "rewritten"` (or `checked: false`) and adds a `late_change` field to JSON data. Quotes, newlines and controls are escaped on one line and decode to the exact value. The observation is forgotten after a successful comparison; an unavailable document ID or a failed command, including a failed `run` line, preserves it for the next command. Navigation, a missing/ambiguous match, a masked field, or a closed tab discards it silently. Masked, environment-fed, withheld, and unreadable values are excluded. `--raw` and eval output stay unchanged and do not consume the observation. `--no-report snapshot` still prints this one-time observation (and JSON still includes `late_change`), while suppressing the regular report block. This comparison reports a change already present when the next command begins; it does not wait for future changes.
Reports contain a terminal summary, `results.json`, JUnit XML, and screenshots,
snapshots, console and requests for failed cases.

## Help and version

| Command | Description |
| ------- | ----------- |
| `help [COMMAND]` | Print general help or one command's usage line. |
| `version` / `--version` / `-V` | Print `bkit 0.1.1`. |

## Exit codes

| Code | Meaning |
| ---- | ------- |
| `0` | Success |
| `1` | Internal protocol error |
| `2` | Usage / invalid arguments |
| `3` | Session or engine unavailable (`no_session`, `engine_unavailable`, `connect_failed`) |
| `4` | Engine error passed through (`policy`, `timeout`, `unknown_tab`, `navigation_failed`, `javascript`, `operation_failed`, `invalid_arguments`, `occluded_target`, `stale_target`, `ambiguous_target`, `profile_in_use`, `process_terminated`, `human_control`, `unsupported_backend`, and other new codes) |
| `5` | CLI timeout (client deadline expired). If an action was already sent, its result is unknown |
| `6` | Stale ref or changed role/name (`stale_ref`); `effect:"none"`, nothing was sent |
| `7` | `find` found nothing (`not_found`) or the result was truncated (`incomplete`) |

`bkit test` uses its own exit codes: 0 all cases passed, 1 at least one case failed,
2 invalid spec.

## Environment variables

| Variable | Effect |
| -------- | ------ |
| `BKIT_SESSION` | Default session name when `-s` is not given. |
| `BKIT_STATE` | State root directory (must be short enough for the socket path limit). |
| `BKIT_PINNED_ENGINE` | Test suites only: absolute path to the pinned engine binary. |
| `BKIT_PATCHED_ENGINE` | Test suites only: absolute path to a fork engine for `--engine-patched`. |
| `BKIT_BIN` | Test suites: path to the bkit binary under test. |
| `PATH` | Where `bkit` finds the `dormer` executable. |
