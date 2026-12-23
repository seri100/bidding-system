"""Narrowly avoid institution-name-only allowed-region false positives.

Low-price notices require exact official non-allowed participation and site
regions; explicit allowed/joint/nationwide or ambiguous region evidence keeps
the old policy. No queries, no existing event/state deletion. Apply only under
the collector execution lock and retain backups.
"""
import argparse
import ast
import datetime
import os
from pathlib import Path
import shutil
import tempfile

MARKER = "GCAL_EXPLICIT_REGION_CONTEXT_GUARD_V1"
HELPERS = r'''
# GCAL_EXPLICIT_REGION_CONTEXT_GUARD_V1
_GCAL_OTHER_PROVINCES = frozenset((
    "서울", "서울시", "서울특별시", "경기", "경기도", "인천", "인천시",
    "인천광역시", "강원", "강원도", "강원특별자치도",
    "충남", "충청남도", "대전", "대전시", "대전광역시",
    "부산", "부산시", "부산광역시", "대구", "대구시", "대구광역시",
    "울산", "울산시", "울산광역시", "경북", "경상북도", "경남", "경상남도",
    "광주", "광주시", "광주광역시", "전북", "전라북도", "전북특별자치도",
    "전남", "전라남도", "제주", "제주도", "제주특별자치도",
))

def _gcal_exact_other_provinces(value):
    # No substring matching, guesses, addresses, or coercion of unknown regions.
    parts = [v.strip() for v in re.split(r"\s*[,/|;]\s*", str(value or "").strip())]
    return bool(parts) and all(v in _GCAL_OTHER_PROVINCES for v in parts)

def _gcal_exact_other_site(value):
    if _gcal_exact_other_provinces(value):
        return True
    # Official administrative site strings may give province and city/county/
    # district (not an arbitrary address or institution text).
    parts = str(value or "").strip().split()
    return (2 <= len(parts) <= 3 and parts[0] in _GCAL_OTHER_PROVINCES
            and all(re.fullmatch(r"[가-힣]{1,12}(?:시|군|구)", x) for x in parts[1:])
            and not _gcal_contains_any(value, GCAL_ALLOWED_REGIONS))

def _gcal_exact_region_values(text, labels):
    labels = "|".join(re.escape(x) for x in labels)
    return [v.strip() for v in re.findall(
        r"^[ \t]*(?:" + labels + r")[ \t]*[:：][ \t]*([^\r\n]+)$",
        text, re.MULTILINE) if v.strip()]

def _gcal_definite_other_region(text):
    participant = _gcal_exact_region_values(text, (
        "공식참가가능지역", "참가가능지역", "입찰참가가능지역", "지역제한", "지역제한명",
    ))
    sites = _gcal_exact_region_values(text, ("공식공사현장지역", "공사현장", "현장"))
    if (not participant or not sites
            or not all(_gcal_exact_other_provinces(v) for v in participant)
            or not all(_gcal_exact_other_site(v) for v in sites)):
        return False
    # Preserve existing affirmative or ambiguous region evidence anywhere in
    # the region fields. Do not treat institution names as region fields.
    other = _gcal_exact_region_values(text, (
        "참가지역", "공동도급지역", "공고지역", "공고범위",
    ))
    for v in other:
        if v in ("없음", "미확인", "미지정", "-", "nan", "None", "null"):
            # An unknown additional field must not override explicit official
            # participant and site data; retain if it is not clearly empty.
            if v in ("미확인", "미지정"):
                return False
            continue
        # Strip only a syntactically explicit joint-participation percentage.
        v = re.sub(r",\s*\d+(?:\.\d+)?%$", "", v).strip()
        if not _gcal_exact_other_provinces(v):
            return False
    return True

def append_gcal_official_region_evidence(message, row):
    """Append private-source region labels only when both fields are explicit.

    Never infer from representative region, title, institution, or contacts.
    The labels are for the negative context guard, not general scope inference.
    """
    raw = row.get("원문", {}) if isinstance(row, dict) else {}
    if not isinstance(raw, dict):
        return message
    participants = [str(raw.get(k) or "").strip() for k in
                    ("prtcptPsblRgnNm", "prtcptLmtRgnNm")]
    participants = list(dict.fromkeys(v for v in participants if v))
    site = str(raw.get("cnstrtsiteRgnNm") or "").strip()
    if (not participants or not site
            or not all(_gcal_exact_other_provinces(v) for v in participants)
            or not _gcal_exact_other_site(site)):
        return message
    # The existing earlier Gyeongbuk branch looks at all message text.
    # Do not introduce a new Gyeongbuk signal that could precede nationwide.
    if any(re.search(r"경북|경상북도", v) for v in participants + [site]):
        return message
    if _gcal_exact_region_values(str(message), ("공식참가가능지역", "공식공사현장지역")):
        return message
    return str(message).rstrip() + "\n공식참가가능지역 : " + " | ".join(participants) + "\n공식공사현장지역 : " + site + "\n"

'''

