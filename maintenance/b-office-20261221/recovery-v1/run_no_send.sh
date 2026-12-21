#!/usr/bin/env bash
# Safe scheduled B-office trial collector, NEVER sends alerts.
set -Eeuo pipefail
export HOME=/home/bidadmin
ROOT="$HOME/bid-collectors-staging"
AGENCY="${1:-}"
PREFLIGHT="$HOME/bid-sync/recovery-v1/preflight.py"
case "$AGENCY" in road|water) ;; *) echo "Allowed: road or water"; exit 2;; esac
[ "$(id -un)" = "bidadmin" ] || { echo "User bidadmin only"; exit 3; }
[ -f "$ROOT/run_NO_SEND.py" ] || exit 4
[ -x "$ROOT/.venv/bin/python" ] || exit 5
[ -x /usr/bin/flock ] || exit 6
mkdir -p "$HOME/bid-sync/collector-logs"
LOG="$HOME/bid-sync/collector-logs/${AGENCY}_$(date +%Y%m%d_%H%M%S).log"
exec 9>"$HOME/bid-sync/collector-logs/${AGENCY}.lock"
if ! flock -n 9; then echo "[SKIP] ${AGENCY} already running $(date -Is)" >> "$LOG"; /usr/bin/python3 /home/bidadmin/bid-sync/recovery-v1/record_execution.py skip "$AGENCY" || true; exit 0; fi
{
 echo "[START] $(date -Is) agency=$AGENCY mode=NO_SEND"
 cd "$ROOT"
 export PYTHONUNBUFFERED=1
 if /usr/bin/python3 "$PREFLIGHT" "$AGENCY"; then
   :
 else
   code=$?
   echo "[END] $(date -Is) preflight_exit=$code"
   exit "$code"
 fi
 if /usr/bin/timeout --signal=TERM --kill-after=12s 320s "$ROOT/.venv/bin/python" "$ROOT/run_NO_SEND.py" "$AGENCY" --hours 48; then
   code=0
 else
   code=$?
 fi
 echo "[END] $(date -Is) exit=$code"
 exit "$code"
} >> "$LOG" 2>&1
