import ast
def main_source(s):
    if 'MANUAL_AMOUNTS_V1' in s:raise ValueError('Already patched')
    old='                    target_filter=amount_refresh_target,'
    assert s.count(old)==1
    s=s.replace(old,old+' manual_amounts=True,')
    start=s.index('    # 캘린더/리포트에 사용할 공사 기초금액 상세정보를 공고별 1회 조회한다.')
    end=s.index('    log("[FILTER] target rows=%d" % len(rows))',start)
    s=s[:start]+'''    # MANUAL_AMOUNTS_V1: no amount-only API or document enrichment.
    log("[BASIS_AMOUNT][MANUAL] amount-only queries disabled; use calendar detail URL")

'''+s[end:]
    old='    # __GCAL_ESTIMATED_PRICE_FIX_V1__'
    assert s.count(old)==1
    s=s.replace(old,'''    # MANUAL_AMOUNTS_V1: explicit manual status; no fabricated zero values.
    detail_lines = ("기초금액 : 수동 확인(하단 상세URL)\\n낙찰하한율 : %s" % lower_rate
                    if is_goods else
                    "기초금액 : 수동 확인(하단 상세URL)\\n순공사원가 : 수동 확인(하단 상세URL)\\nA값 : 수동 확인(하단 상세URL)")

'''+old)
    ast.parse(s);return s

def refresh_source(s):
    old='now=None, dry_run=False, limit=6, only_keys=None, target_filter=None):'
    assert s.count(old)==1
    s=s.replace(old,'now=None, dry_run=False, limit=6, only_keys=None, target_filter=None, manual_amounts=False):')
    old='    cancelled = set()'
    assert s.count(old)==1
    s=s.replace(old,'''    if manual_amounts:
        # Keep independent inspection-title maintenance; skip every amount candidate/query/write.
        log("[BASIS_REFRESH][MANUAL] amount refresh disabled")
        return {"manual_amounts": True, "attempted": 0, "updated": 0}
'''+old)
    ast.parse(s);return s
