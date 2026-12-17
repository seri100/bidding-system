#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""n_data 물품 알림톡 표시 패치. Python 3.7 호환. 기본 실행은 검증만.
운영 Pi에서: python3 apply_goods_award_label.py
적용: flock -n /tmp/main_send.lock python3 apply_goods_award_label.py --apply
"""
import argparse
import ast
import datetime
import os
from pathlib import Path
import shutil
import tempfile
import re

MARKER = "# GOODS_AWARD_LABEL_V1"
ANCHOR = "    # PROCUREMENT_COMPREHENSIVE_LABEL_V1"
FUNC = "_alimtalk_award_title_v1"
INSERT = r'''    # GOODS_AWARD_LABEL_V1
    # 물품 구간은 낙찰방법세부기준 원문만 사용한다.
    goods_standard = (
        "물품의평가기준" in text
        or "물품구매" in text
        or "물품제조" in text
    )
    if goods_standard:
        if "지방자치단체입찰시낙찰자결정기준" in text:
            goods_agency = "지자체"
        elif (
            "조달청물품구매" in text
            and ("적격심사" in text or "계약이행능력심사" in text)
        ):
            goods_agency = "조달"
        elif "조달청물품제조" in text and "적격심사" in text:
            goods_agency = "조달"
        else:
            return unchanged("물품 기준명 미지원")

        # 예: 10억원 이상, 10억원 미만, 2억1천만원, 고시금액.
        goods_amount = r"(?:\d+억(?:원|\d+천만원)?|\d+만원|고시금액)"
        goods_prefix = r"추정가격(?:이|은)?[:：]?"
        goods_sep = r"(?:(?:이고|이며|및)|[,·ㆍ~∼～/＿_－—–\-])*"
        goods_pair = re.search(
            goods_prefix + "(" + goods_amount + r")(이상|미만)"
            + goods_sep + "(" + goods_amount + r")(이상|미만)",
            text,
        )

        def goods_short(amount):
            return amount[:-1] if amount.endswith("억원") else amount

        if goods_pair:
            a, ad, b, bd = goods_pair.groups()
            if ad == bd or a == b:
                return unchanged("물품 구간 해석 불가")
            lower, upper = (a, b) if ad == "이상" else (b, a)
            goods_band = "{}이상_{}미만".format(
                goods_short(lower), goods_short(upper))
        else:
            goods_one = re.search(
                goods_prefix + "(" + goods_amount + r")(이상|미만)", text)
            if not goods_one:
                return unchanged("물품 추정가격 구간 해석 불가")
            # 비정형 범위를 단일 구간으로 잘못 축약하지 않는다.
            if re.search(goods_amount + r"(이상|미만)", text[goods_one.end():]):
                return unchanged("물품 복합 구간 해석 불가")
            amt, direction = goods_one.groups()
            goods_band = goods_short(amt) + direction

        label = "{} {} 물품".format(goods_agency, goods_band)
        title = re.sub(
            r"(?:\s*/\s*(?:지자체|조달)\s*(?:"
            r"(?:\d+억(?:\d+천만원)?|\d+만원|고시금액)\s*(?:이상|미만)"
            r"(?:_\s*(?:\d+억(?:\d+천만원)?|\d+만원|고시금액)\s*(?:이상|미만))?"
            r"(?:\s*물품)?|종합심사)\s*)+$",
            "", title
        ).rstrip()
        print("[AWARD_LABEL] bid={} label={}".format(bid_no, label))
        return title + "/" + label

'''

def getfunc(source):
    tree = ast.parse(source)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == FUNC]
    if len(nodes) != 1:
        raise ValueError("대상 함수가 1개가 아닙니다. 운영본 확인 필요.")
    return nodes[0]

def isolated(source):
    node = getfunc(source)
    mod = ast.parse("")
    mod.body = [node]
    ns = {}
    exec(compile(mod, "<award-label-only>", "exec"), ns)
    return ns[FUNC]

def check(before, after):
    compile(after, "<candidate>", "exec")
    old, new = isolated(before), isolated(after)
    def run(fn, title, method):
        return fn(title, {"낙찰방법세부기준": method, "bid_no": "TEST"})
    cases = [
        ("지방자치단체 입찰시 낙찰자 결정기준 - 추정가격이 10억원 이상인 물품의 평가기준(물품구매)", "지자체 10억이상 물품"),
        ("지방자치단체 입찰시 낙찰자 결정기준 - 추정가격이 10억원 미만인 물품의 평가기준(물품구매)", "지자체 10억미만 물품"),
        ("조달청 물품구매 적격심사 세부기준 - 추정가격이 10억원 이상인 물품구매", "조달 10억이상 물품"),
        ("조달청 물품구매 적격심사 세부기준 - 추정가격이 10억원 미만 고시금액 이상인 물품구매", "조달 고시금액이상_10억미만 물품"),
        ("지방자치단체 입찰시 낙찰자 결정기준 - 추정가격이 2억1천만원 이상 10억원 미만인 물품의 평가기준(물품구매)", "지자체 2억1천만원이상_10억미만 물품"),
    ]
    for method, label in cases:
        for title in ("대곡고등학교 관급자재", "[변경공고] 대곡고등학교 관급자재",
                      "[취소공고] 대곡고등학교 관급자재"):
            expected = title + "/" + label
            assert run(new, title, method) == expected, (method, expected)
            assert run(new, expected, method) == expected, ("중복", method)
    ordinary = [
        "지방자치단체 입찰시 낙찰자 결정기준 - 추정가격이 30억원 미만 10억원 이상인 입찰공사(실적제한 아님)",
        "지방자치단체 입찰시 낙찰자 결정기준 - 추정가격이 2억원 미만인 입찰공사",
        "조달청 시설공사 적격심사 세부기준 - 추정가격 50억원 미만 10억원 이상인 공사",
        "조달청 공사계약 종합심사낙찰제 심사세부기준",
        "소액수의견적",
        "",
    ]
    for method in ordinary:
        assert run(new, "기계공사", method) == run(old, "기계공사", method), method
    for method in (
        "지방자치단체 입찰시 낙찰자 결정기준 - 물품의 평가기준(물품구매)",
        "미확인기관 - 추정가격 10억원 이상 물품구매",
        "지방자치단체 입찰시 낙찰자 결정기준 - 추정가격 10억원 이상 또는 50억원 미만 물품구매",
    ):
        assert run(new, "물품", method) == "물품", method
    print("[OK] 물품 분류 30건(중복 포함), 공사/기타 회귀 6건, 불명확한 기준 3건 통과")

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--target", default="/home/pi/n_data/kakao_send_tb0485.py")
    ap.add_argument("--apply", action="store_true", help="검증 후 백업하고 적용")
    args = ap.parse_args()
    target = Path(args.target)
    if not target.is_file() or target.is_symlink():
        raise SystemExit("[STOP] 운영 소스 파일 확인 필요: " + str(target))
    with target.open("r", encoding="utf-8", newline="") as f:
        original = f.read()
    # Pi의 LF 원본만 수정한다. 줄바꿈 형식을 임의 변경하지 않는다.
    if "\r" in original:
        raise SystemExit("[STOP] LF가 아닌 줄바꿈 형식: 수동 검토 필요")
    node = getfunc(original)
    if MARKER in original:
        if original.count(INSERT) != 1:
            raise SystemExit("[STOP] 부분 적용 또는 다른 버전 발견, 수동 확인 필요")
        check(original.replace(INSERT, "", 1), original)
        print("[OK] 이미 적용됨. 파일 변경 없음.")
        return
    lines = original.splitlines(True)
    start = node.lineno - 1
    end = next((n.lineno - 1 for n in ast.parse(original).body if n.lineno > node.lineno), len(lines))
    segment = "".join(lines[start:end])
    if segment.count(ANCHOR) != 1 or original.count(ANCHOR) != 1:
        raise SystemExit("[STOP] 예상한 함수 구조와 다름. 파일 변경 없음.")
    required = ('fields.get("낙찰방법세부기준")', "def unchanged(reason):",
                'unicodedata.normalize("NFKC"', "text = re.sub", "bid_no = str(")
    if not all(key in segment for key in required):
        raise SystemExit("[STOP] 예상한 함수 변수와 다름. 파일 변경 없음.")
    candidate = original.replace(ANCHOR, INSERT + ANCHOR, 1)
    check(original, candidate)
    if not args.apply:
        print("[CHECK_ONLY] 운영 소스 변경 없음. --apply 로 적용 가능.")
        return
    # 외부 flock과 별개로 검증 중 소스 변경을 확인한다.
    if target.read_bytes() != original.encode("utf-8"):
        raise SystemExit("[STOP] 검증 중 원본이 변경됨. 다시 확인 필요.")
    backup = target.with_name(target.name + ".bak_" +
                              datetime.datetime.now().strftime("%Y%m%d_%H%M%S") +
                              "_goods_award_label")
    if backup.exists():
        raise SystemExit("[STOP] 백업 파일이 이미 존재함.")
    shutil.copy2(str(target), str(backup))
    fd, path = tempfile.mkstemp(prefix="." + target.name + ".", dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(candidate.encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        shutil.copystat(str(target), path)
        if target.read_bytes() != original.encode("utf-8"):
            raise SystemExit("[STOP] 적용 직전 원본 변경 감지.")
        os.replace(path, str(target))
    finally:
        if os.path.exists(path):
            os.unlink(path)
    print("[BACKUP] " + str(backup))
    print("[APPLIED] " + str(target))
    print("[NOTE] 알림톡 발송/캘린더 변경/타이머 변경 없음.")

if __name__ == "__main__":
    main()
