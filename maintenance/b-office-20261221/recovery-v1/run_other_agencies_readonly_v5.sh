#!/usr/bin/env bash
# B-office scheduled read-only agency probes; never sends alerts or calendars.
set -Eeuo pipefail
ROOT=/home/bidadmin/bid-collectors-staging
OUT=/home/bidadmin/bid-sync/outbox
LOGS=/home/bidadmin/bid-sync/collector-logs
AGENCY="${1:-}"
PREFLIGHT=/home/bidadmin/bid-sync/recovery-v1/preflight.py
case "$AGENCY" in kepco|d2b|nr) ;; *) echo "[STOP] unknown agency"; exit 2;; esac
[[ "$(id -un)" == bidadmin ]] || exit 3
[[ -x "$ROOT/.venv/bin/python" ]] || exit 4
mkdir -p "$LOGS" "$OUT/data" "$OUT/logs"
STAMP=$(date +%Y%m%d_%H%M%S)_$$
LOG="$LOGS/${AGENCY}_${STAMP}.log"
exec 9>"$LOGS/${AGENCY}.lock"
flock -n 9 || { echo "[SKIP] $AGENCY already running" >"$LOG"; /usr/bin/python3 /home/bidadmin/bid-sync/recovery-v1/record_execution.py skip "$AGENCY" || true; exit 0; }
on_exit() {
 code=$?
 echo "[FINISH] $(date -Is) agency=$AGENCY exit=$code" >>"$LOG"
 tmp="$OUT/logs/.B_${AGENCY}_${STAMP}.log.tmp"
 if cp "$LOG" "$tmp"; then mv "$tmp" "$OUT/logs/B_${AGENCY}_${STAMP}.log"; else rm -f "$tmp"; fi
}
trap on_exit EXIT
cd "$ROOT"
export PYTHONUNBUFFERED=1
{
 echo "[START] $(date -Is) agency=$AGENCY mode=READ_ONLY_NO_SEND"
 /usr/bin/python3 "$PREFLIGHT" "$AGENCY"
 case "$AGENCY" in
  kepco)
   /usr/bin/timeout -k 15s 180s .venv/bin/python kepco/kepco_srm_collect_B_TEST.py --days 14 --no-send
   python3 - "$ROOT/kepco/output" "$OUT/data" <<'PY'
from pathlib import Path
import sys
src,dst=map(Path,sys.argv[1:])
files=sorted(src.glob("KEPCO_SRM_공사공고_20*.xlsx"),key=lambda p:p.stat().st_mtime,reverse=True)
if not files: raise RuntimeError("No dated KEPCO output found")
p=files[0]
from datetime import datetime,timezone
if datetime.now(timezone.utc).timestamp()-p.stat().st_mtime>240: raise RuntimeError("KEPCO result is not fresh")
target=dst/("KEPCO_B_NO_SEND_"+p.name.split("공사공고_")[-1])
tmp=dst/("."+target.name+".tmp")
tmp.write_bytes(p.read_bytes())
tmp.replace(target)
print("[EXPORTED]",target)
PY
   # BEGIN KEPCO_CORE_SHADOW_V1
   KEPCO_CORE_BUDGET=$((210 - SECONDS))
   if (( KEPCO_CORE_BUDGET >= 50 )); then
    core_status=0
    /usr/bin/timeout -k 5s "${KEPCO_CORE_BUDGET}s" .venv/bin/python -u kepco/kepco_core_detail_no_send.py --budget "$((KEPCO_CORE_BUDGET - 5))" --max-targets 5 || core_status=$?
    .venv/bin/python -u kepco/aggregate_core_coverage_no_send.py
    if (( core_status != 0 )); then exit "$core_status"; fi
   else
    echo "[CORE_NOT_EXERCISED] remaining service budget=${KEPCO_CORE_BUDGET}s; no readiness claim"
   fi
   # END KEPCO_CORE_SHADOW_V1
   ;;
  d2b) /usr/bin/timeout -k 5s 220s .venv/bin/python -u d2b/full_window_validate_NO_SEND.py; .venv/bin/python d2b/publish_handoff_manifest.py ;;
  nr)
   /usr/bin/timeout -k 10s 180s .venv/bin/python -u nr/full_detail_validate_NO_SEND.py
   /usr/bin/timeout -k 5s 150s .venv/bin/python -u nr/publish_nr_handoff.py
   ;;
 esac
} >>"$LOG" 2>&1
