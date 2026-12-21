#!/usr/bin/env bash
set -euo pipefail
# Wait for the original interactive Remote agent, without creating a second session.
guard=/home/bidadmin/bid-sync/recovery-v1/old-agent.json
while /usr/bin/python3 - "$guard" <<'PY'
import json,pathlib,sys
try:
    d=json.loads(pathlib.Path(sys.argv[1]).read_text())
    if pathlib.Path("/proc/sys/kernel/random/boot_id").read_text().strip()!=d["boot"]: raise ValueError()
    stat=pathlib.Path("/proc",str(d["pid"]),"stat").read_text()
    if stat.rsplit(")",1)[1].split()[19] == d["start"]: sys.exit(0)
except (OSError,ValueError,KeyError,IndexError): pass
sys.exit(1)
PY
do
    echo "[DC-RECOVERY] waiting for original interactive agent to stop"
    sleep 15
done
echo "[DC-RECOVERY] starting managed agent"
exec /usr/local/bin/npx --yes @wonderwhy-er/desktop-commander@latest remote
