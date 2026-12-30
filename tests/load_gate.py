"""Machine load/uptime stamps for timing-sensitive QA receipts.

The lead's rule: no parallel suites while the 1-minute load is above 12, and
timing failures under high load are inconclusive rather than pass or fail.
"""

import os
import subprocess
import time

LIMIT = 12.0


def short():
    """Cheap stamp safe to attach to each command receipt."""
    try:
        one, five, fifteen = os.getloadavg()
    except OSError:
        one = five = fifteen = 0.0
    return {
        "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "load_1m": round(one, 2),
        "load_5m": round(five, 2),
        "load_15m": round(fifteen, 2),
    }


def full():
    """Full stamp including the literal uptime output for a result row."""
    stamp = short()
    try:
        stamp["uptime"] = subprocess.check_output(
            ["uptime"], text=True, stderr=subprocess.DEVNULL, timeout=5
        ).strip()
    except (OSError, subprocess.SubprocessError):
        stamp["uptime"] = "unavailable"
    return stamp


def high(stamp=None):
    return (stamp or short())["load_1m"] > LIMIT


def timing_inconclusive(note, *stamps):
    """A timing failure during a high-load run is inconclusive, not pass/fail."""
    if not any(high(stamp) for stamp in stamps if stamp):
        return False
    text = note.lower()
    return any(word in text for word in (
        "timeout", "timed out", "within", "blocked", "deadline", "wait",
        "slow", "cancel", "settled", "under 200", "milliseconds", "ms",
    ))
