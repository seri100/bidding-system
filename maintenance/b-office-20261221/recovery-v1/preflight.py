#!/usr/bin/env python3
"""Bounded B-office collector preflight. No HTTP request and no send side effects."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import sys
import tempfile
from datetime import datetime

TRANSIENT_EXIT = 75
MIN_FREE_GIB = 5.0
DEFAULT_STATE_ROOT = Path("/home/bidadmin/bid-sync")
AGENCY_HOSTS = {
    "d2b": "www.d2b.go.kr",
    "nr": "ebid.kr.or.kr",
    "kepco": "srm.kepco.net",
    "road": "ebid.ex.co.kr",
    "water": "ebid.kwater.or.kr",
}


def emit(status: str, agency: str, **fields: object) -> None:
    payload = {
        "time": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": status,
        "agency": agency,
        **fields,
    }
    print("[PREFLIGHT] " + json.dumps(payload, ensure_ascii=False, sort_keys=True), flush=True)


def transient_fail(agency: str, check: str, detail: str) -> int:
    emit("RETRY", agency, check=check, detail=detail)
    return TRANSIENT_EXIT


def writable_probe(path: Path) -> None:
    if not path.is_dir():
        raise RuntimeError(f"missing directory: {path}")
    fd, name = tempfile.mkstemp(prefix=".preflight-", dir=path)
    try:
        os.write(fd, b"ok\n")
        os.fsync(fd)
    finally:
        os.close(fd)
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("agency", choices=sorted(AGENCY_HOSTS))
    parser.add_argument("--state-root", type=Path, default=DEFAULT_STATE_ROOT)
    parser.add_argument("--simulate", choices=("none", "disk", "network", "write"), default="none")
    args = parser.parse_args()

    state_root = args.state_root.resolve()
    if args.simulate != "none":
        test_ok = os.environ.get("BID_PREFLIGHT_TEST_MODE") == "1"
        if not test_ok or not str(state_root).startswith("/tmp/"):
            emit("CONFIG_ERROR", args.agency, check="test_guard", detail="simulation requires test mode and /tmp state root")
            return 2

    outbox = state_root / "outbox"
    log_dir = state_root / "collector-logs"

    try:
        if args.simulate == "disk":
            raise OSError("simulated low disk")
        free_gib = shutil.disk_usage(state_root).free / (1024 ** 3)
        if free_gib < MIN_FREE_GIB:
            return transient_fail(args.agency, "disk", f"free_gib={free_gib:.2f} threshold={MIN_FREE_GIB:.2f}")
    except OSError as exc:
        return transient_fail(args.agency, "disk", f"{type(exc).__name__}: {exc}")

    try:
        if args.simulate == "write":
            raise OSError("simulated write failure")
        writable_probe(outbox / "data")
        writable_probe(log_dir)
    except (OSError, RuntimeError) as exc:
        return transient_fail(args.agency, "write", f"{type(exc).__name__}: {exc}")

    host = AGENCY_HOSTS[args.agency]
    try:
        if args.simulate == "network":
            raise OSError("simulated network outage")
        socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        with socket.create_connection((host, 443), timeout=5):
            pass
    except (OSError, socket.gaierror) as exc:
        return transient_fail(args.agency, "network", f"host={host} {type(exc).__name__}: {exc}")

    emit("PASS", args.agency, host=host, free_gib=round(free_gib, 2), http_requests=0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
