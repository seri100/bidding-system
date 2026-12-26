"""Defer a repeated official transport failure to the existing regular timer."""
import datetime as dt
import json
from pathlib import Path
import re
import sys

WINDOW = dt.timedelta(minutes=30)
FINISH = re.compile(r"\[FINISH\] (\S+) agency=nr exit=(\d+)")


def tail(path):
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - 65536))
        return stream.read().decode("utf-8", errors="replace").splitlines()


def transport_failure(lines, status):
    if status in (1, 6) and any(line.startswith("[NR_LIST_TRANSPORT_RETRY] ") for line in lines):
        return True
    if status not in (6, 75):
        return False
    for line in lines:
        if line.startswith("[PREFLIGHT] "):
            try:
                result = json.loads(line.removeprefix("[PREFLIGHT] "))
            except ValueError:
                continue
            if (
                result.get("agency") == "nr"
                and result.get("check") == "network"
                and result.get("status") == "RETRY"
            ):
                return True
    return False


def should_defer(current, status, now):
    if not transport_failure(tail(current), status):
        return False
    prior = next((
        path for path in sorted(current.parent.glob("nr_*.log"), reverse=True)
        if path.name < current.name
    ), None)
    if prior is None:
        return False
    lines = tail(prior)
    for line in reversed(lines):
        match = FINISH.fullmatch(line)
        if match:
            completed = dt.datetime.fromisoformat(match[1])
            return 0 <= (now - completed).total_seconds() <= WINDOW.total_seconds() and transport_failure(lines, int(match[2]))
    return False


if __name__ == "__main__":
    try:
        defer = should_defer(Path(sys.argv[1]), int(sys.argv[2]), dt.datetime.now(dt.timezone.utc))
    except (OSError, TypeError, ValueError):
        defer = False
    sys.exit(0 if defer else 1)
