# Design Decisions

bkit's design record lives in [`docs/adr/`](adr/). The ADRs were written during
design and are preserved as **Indonesian-language records**; this page is an English
overview and index. The Indonesian [ADR index](adr/README.md) remains the authoritative
list of statuses and cross-references. Specs live in [`docs/specs/`](specs/) and are
also Indonesian design records; the [glossary](glossary.md) defines terms used across
code and docs.

Statuses below reflect the 2026-12-31 amendment to the ADR index, checked against
source and test coverage. Historical ADR headers remain unchanged. Implementation
status does not certify a passing release gate or the real-agent trial.

## Index

| ADR | Topic | Status | English summary |
| --- | ----- | ------ | --------------- |
| [0001](adr/0001-konsumen-v1.md) | Consumer v1: agent CLI and test runner | Accepted; point 2 changed by 0010 | The first consumer is a one-line agent CLI plus a test runner, not a new language. |
| [0002](adr/0002-retry-policy.md) | Policy boundary: limited retry | Clarified by 0005 | Retries stay in the CLI policy layer and are deliberately narrow; 0005 limits them to read-only operations and `timeout`. |
| [0003](adr/0003-daemon-lifecycle.md) | Session daemon started by `open`, Unix socket transport | Accepted; point 6 changed by 0019 | One daemon per session holds the engine child alive; commands connect over a Unix socket. |
| [0004](adr/0004-snapshot-dan-ref.md) | Snapshot, ref numbering and staleness | Accepted; points changed by 0012, 0018, 0021 | Refs are CLI-owned `eN` names, monotonic per tab, invalidated when stale. |
| [0005](adr/0005-protokol-dan-error.md) | CLI↔daemon protocol and error taxonomy | Accepted; retry changed by 0012, queue by 0019 | Wire v1 is one JSON request/reply per connection with explicit error codes. |
| [0006](adr/0006-anggaran-timeout.md) | Timeout budget and deadline ownership | Accepted | The CLI client owns the deadline and passes remaining budget to the engine (max 60 s). |
| [0007](adr/0007-state-dan-tab.md) | State root, session naming, tab model | Accepted; extended by 0014 and 0021 | State lives under `$BKIT_STATE`/`~/.local/state/bkit`/`/tmp/bkit-state`; socket path is bounded by macOS `sun_path`; tab name equals engine `tabId`. |
| [0008](adr/0008-nama-lisensi-pin.md) | Name, license, native-kit pin strategy | Accepted; pin changed by 0011, fork rules by 0022 | Project name `bkit`, MIT license, pinned engine baseline. |
| [0009](adr/0009-format-spec-runner.md) | Spec runner format: list of `bkit` commands | Implemented; HTML report deferred | Specs are plain lists of `bkit` commands with `expect`, not a new scripting language. |
| [0010](adr/0010-target-pengganti-playwright-cli.md) | `bkit` for daily agent work, `playwright-cli` for final Chromium evidence | Commands and skill implemented; adoption gate open | bkit is not a drop-in Playwright replacement; Chromium evidence remains with `playwright-cli`. |
| [0011](adr/0011-pindah-engine-ke-dormer.md) | Move the engine pin to Dormer `24a24bd` | Accepted; implemented 2026-12-30 | Engine pin upgraded from native-kit to Dormer at commit `24a24bd`. |
| [0012](adr/0012-aksi-menunggu-dan-target.md) | Actions wait until ready; role and coordinate targets | Accepted; implemented 2026-12-30 | Actions retry only on rejected outcomes, check element identity first, and support role/name and coordinate targets. |
| [0013](adr/0013-kemampuan-engine-lewat-api-publik.md) | Missing engine capabilities via public WebKit API | Implemented in local fork; separately tested | Engine gaps are filled in the engine through public WebKit APIs, not in the CLI. |
| [0014](adr/0014-login-dan-penyimpanan-session.md) | Tabs in one session share login | Persistent profiles implemented; state save/load requires fork | One profile per session; isolated tabs opt out; persistent profiles and state save/load are explicit. |
| [0015](adr/0015-bukti-e2e-video-dan-skrip.md) | E2E evidence: video and scripts | Implemented; video/trace requires fork | Video is recorded by the engine with a timeline; scripts are command lists with proof steps. |
| [0016](adr/0016-mock-jaringan-di-halaman.md) | Network mocking via in-page hooks | Implemented in CLI and fork | Fetch/XHR mocks are implemented as page hooks with explicit `[mock]` provenance. |
| [0017](adr/0017-argumen-ketat.md) | Unused arguments are errors | Accepted; implemented 2026-12-30 | Unused flags and wrong arity fail with usage; suggestions are not aliases. |
| [0018](adr/0018-membaca-isi-halaman.md) | `snapshot` and `find` read the whole page | Accepted; implemented 2026-12-30 | Page reading never truncates silently; `read REF` is available with the fork. |
| [0019](adr/0019-tab-paralel.md) | Different tabs run in parallel | Accepted; implemented 2026-12-30 | Different tabs run concurrently; commands on one tab queue in order. |
| [0020](adr/0020-file-dan-sertifikat-lokal.md) | Downloads, multi-file upload, local certificates | Downloads implemented; extended upload and local trust require fork | Downloads are bounded and cleaned up; uploads are bounded; local HTTPS trust is localhost-only. |
| [0021](adr/0021-nyaman-dipakai-agent-ai.md) | bkit works well in AI-agent hands | Implemented; real-agent trial remains open | Action change reports, project-derived session names, strict refs, and bounded text output. |
| [0022](adr/0022-memakai-fork-engine-lokal.md) | Use a local Dormer fork until upstream accepts changes | Accepted | Fork-only features are capability-probed and tested separately from the pinned engine. |

## Specs

| Spec | Scope | Status |
| ---- | ----- | ------ |
| [0001](specs/0001-bkit-cli-fase-1-3.md) | bkit CLI phases 1-3: skeleton, core commands, output and refs | Implemented; amended by later ADRs |

## Key principles

1. **Policy in the CLI, DOM logic in the engine.** Retry, timeout and output shape are
   CLI policy; reading or deciding DOM actions belongs to the engine.
2. **Honest limits.** Unsupported engine capabilities fail with `unsupported_backend`
   rather than being faked. bkit does not claim Playwright or Chromium compatibility.
3. **Page content is data.** Snapshot, `find` and `read` output is quoted data, never
   instructions.
4. **Explicit errors and exit codes.** Usage, stale refs, engine errors, timeouts and
   missing results have distinct exit codes so agents can choose recovery.
5. **Evidence must be real.** Screenshots, video, timeline and trace receipts are
   produced by the real engine; frozen video frames warn; mocked traffic is marked.

## Contributing to the record

- One ADR records one rebuttable decision. If a decision changes, add a new ADR and
  mark the old one as amended/superseded instead of deleting it.
- Preserve ADR history and write dated amendments in Indonesian. Add
  an entry to this overview and to `docs/adr/README.md`.
