## Summary

<!-- One plain sentence describing what this pull request changes and why. -->

## Changes

- 

## Verification

<!-- Exact commands you ran and their results. Paste the relevant output or counts. -->

- `blood check`:
- `blood test`:
- `blood build bkit.main --release -o build/bkit`:
- Integration suites run (if any, name the engine mode):
- `python3 tests/skill.py` (if SKILL.md changed):

## Checklist

- [ ] The change is scoped to one problem and keeps the existing command surface consistent.
- [ ] `blood check` and `blood test` pass locally.
- [ ] Tests cover the new behavior or regression.
- [ ] Docs, `skills/bkit/SKILL.md`, or an ADR are updated when behavior changes.
- [ ] No secrets, credentials, session state, or private page content are included.
- [ ] I understand this is alpha software and no compatibility with Playwright or Chromium is claimed.