def patch_calendar(source):
    if MARKER in source:
        return source
    anchor = "def gcal_sync_filter_decision(message_text: str):"
    if source.count(anchor) != 1:
        raise ValueError("filter anchor differs")
    source = source.replace(anchor, HELPERS + "\n" + anchor, 1)
    anchor = "    if _gcal_is_allowed_region_notice(message_text):"
    if source.count(anchor) != 1:
        raise ValueError("region branch anchor differs")
    source = source.replace(anchor, (
        "    if (price is not None and 0 < price < GCAL_PRICE_LIMIT_WON\n"
        "            and _gcal_definite_other_region(message_text)):\n"
        "        return False, \"10억 미만 + 명시 참가/현장지역 허용대상 아님\"\n\n"
        + anchor), 1)
    compile(source, "<calendar>", "exec")
    return source

def patch_builder(source):
    if MARKER in source:
        return source
    anchor = '    value = str(row.get("협정마감일시", "") or raw.get("cmmnSpldmdAgrmntClseDt", "") or "").strip()'
    if source.count(anchor) != 1:
        raise ValueError("builder anchor differs")
    source = source.replace(anchor,
        "    # " + MARKER + "\n"
        "    from modules.calendar_sync import append_gcal_official_region_evidence\n"
        "    message = append_gcal_official_region_evidence(message, row)\n" + anchor, 1)
    compile(source, "<builder>", "exec")
    return source

def isolated_policy(source):
    """Compile actual filter AST and only its pure dependencies, no I/O."""
    import re
    import html
    tree = ast.parse(source)
    names = {"_gcal_unescape_text", "_gcal_normalize", "_gcal_contains_any",
             "_gcal_extract_labeled_values", "_gcal_extract_price_won",
             "_gcal_extract_region_text", "_gcal_is_lh_or_land_housing_notice",
             "_gcal_is_allowed_region_notice", "gcal_sync_filter_decision",
             "_gcal_exact_other_provinces", "_gcal_exact_other_site", "_gcal_exact_region_values",
             "_gcal_definite_other_region", "append_gcal_official_region_evidence"}
    constants = {"GCAL_PRICE_LIMIT_WON", "GCAL_ALLOWED_REGIONS",
                 "GCAL_EXCLUDED_LH_KEYWORDS", "GCAL_PRICE_LABELS",
                 "GCAL_REGION_LABELS", "GCAL_CONTEXT_LABELS", "GCAL_ALL_LABELS",
                 "_GCAL_OTHER_PROVINCES"}
    nodes = []
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and n.name in names:
            nodes.append(n)
        elif isinstance(n, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id in constants for t in n.targets):
            nodes.append(n)
    block = ast.Module(body=nodes)
    block.type_ignores = []
    namespace = {"re": re, "html": html}
    exec(compile(block, "<actual-filter>", "exec"), namespace)
    return namespace

