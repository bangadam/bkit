# Contributing to bkit

Thanks for your interest in bkit. The project is alpha software and moves in small,
focused changes. This guide explains how to build, test and propose changes.

## Ground rules

- Be respectful and follow the [Code of Conduct](CODE_OF_CONDUCT.md).
- Keep changes scoped to one problem. Small, reviewable diffs are preferred.
- Preserve the honest limits: bkit is WebKit-only, macOS 14+ arm64 only, and does not
  claim Playwright or Chromium compatibility.
- Design decisions live in `docs/adr/`. Existing ADRs are preserved as written during
  design (they are in Indonesian). New ADRs may be written in English, and
  `docs/design-decisions.md` is the English overview and index.
- Never include secrets, credentials, cookies, session state files, or private page
  content in issues, pull requests, tests, or logs.

## Development setup

Requirements:

- macOS 14 or newer on Apple Silicon, with an active GUI login session.
- [Blood](https://github.com/anomalyco/blood) **0.0.19** on `PATH` (`blood --version`).
- A Dormer engine executable (`dormer`) for integration suites. The pinned upstream
  engine is `danielwh2/dormer@24a24bd`. The CLI also works with a local fork that adds
  extended capabilities (see [docs/engine.md](docs/engine.md)).

Point the test suites at an engine in one of these ways:

1. `BKIT_PINNED_ENGINE=/absolute/path/to/dormer`;
2. `dormer` on `PATH`.

## Build and test

```sh
export BLOOD_TOOLCHAIN=0.0.19   # workspace.blood pins 0.0.19; newer Blood releases require this opt-in
blood check
blood test
blood build bkit.main --release -o build/bkit
```

Unit and contract tests live in the Blood sources (`blood test`). The Python suites
in `tests/` are executable acceptance and regression checks:

```sh
python3 tests/smoke_05.py            # focused action checks, needs a real engine
python3 tests/acceptance.py          # full acceptance suite, needs a real engine
python3 tests/skill.py --binary "$PWD/build/bkit" --file skills/bkit/SKILL.md --output /tmp/skill.json
```

Notes:

- `tests/skill.py` runs the binary from a temporary working directory, so pass an
  absolute `--binary` path (or omit it to use the default `build/bkit`).
- Suites default to the **PINNED** engine mode. `--engine-patched` requires
  `BKIT_PATCHED_ENGINE=/absolute/path/to/dormer` and exercises extended fork features
  separately. Report PINNED and PATCHED results separately.
- Most integration suites need a real engine and a loopback HTTP fixture. They are not
  part of the default CI job.

## Command and CLI contract

- `cli/commands.blood` is the public command contract. It drives argument validation and
  help output; add or change commands there first.
- Unused flags and wrong argument counts are usage errors (exit 2). Do not add silent
  aliases; suggestions are not aliases.
- Output is for both humans and agents: text is bounded, `--json` and `--raw` are not
  truncated, and page content is always treated as data, never instructions.
- Error codes and exit codes are part of the contract. See
  [docs/commands.md](docs/commands.md).

## Documentation

- Update `README.md` and `docs/commands.md` when behavior changes.
- Update `skills/bkit/SKILL.md` when command usage or agent guidance changes; the file
  must stay under 8 KB and every `bkit` shell example is parsed by `tests/skill.py`.
- Update `docs/benchmarks.md` and `benchmarks/README.md` if you change the benchmark
  harness or rerun it.

## Submitting a pull request

1. Describe the problem and the smallest fix.
2. Include exact verification commands and results.
3. Confirm `blood check`, `blood test` and the release build pass.
4. Keep commits focused; do not mix refactors with behavior changes.

By contributing, you agree that your contributions are licensed under the
[MIT License](LICENSE).
