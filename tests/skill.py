#!/usr/bin/env python3
"""Parse every SKILL.md shell example using the real bkit CLI, with no engine."""

import argparse
import json
import os
import pathlib
import shlex
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent


def examples(path):
    in_shell = False
    for number, line in enumerate(path.read_text().splitlines(), 1):
        if line.startswith("```"):
            if in_shell:
                in_shell = False
            elif line.strip() in ("```sh", "```bash", "```shell"):
                in_shell = True
            continue
        if in_shell and line.strip() and not line.lstrip().startswith("#"):
            yield number, line.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=pathlib.Path, default=ROOT / "skills/bkit/SKILL.md")
    parser.add_argument("--binary", default=os.environ.get("BKIT_BIN", str(ROOT / "build/bkit")))
    parser.add_argument("--output", type=pathlib.Path)
    args = parser.parse_args()
    receipts = []
    failures = []
    try:
        if args.file.stat().st_size > 8192:
            raise ValueError(f"SKILL.md exceeds 8 KB: {args.file.stat().st_size}")
        rows = list(examples(args.file))
        if not rows:
            raise ValueError("no shell examples found")
        with tempfile.TemporaryDirectory(prefix="sk", dir="/tmp") as directory:
            root = pathlib.Path(directory)
            # A regular file as state root ensures open cannot launch any engine.
            blocked = root / "blocked"
            blocked.write_text("not a directory")
            env = dict(os.environ, BKIT_STATE=str(blocked), BKIT_SESSION="skill")
            for number, line in rows:
                words = shlex.split(line, comments=True)
                if not words or words[0] != "bkit":
                    raise ValueError(f"line {number}: example must start with bkit: {line}")
                for i, word in enumerate(words):
                    if word == "--env" and i + 1 < len(words):
                        env[words[i + 1]] = "skill-parser-dummy"
                    elif word.startswith("--env="):
                        env[word[6:]] = "skill-parser-dummy"
                result = subprocess.run([args.binary, *words[1:]], env=env, cwd=root, capture_output=True, text=True, timeout=5)
                receipts.append({"line": number, "command": line, "rc": result.returncode, "stdout": result.stdout, "stderr": result.stderr})
                # Usage exit 2 is exclusively a parser/argument contract failure.
                if result.returncode == 2:
                    failures.append(f"line {number}: {line}: {result.stdout}{result.stderr}")
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        failures.append(str(exc))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps({"failures": failures, "commands": receipts}, indent=2))
    for failure in failures:
        print(f"FAIL {failure}")
    print(f"{len(receipts) - len(failures)} examples passed; {len(failures)} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
