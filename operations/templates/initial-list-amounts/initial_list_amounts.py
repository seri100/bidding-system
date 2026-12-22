"""Re-use only explicitly provided initial-list amounts, without network calls.

Usage (hold the existing collector execution lock):
  python3 initial_list_amounts.py /path/to/collector [--apply]
Test-only by default. --apply backs up and atomically replaces main_send.py.
Existing amount refresh stays disabled. No existing calendar or history is edited.
"""
import argparse
import ast
import datetime
import os
from pathlib import Path
import shutil
import tempfile

MARKER = "INITIAL_LIST_AMOUNTS_V1"
HELPERS = r'''
# INITIAL_LIST_AMOUNTS_V1: use explicit list response values only.
_INITIAL_AMOUNT_FIELDS = {
    "기초금액": ("bssamt", "bsisAmount", "기초금액"),
    "순공사원가": ("bssAmtPurcnstcst", "bssamtPurcnstcst",
                 "bssamtPureCnstwkCost", "purcnstcst", "pureCnstwkCost",
                 "순공사원가", "기초금액중순공사원가"),
    "A값": ("AValue", "aValue", "avalue", "aAmt", "A값"),
}


def _initial_amount_integer(value):
    # Do not infer an amount from arbitrary digits, estimates, budgets or ranges.
    import re
    if isinstance(value, bool) or value is None:
        return None
    text = str(value).strip()
    if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.0+)?(?:\s*원)?", text):
        return None
    return int(text.replace(",", "").replace("원", "").strip().split(".")[0])


def _initial_amount_values(raw):
    if not isinstance(raw, dict):
        return {}
    result = {}
    for label, aliases in _INITIAL_AMOUNT_FIELDS.items():
        vals = set()
        for key in aliases:
            amount = _initial_amount_integer(raw.get(key))
            if amount is not None and (amount > 0 or (label == "A값" and amount == 0)):
                vals.add(amount)
        # Ambiguous aliases require manual confirmation, not a guessed value.
        if len(vals) == 1:
            result[label] = vals.pop()
    return result


def _initial_amount_detail(row, is_goods, lower_rate):
    raw = row.get("원문", {})
    values = _initial_amount_values(raw)
    labels = ("기초금액",) if is_goods else ("기초금액", "순공사원가", "A값")
    lines = [
        "%s : %s" % (label, ("%s원" % format(values[label], ","))
                      if label in values else "수동 확인(하단 상세URL)")
        for label in labels
    ]
    if is_goods:
        lines.append("낙찰하한율 : %s" % lower_rate)
    return "\n".join(lines)


def _merge_initial_list_amounts(winner, other):
    # Only called inside the existing exact notice/round merge. Distinguish
    # goods from construction and reject contradictory values within a source.
    if ((winner.get("_source_api") == "ThngPPSSrch6202")
            != (other.get("_source_api") == "ThngPPSSrch6202")):
        return
    have = _initial_amount_values(winner)
    fallback = _initial_amount_values(other)
    for label, amount in fallback.items():
        if label in have:
            continue
        aliases = _INITIAL_AMOUNT_FIELDS[label]
        existing = [_initial_amount_integer(winner.get(key)) for key in aliases]
        if any(v is not None and (v > 0 or label == "A값") for v in existing):
            continue
        winner[aliases[0]] = amount


'''