def self_test(old, new):
    before = isolated_policy(old)["gcal_sync_filter_decision"]
    ns = isolated_policy(new)
    after = ns["gcal_sync_filter_decision"]
    head = "공고명 : 시험공고\n발주기관 : 세종대학교\n추정가격 : 500000000원\n"
    conflict = head + "참가가능지역 : 서울특별시\n공사현장 : 서울\n공동도급지역 : 없음\n"
    assert before(conflict)[0] is True
    assert after(conflict)[0] is False
    assert after(conflict.replace("공사현장 : 서울", "공사현장 : 서울특별시 종로구"))[0] is False
    assert after(conflict.replace("공사현장 : 서울", "공사현장 : 서울 세종구"))[0] is True
    cases = [
        head,  # legacy fallback without explicit evidence
        head + "참가가능지역 : 서울\n",  # site unknown
        head + "참가가능지역 : 서울\n공사현장 : 미확인\n",
        head + "참가가능지역 : 서울\n공사현장 : 서울\n공동도급지역 : 충북,30%\n",
        head + "참가가능지역 : 서울 | 충북\n공사현장 : 서울\n",
        head + "참가가능지역 : 전국\n공사현장 : 서울\n",
        conflict.replace("500000000", "1000000000"),
        conflict.replace("추정가격 : 500000000원\n", ""),
        conflict.replace("시험공고", "한국토지주택공사 시험"),
        conflict.replace("공동도급지역 : 없음", "공동도급지역 : 미확인"),
        conflict.replace("공사현장 : 서울", "공사현장 : 청주"),
        conflict.replace("참가가능지역 : 서울특별시", "참가가능지역 : 서울시 등 기타"),
        conflict.replace("참가가능지역 : 서울특별시", "참가가능지역 : 경북"),
    ]
    for m in cases:
        assert before(m)[0] == after(m)[0], m
    attach = ns["append_gcal_official_region_evidence"]
    row = {"원문": {"prtcptPsblRgnNm": "서울특별시", "cnstrtsiteRgnNm": "서울"}}
    msg = attach(head, row)
    assert msg != head and not after(msg)[0] and attach(msg, row) == msg
    assert attach(head, {"원문": {"cnstrtsiteRgnNm": "서울"}}) == head
    assert attach(head, {"원문": {"cnstrtsiteRgnNm": "서울", "prtcptPsblRgnNm": "서울 | 세종"}}) == head
    nationwide = head + "참가가능지역 : 전국\n"
    gyeongbuk = {"원문": {"cnstrtsiteRgnNm": "경북", "prtcptPsblRgnNm": "경북"}}
    assert attach(nationwide, gyeongbuk) == nationwide and after(nationwide)[0]
    assert after(attach(head.replace("500000000", "1000000000"), row))[0]
    print("REGION_GUARD_TEST_OK", len(cases)+6)

def install(path, data, suffix):
    backup = path.with_name(path.name + ".bak_" + suffix + "_explicit_region_context")
    shutil.copy2(str(path), str(backup))
    fd, tmp = tempfile.mkstemp(prefix=".region-guard-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        shutil.copymode(str(path), tmp)
        os.replace(tmp, str(path))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return backup

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("collector", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    c = args.collector / "modules" / "calendar_sync.py"
    m = args.collector / "main_send.py"
    co, mo = c.read_text(encoding="utf-8"), m.read_text(encoding="utf-8")
    cn, mn = patch_calendar(co), patch_builder(mo)
    if cn != co:
        self_test(co, cn)
    assert patch_calendar(cn) == cn and patch_builder(mn) == mn
    compile(cn, str(c), "exec")
    compile(mn, str(m), "exec")
    if args.apply and (cn != co or mn != mo):
        suffix = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        changed = []
        try:
            if cn != co:
                changed.append((c, install(c, cn, suffix)))
            if mn != mo:
                changed.append((m, install(m, mn, suffix)))
        except Exception:
            for path, backup in reversed(changed):
                shutil.copy2(str(backup), str(path))
            raise
        print("REGION_GUARD_APPLY_OK")
    else:
        print("NO_WRITE")

if __name__ == "__main__":
    main()
