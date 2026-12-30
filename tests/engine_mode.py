"""Explicit engine selection shared by executable suites (ADR-0011)."""

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

PATCHED = "--engine-patched" in sys.argv
if PATCHED:
    sys.argv.remove("--engine-patched")
    engine = os.environ.get("BKIT_PATCHED_ENGINE")
    if not engine or not Path(engine).is_absolute() or not Path(engine).is_file():
        raise SystemExit("--engine-patched requires BKIT_PATCHED_ENGINE=/absolute/path/to/dormer")
else:
    # Do not inherit an accidental patched-engine shim earlier in PATH.
    # Resolution order: BKIT_PINNED_ENGINE, then dormer on PATH.
    pinned = os.environ.get("BKIT_PINNED_ENGINE")
    if pinned:
        if not Path(pinned).is_absolute() or not Path(pinned).is_file():
            raise SystemExit("BKIT_PINNED_ENGINE must be an absolute path to an existing dormer file: " + pinned)
        engine = pinned
    else:
        found = shutil.which("dormer")
        if found:
            engine = found
        else:
            raise SystemExit(
                "Pinned Dormer 24a24bd is missing. Install Dormer (danielwh2/dormer@24a24bd) "
                "on PATH or set BKIT_PINNED_ENGINE=/absolute/path/to/dormer"
            )

ENGINE = str(Path(engine).resolve())
MODE = "PATCHED" if PATCHED else "PINNED"
_directory = tempfile.mkdtemp(prefix="bke-", dir="/tmp")
Path(_directory, "dormer").symlink_to(ENGINE)
os.environ["PATH"] = _directory + os.pathsep + os.environ.get("PATH", "")
# The engine process must exit before its temporary PATH entry is removed.
atexit.register(shutil.rmtree, _directory, True)
print("Engine mode: " + MODE, flush=True)
