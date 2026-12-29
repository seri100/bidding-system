# Price submission stage provenance regression (offline)

Scope: isolated archived K-water parser, not a live production diagnosis. No collector, network, history database, calendar or messaging API was invoked. The existing separate application vs bid-deadline change remains necessary; this is an additional detail-stage provenance check.

## Reproduction

Extract only the archive's pure date/text helpers, detail labels, detail parser and row normalization into a test namespace. Feed a fake page returning synthetic stage text and no DOM pairs. Use distinct notice-publication, optional application, price-submission and price-draw dates. Do not import the collector entry point. In a separate normalized-row test pass the synthetic raw input directly.

| Synthetic case | Archive result | Required behavior |
| --- | --- | --- |
| Exact price-submission stage, no application | Correct price start/end | Accept proven price-stage pair |
| Exact price-submission stage, with application | Correct price start/end | Keep application separate |
| Space in price-submission label | Price start absent; deadline becomes first date of generic table text | Normalize label whitespace; accept only proven pair |
| Price stage absent | Generic table text becomes first date as bid deadline | Unknown; never substitute notice or draw dates |
| Reversed price interval | Both timestamps accepted | Hold |
| Two conflicting price intervals | First pair silently selected | Hold |
| Generic notice start/end labels only | Notice interval accepted as price interval | Unknown |
| List contains application only | Price deadline empty, application field discarded | Preserve application independently; price deadline unknown |
| Normalization with valid-looking stale notice deadline and correct price-stage source text | Stale deadline retained | Reconcile source roles; do not treat syntactic date validity as provenance |

This is an archive regression, not confirmation that the currently deployed collector has the same behavior. The exact-price-stage cases passed, including the optional application absence. Generic date validity/fallback, first-match selection, and normalization without source-role checks explain the remaining failures.

## Isolated correction candidate

The collector should obtain structured official stage rows, then resolve price start/end by a single distinct, validated price-submission interval. The following pure helper is a design candidate tested independently (12 cases below); not installed or integrated. Generic date fields, list deadlines, and report timestamps cannot establish price-stage provenance.

```python
from datetime import datetime
import re

def stage_key(value):
    return re.sub(r"\s+", "", str(value or ""))

def strict_timestamp(value):
    text = str(value or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}(?::\d{2})?", text):
        raise ValueError("invalid timestamp")
    return datetime.strptime(text, "%Y-%m-%d %H:%M:%S" if len(text)==19 else "%Y-%m-%d %H:%M")

def select_price_stage(rows):
    # Use only structured stage rows, never arbitrary text or list deadline.
    values = set()
    for kind, label, start, end in rows:
        if stage_key(kind) != "가격입찰" or stage_key(label) != "가격입찰서제출":
            continue
        try:
            pair = strict_timestamp(start), strict_timestamp(end)
        except ValueError:
            return None, "invalid_price_timestamp"
        if pair[0] >= pair[1]:
            return None, "invalid_price_interval"
        values.add(pair)
    if not values:
        return None, "missing_price_stage"
    if len(values) != 1:
        return None, "conflicting_price_stages"
    return next(iter(values)), "verified_price_stage"
```

## Candidate regression checks

```python
n=("입찰공고","입찰공고","2030-01-01 09:00","2030-01-20 17:00")
a=("참가신청","참가신청서제출","2030-01-01 09:00","2030-01-04 17:00")
p=("가격입찰","가격입찰서제출","2030-01-01 09:00","2030-01-05 10:00")
d=("예가추첨","예가추첨","2030-01-05 11:10","2030-01-05 11:30")
ok = (datetime(2030,1,1,9),datetime(2030,1,5,10))
cases=[
([n,p,d],(ok,"verified_price_stage")),
([n,a,p,d],(ok,"verified_price_stage")),
([n,("가격 입찰","가격입찰서 제출",*p[2:]),d],(ok,"verified_price_stage")),
([n,a,d],(None,"missing_price_stage")),
([n,d],(None,"missing_price_stage")),
([n,(*p[:2],p[3],p[2])],(None,"invalid_price_interval")),
([n,p,(*p[:3],"2030-01-06 10:00")],(None,"conflicting_price_stages")),
([n,p,p,d],(ok,"verified_price_stage")),
([n,p,(*p[:3],"2030-01-05 10:00 2030-01-20 17:00")],(None,"invalid_price_timestamp")),
([n,(*p[:2],"2030-02-31 09:00",p[3])],(None,"invalid_price_timestamp")),
([n,(*p[:2],p[2],"")],(None,"invalid_price_timestamp")),
([n,("예가추첨",p[1],*p[2:]),d],(None,"missing_price_stage")),
]
for i,(inp,expected) in enumerate(cases,1):
    actual=select_price_stage(inp)
    assert actual==expected,(i,actual,expected)
print(f"{len(cases)}/{len(cases)} candidate checks passed")

```

Result: 12/12 passed in isolation. The helper is intentionally strict, assumes four structured cells per stage row, and does not attempt to parse the entire DOM or infer application absence. A missing or malformed price row must not override the fail-closed result with generic fallback. Preserve explicit application and notice dates separately, with source field/role evidence. For multiple legitimate price stages, use the official round identity rather than discarding or choosing the first row.

## Integration and rollback

1. Verify current deployed parser against archive. Reuse the existing read-only deadline separation and avoid another collector or scheduler.
2. Back up actual code and configuration before changes. Capture official stage evidence and compare exact stage labels, optional application, revision, and date pairs. Apply only after verifying the collector's actual structured row shape; if a format is unverified, keep the result unknown.
3. Add strict provenance/interval/conflict validation at ingestion and ensure normalization, handoff, and later filtering preserve the distinction (including a stale but syntactically valid deadline). Validate no new write or send in NO_SEND and no automatic historical resend.
4. Test actual new, changed, canceled, missing and conflicting stages with independent comparison; inspect the original report, handoff and NAS hash, as well as calendar/ledger linkage. Do not mark operational readiness on synthetic tests.
5. If the change fails, restore the verified backup while withholding ambiguous writes; preserve evidence. No production change or rollback was performed by this offline check.
