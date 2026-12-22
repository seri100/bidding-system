"""Suppress only fully recovered incentive-range failures in successful runs."""
from pathlib import Path
import argparse

ANCHOR = """    for line in lines:
        if "[API][RETRY]" in line:"""
REPLACEMENT = """    recovered_incentive_range = (
        return_code == 0 and nas_ok
        and "[COLLECTION][COMPLETE]" in text and "[MAIN] END" in text
        and "[API02][NOTICE_FALLBACK_COMPLETE]" in text
    )
    for line in lines:
        if (recovered_incentive_range and any(marker in line for marker in ("[API][REQUEST_FAILED]", "[API][RETRY]"))
                and "url=https://apis.data.go.kr/1230000/ad/BidPublicInfoService02/getBidPblancIncntvRgnListInfo02 " in line):
            continue
        if "[API][RETRY]" in line:"""

def patched(source):
    if "    recovered_incentive_range = (" in source:
        old = "if (recovered_incentive_range and \"[API][REQUEST_FAILED]\" in line"
        new = "if (recovered_incentive_range and any(marker in line for marker in (\"[API][REQUEST_FAILED]\", \"[API][RETRY]\"))"
        if old in source:
            source = source.replace(old, new, 1)
            compile(source, "error_alert_monitor.py", "exec")
        elif new not in source:
            raise ValueError("Existing recovery filter differs from reviewed versions")
        return source
    if source.count(ANCHOR) != 1:
        raise ValueError("error monitor patch context differs")
    result = source.replace(ANCHOR, REPLACEMENT, 1)
    compile(result, "error_alert_monitor.py", "exec")
    return result

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("path", type=Path)
    args = ap.parse_args()
    source = args.path.read_text(encoding="utf-8")
    result = patched(source)
    if result != source:
        raise SystemExit("Apply with the documented backed-up atomic installer")
    print("Patch already applied")
