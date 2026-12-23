"""Reproduce the labeled-table-only title fix.

Apply to a private copy of the mail collector, review the result, run tests,
and deploy only under the existing execution lock while the service is idle.
No changes to identities, dates, raw input, correction logic or seen state.
Unrecognized or ambiguous headers keep the original parser behavior.
"""
from pathlib import Path
import argparse
import ast
import re

MARKER = "DAUM_LABELED_TABLE_TITLE_V1"
HELPER = "# DAUM_LABELED_TABLE_TITLE_V1\ndef _table_notice_title(tr, item, raw):\n    \"\"\"Return only a proven title cell, without guessing identity or deadline.\"\"\"\n    table = tr.find_parent(\"table\")\n    if table is None:\n        return None\n    header = table.find(\"tr\")\n    if header is None or header is tr:\n        return None\n    headers = header.find_all([\"th\", \"td\"], recursive=False)\n    cells = tr.find_all([\"th\", \"td\"], recursive=False)\n    if not headers or len(headers) != len(cells):\n        return None\n    if any(str(c.get(\"colspan\", \"1\")) != \"1\" or str(c.get(\"rowspan\", \"1\")) != \"1\"\n           for c in headers + cells):\n        return None\n    labels = [re.sub(r\"\\s+\", \"\", clean_text(c.get_text(\" \"))).lstrip(\"*\") for c in headers]\n    names = (\"공고명\", \"공고번호\", \"투찰마감일시\")\n    if any(labels.count(name) != 1 for name in names):\n        return None\n    title, key_cell, due_cell = (clean_text(cells[labels.index(name)].get_text(\" \")) for name in names)\n    keys = re.findall(r\"R\\d{2}BK\\d+-\\d{3}(?!\\d)\", key_cell, re.I)\n    dates = re.findall(r\"(?<!\\d)(?:20)?\\d{2}[-.]\\d{2}[-.]\\d{2}\\s+\\d{1,2}:\\d{2}(?!\\d)\", due_cell)\n    legacy_due = item.get(\"투찰마감일\")\n    if not legacy_due and len(keys) == 1:\n        # Exactly the existing builder's key-anchored deadline fallback.\n        match = re.search(re.escape(keys[0]) + r\"\\s*호\\s*(\\d{2}-\\d{2}-\\d{2}\\s+\\d{1,2}:\\d{2})\", raw)\n        if match:\n            legacy_due = match.group(1)\n    # Keep legacy identity, date and raw data unchanged: both must independently agree.\n    if (len(keys) != 1 or keys[0] != item.get(\"공고번호\")\n            or len(dates) != 1 or dates[0] != legacy_due\n            or not title or len(title) > 300):\n        return None\n    return title\n\n\n"

def apply_text(source):
    old = '        item["공고명"] = txt[:300]'
    new = '        item["공고명"] = _table_notice_title(tr, item, txt) or txt[:300]'
    anchor = "def parse_bid_items(html):"
    if MARKER in source:
        if source.count(MARKER) != 1 or source.count(new) != 1:
            raise ValueError("inconsistent installed marker")
        return source
    if source.count(old) != 1 or source.count(anchor) != 1:
        raise ValueError("unrecognized source; do not apply")
    result = source.replace(anchor, HELPER + anchor).replace(old, new)
    ast.parse(result)
    return result

def selftest():
    from bs4 import BeautifulSoup
    ns = {"re": re, "clean_text": lambda s: " ".join(s.split())}
    exec(HELPER, ns)
    fn = ns["_table_notice_title"]
    names = ["공고일자", "*공고명", "*공고번호", "*투찰마감일시"]
    title = "기계설비 시험 공사"
    key = "R26BK00000000-001"
    due = "2027-01-05 10:00"
    def check(headers, vals, item, expected):
        html = "<table><tr>" + "".join("<th>%s</th>" % v for v in headers) + "</tr><tr>" + "".join("<td>%s</td>" % v for v in vals) + "</tr></table>"
        row = BeautifulSoup(html, "html.parser").find_all("tr")[1]
        raw = " ".join(row.get_text(" ").split())
        assert fn(row, item, raw) == expected
    item = {"공고번호": key, "투찰마감일": due}
    vals = ["2026-12-24", title, key + " 호", due]
    check(names, vals, item, title)
    order = [3, 2, 1, 0]
    check([names[i] for i in order], [vals[i] for i in order], item, title)
    check(["date", "name", "id", "due"], vals, item, None)
    check(["*공고명", "*공고명", "*공고번호", "*투찰마감일시"], vals, item, None)
    check(names, vals[:2] + [key.split("-")[0], due], item, None)
    check(names, vals[:2] + [key + " R26BK00000001-002", due], item, None)
    check(names, vals[:3] + ["2027-01-05"], item, None)
    check(names, vals[:3] + ["2027-01-06 10:00"], item, None)
    check(names, vals[:3] + ["27-01-05 10:00"], {"공고번호": key}, title)
    check(names, vals[:2] + [key, "27-01-05 10:00"], {"공고번호": key}, None)
    demo = 'def parse_bid_items(html):\n        item["공고명"] = txt[:300]\n'
    patched = apply_text(demo)
    assert apply_text(patched) == patched

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    selftest()
    if args.source or args.output:
        if not args.source or not args.output or args.source.resolve() == args.output.resolve():
            parser.error("provide separate source and output files")
        with args.output.open("x", encoding="utf-8") as f:
            f.write(apply_text(args.source.read_text(encoding="utf-8")))
    print("offline tests passed")