def patch_source(source):
    if MARKER in source:
        if source.count(MARKER) != 1:
            raise ValueError("ambiguous marker")
        return source
    def once(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError("unexpected source layout: " + old.splitlines()[0][:55])
        source = source.replace(old, new, 1)
    once("def normalize_row(raw):", HELPERS + "def normalize_row(raw):")
    # Install just before the existing return of normalize_row.
    left = source.index("def normalize_row(raw):")
    right = source.index("def merge_raw_rows(",left)
    fragment = source[left:right]
    if fragment.count("    return row") != 1:
        raise ValueError("unexpected normalization return")
    fragment = fragment.replace("    return row", 
        "    initial_amounts = _initial_amount_values(raw)\n"
        "    row['기초금액'] = initial_amounts.get('기초금액', 0)\n"
        "    if row['업무구분'] != '물품':\n"
        "        for label in ('순공사원가', 'A값'):\n"
        "            if label in initial_amounts:\n"
        "                row[label] = initial_amounts[label]\n"
        "    return row",1)
    source = source[:left] + fragment + source[right:]
    once("                best[key] = winner", 
         "                _merge_initial_list_amounts(winner, other)\n                best[key] = winner")
    start = source.index("    # MANUAL_AMOUNTS_V1: explicit manual status;")
    end = source.index("    # __GCAL_ESTIMATED_PRICE_FIX_V1__", start)
    source = source[:start] + (
        "    # Keep only actual list values; no amount-only endpoint or document read.\n"
        "    detail_lines = _initial_amount_detail(row, is_goods, lower_rate)\n\n"
    ) + source[end:]
    once('    log("[BASIS_AMOUNT][MANUAL] amount-only queries disabled; use calendar detail URL")',
         '    log("[BASIS_AMOUNT][MANUAL] amount-only queries disabled; use initial list values or calendar detail URL")\n'
         '    log("[BASIS_AMOUNT][INITIAL_LIST] basis=%d pure=%d a=%d" % tuple(\n'
         '        sum(label in _initial_amount_values(r.get("원문", {})) for r in rows)\n'
         '        for label in ("기초금액", "순공사원가", "A값")))')
    return source

def check(condition, name):
    if not condition:
        raise AssertionError(name)

def tests(source):
    tree = ast.parse(source)
    nodes = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in {
            "_initial_amount_integer", "_initial_amount_values", "_initial_amount_detail",
            "_merge_initial_list_amounts", "merge_raw_rows"
        }:
            nodes.append(node)
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id=="_INITIAL_AMOUNT_FIELDS" for t in node.targets):
            nodes.append(node)
    env = {"norm": lambda x: str(x or ""), "_n_data_call_bid_key": lambda r:(r.get("bidNtceNo"), r.get("bidNtceOrd"))}
    module = ast.Module(body=nodes, type_ignores=[])
    exec(compile(module,"<initial-list-tests>","exec"),env)
    values=env["_initial_amount_values"]; display=env["_initial_amount_detail"]; merge=env["merge_raw_rows"]
    raw=dict(bssamt="1,000",bssAmtPurcnstcst=900,AValue="0")
    check(values(raw)=={"기초금액":1000,"순공사원가":900,"A값":0},"provided values")
    text=display({"원문":raw},False,"")
    check("1,000원" in text and "900원" in text and "A값 : 0원" in text,"calendar supplied values")
    text=display({"원문":{"bdgtAmt":1000,"presmptPrce":2000}},False,"")
    check(text.count("수동 확인(하단 상세URL)")==3,"no budget/estimate substitution")
    check(values(dict(bssamt="10~20",aAmt=True,purcnstcst=0))=={},"malformed placeholders")
    check(values(dict(bssamt=100,bsisAmount=200))=={},"ambiguous aliases")
    check(display({"원문":raw},True,"미확인").count("순공사원가")==0,"goods only basis")
    ident=dict(bidNtceNo="SYNTHETIC",bidNtceOrd="000")
    p=dict(ident,bssamt=1000,AValue=5,_source_api="PPSSrch")
    c=dict(ident,mainCnsttyNm="test",_source_api="Cnstwk",bssAmtPurcnstcst=900)
    check(values(merge([p],[c])[0])=={"기초금액":1000,"순공사원가":900,"A값":5},"same round initial merge")
    c2=dict(c,bidNtceOrd="001")
    check(len(merge([p],[c2]))==2,"different round not merged")
    normalize=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="normalize_row")
    check(any(isinstance(x,ast.Call) and isinstance(x.func,ast.Name) and x.func.id=="_initial_amount_values" for x in ast.walk(normalize)),"normalizer wired")
    check("manual_amounts=True" in source and "[BASIS_AMOUNT][MANUAL]" in source,"refresh disabled")
    print("INITIAL_AMOUNTS_MOCK_OK: known values, explicit A=0, empty/ambiguous, goods, same-round merge, no extra API")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("collector",type=Path)
    parser.add_argument("--apply",action="store_true")
    args=parser.parse_args()
    target=args.collector.resolve()/"main_send.py"
    original=target.read_bytes()
    source=patch_source(original.decode("utf-8"))
    updated=source.encode("utf-8")
    compile(source,target.name,"exec")
    tests(source)
    if not args.apply:
        print("TEST_ONLY_OK")
        return
    if original==updated:
        print("ALREADY_APPLIED")
        return
    if target.read_bytes()!=original:
        raise RuntimeError("source changed during testing")
    stamp=datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup=target.with_name(target.name+".bak_initial_list_amounts_"+stamp)
    shutil.copy2(str(target),str(backup));backup.chmod(0o600)
    fd,temp=tempfile.mkstemp(prefix=".main_send_",dir=str(target.parent))
    try:
        with os.fdopen(fd,"wb") as out:
            out.write(updated);out.flush();os.fsync(out.fileno())
        os.chmod(temp,target.stat().st_mode & 0o777)
        os.replace(temp,str(target))
    finally:
        if os.path.exists(temp):os.unlink(temp)
    print("APPLY_OK: main_send.py only, private backup retained")
if __name__=="__main__":
    main()
