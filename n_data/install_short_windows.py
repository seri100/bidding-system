"""Deploy reviewed G2B sources while holding /tmp/main_send.lock."""
import argparse
import hashlib
import os
import shutil
from datetime import datetime
from pathlib import Path
from patch_g2b_window_alerts import patched

ORIGINAL_ADAPTER_BLOB = "f2ee0f3314174c3542fdfb978c796b78e6244fc6"

def atomic_write(path, data):
    tmp = path.with_name(path.name + ".short_windows.tmp")
    tmp.write_bytes(data)
    tmp.chmod(path.stat().st_mode & 0o777 if path.exists() else 0o644)
    os.replace(str(tmp), str(path))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path("/home/pi/n_data"))
    args = ap.parse_args()
    root, source = args.root.resolve(), Path(__file__).resolve().parent
    old = (root / "g2b_api02.py").read_bytes()
    blob = hashlib.sha1(b"blob " + str(len(old)).encode() + b"\0" + old).hexdigest()
    incoming = (source / "g2b_api02.py").read_bytes()
    if blob != ORIGINAL_ADAPTER_BLOB and old != incoming:
        raise SystemExit("Live adapter differs from reviewed baseline; abort")
    candidates = {n: (source / n).read_bytes()
                  for n in ("g2b_short_windows.py", "g2b_api02.py")}
    candidates["error_alert_monitor.py"] = patched(
        (root / "error_alert_monitor.py").read_text(encoding="utf-8")).encode("utf-8")
    for name, data in candidates.items():
        compile(data, str(root / name), "exec")
    backup = root / "backups" / ("g2b_short_windows_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    backup.mkdir(parents=True)
    originals = {}
    for name in candidates:
        path = root / name
        originals[name] = path.read_bytes() if path.exists() else None
        if path.exists():
            shutil.copy2(str(path), str(backup / name))
    for name in ("g2b_pending_window", "g2b_collection_success"):
        path = root / "state" / name
        if path.exists():
            shutil.copy2(str(path), str(backup / name))
    try:
        for name, data in candidates.items():
            atomic_write(root / name, data)
    except Exception:
        for name, data in originals.items():
            if data is not None:
                atomic_write(root / name, data)
            elif (root / name).exists():
                (root / name).unlink()
        raise
    print("BACKUP", backup)
    for name in candidates:
        print("DEPLOYED", name, hashlib.sha256((root / name).read_bytes()).hexdigest())

if __name__ == "__main__":
    main()
