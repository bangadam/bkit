#!/usr/bin/env python3
"""ADR-0021: per-action elapsed wall time (median and worst), with page effects checked."""

import argparse
import json
import os
import pathlib
import statistics
import sys
import tempfile

import load_gate
from parity import PAGES, Driver, U

PAGES.update({
    "timing-static": "<script>window.clicks=0</script><button id=b onclick='window.clicks++'>Save</button><p>Static</p>",
    "timing-changing": "<script>let n=0;setInterval(()=>{counter.textContent=++n},50);window.clicks=0</script><button id=b onclick='window.clicks++'>Save</button><p id=counter>0</p>",
    "timing-form": "<script>window.clicks=0</script><input aria-label=Name><button id=b onclick=\"window.clicks++;o.textContent=document.querySelector('input').value\">Save</button><output id=o></output>",
    "timing-5000": "<script>window.clicks=0</script><table>" + "".join(f"<tr><td>Row {i}</td><td><button>Open {i}</button></td></tr>" for i in range(5000)) + "</table><button id=b onclick='window.clicks++'>Save</button>",
})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", default=os.environ.get("BKIT_BIN", str(pathlib.Path(__file__).resolve().parent.parent / "build/bkit")))
    parser.add_argument("--output", type=pathlib.Path, required=True)
    parser.add_argument("--runs", type=int, default=7)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    results = []
    for page in ("timing-form", "timing-static", "timing-changing", "timing-5000"):
        directory = pathlib.Path(tempfile.mkdtemp(prefix="timing-", dir="/tmp"))
        k = Driver("bkit", args.binary, str(directory))
        k.env.pop("BKIT_SESSION", None)
        rows = []
        load_start = load_gate.full()
        try:
            opened = k.go(["open", U + "/" + page], timeout=25)
            if opened["rc"]:
                raise RuntimeError(str(opened))
            for n in range(args.runs):
                action = ["--json", "click", "#b"]
                result = k.go(action, timeout=20)
                if result["rc"] != 0 or not isinstance(json.loads(result["stdout"]).get("report"), dict):
                    raise RuntimeError(f"{page} action failed or omitted report: {result}")
                rows.append(result["seconds"] * 1000)
                if k.value("window.clicks") != n + 1:
                    raise RuntimeError(f"{page}: click counter did not advance exactly once")
                if page == "timing-form" and n == 0:
                    filled = k.go(["fill", "input", "Name"])
                    if filled["rc"] != 0:
                        raise RuntimeError(str(filled))
        except Exception as exc:
            load_end = load_gate.full()
            status = "INCONCLUSIVE" if load_gate.timing_inconclusive(str(exc), load_start, load_end) else "FAIL"
            (args.output / f"{page}-failure.json").write_text(json.dumps({"page": page, "status": status, "note": str(exc), "commands": k.log, "load_start": load_start, "load_end": load_end}, indent=2))
            raise
        finally:
            k.stop()
        row = {
            "page": page,
            "status": "PASS",
            "commands": k.log,
            "load_start": load_start,
            "load_end": load_gate.full(),
            "runs": len(rows),
            "median_ms": statistics.median(rows) if rows else None,
            "worst_ms": max(rows) if rows else None,
            "samples_ms": rows,
        }
        results.append(row)
        (args.output / f"{page}.json").write_text(json.dumps(row, indent=2))
        print(f"{page}: n={row['runs']} median={row['median_ms']:.1f}ms worst={row['worst_ms']:.1f}ms", flush=True)
    (args.output / "summary.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    sys.exit(main())
