# Security Policy

## Supported versions

bkit is alpha software. Security fixes are applied to the latest release on the
`main` branch. There are no long-term support branches yet.

| Version | Supported |
| ------- | --------- |
| 0.1.x   | Yes       |
| < 0.1   | No        |

## Reporting a vulnerability

Do not open a public issue for security problems.

Report vulnerabilities privately using
[GitHub Security Advisories](https://github.com/bangadam/bkit/security/advisories/new).
Include:

- the affected version (`bkit --version`, Blood version, engine used);
- a minimal reproduction or clear description of the impact;
- any relevant logs with secrets removed.

You can expect an acknowledgement within a few days. This is a small, volunteer
maintained project, so please allow reasonable time for a fix and coordinated
disclosure.

## Security model and known boundaries

bkit is a local developer and agent tool. Its security properties follow from the
following design choices:

- **Local session transport.** The CLI and the session daemon communicate over a
  Unix domain socket inside a `0700` session directory under the state root
  (`$BKIT_STATE`, `$HOME/.local/state/bkit`, or `/tmp/bkit-state`). The socket is
  not individually `chmod`-ed; protection comes from the private directory. Other
  processes running as the same user can connect to the socket and send wire v1
  envelopes. There is no additional authentication in wire v1.
- **Session names are path components.** Names are restricted to `[A-Za-z0-9._-]`,
  1-64 bytes, and cannot be `.` or `..`.
- **Secrets stay out of output.** Values read from the environment via
  `--env NAME` are redacted from reports, traces and video warnings. `state-save`
  files are created with mode `0600` and never overwritten. `read` refuses to print
  password fields.
- **Page content is untrusted data.** Snapshot, `find`, and `read` output quotes
  page text; bkit never interprets page content as instructions.
- **Uploads are bounded.** `upload` is limited to 16 MiB per file; with
  `--upload-root`, symlinks escaping the root are rejected.
- **Local certificates.** `open --trust-localhost` permits invalid certificates only
  for `localhost`, `*.localhost`, `127.0.0.1` and `::1`.

## Out of scope

- Multi-user isolation on a shared macOS account.
- Browser-engine vulnerabilities in WebKit, Dormer, Blood, or Chromium (report those
  upstream).
- Sites or services accessed through pages you choose to open.
