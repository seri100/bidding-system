"""Pure NO_SEND evidence binding for water-procurement handoff reviews.

This candidate performs no file IO, HTTP, calendar, dispatch or state writes.
Its successful result means the two stored evidence documents agree, not
that official evidence or a migration has passed. Do not substitute a
missing revision with "000", or attach this result to production keys.
"""
import hashlib
import json
import re
from pathlib import PurePosixPath

_MAX_BYTES = 32 * 1024 * 1024
_Q_REQUIRED = frozenset((
    "추정가격", "기초금액", "순공사원가", "A값", "공식차수",
    "차수확인상태", "직접참가지역제한", "공동도급지역", "공동도급비율",
    "공동수급방식", "공동수급여부", "지역업체단독참가예외",
    "비지역업체단독참가불가", "지역대표사의무비율초과요건",
    "시공능력평가액최소", "여성기업확인서필수", "면허요건",
    "참가자격원문", "공동계약원문", "production_send_allowed",
))
_HANDOFF_FIELDS = (
    ("estimated_price", "추정가격"), ("base_amount", "기초금액"),
    ("pure_cost", "순공사원가"), ("a_value", "A값"),
    ("direct_region", "직접참가지역제한"), ("joint_region", "공동도급지역"),
    ("joint_rate", "공동도급비율"), ("official_revision", "공식차수"),
)
_TARGET_FIELDS = (
    ("추정가격", "추정가격"), ("기초금액", "기초금액"),
    ("순공사원가", "순공사원가"), ("A값", "A값"),
    ("직접참가지역제한", "직접참가지역제한"), ("공동도급지역", "공동도급지역"),
    ("공동도급비율", "공동도급비율"), ("차수", "공식차수"),
    ("면허요건", "면허요건"), ("공동수급방식", "공동수급방식"),
    ("공동수급여부", "공동수급여부"),
)

def _require(ok, reason):
    if not ok:
        raise ValueError(reason)

def _sha(data):
    return hashlib.sha256(data).hexdigest()

def _canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")

def _unique(pairs):
    result = {}
    for key, val in pairs:
        _require(key not in result, "DUPLICATE_JSON_KEY")
        result[key] = val
    return result

def _bad_constant(_):
    raise ValueError("NONFINITE_JSON_VALUE")

def _decode(data):
    _require(type(data) is bytes and 0 < len(data) <= _MAX_BYTES, "INVALID_INPUT_SIZE")
    obj = json.loads(data.decode("utf-8"), object_pairs_hook=_unique,
                     parse_constant=_bad_constant)
    _require(isinstance(obj, dict), "INVALID_ENVELOPE")
    return obj

def _shadow(obj):
    _require(isinstance(obj, dict) and obj.get("production_send_allowed") is False,
             "SHADOW_FLAG_REQUIRED")

def _index(rows, key):
    _require(isinstance(rows, list), "INVALID_RECORD_LIST")
    result = {}
    for row in rows:
        _shadow(row)
        bid = row.get(key)
        _require(isinstance(bid, str) and re.fullmatch(r"B[0-9]{10}", bid) is not None,
                 "INVALID_NOTICE_ID")
        _require(bid not in result, "DUPLICATE_NOTICE_ID")
        result[bid] = row
    return result

def _same_fields(a, b, pairs):
    for left, right in pairs:
        _require(left in a and right in b, "MISSING_BOUND_FIELD")
        _require(_canonical(a[left]) == _canonical(b[right]), "BOUND_FIELD_MISMATCH")

def audit(report_bytes, handoff_bytes, report_name):
    """Bind exact bytes and schema; never normalize, generate dispatch keys or approve."""
    _require(isinstance(report_name, str) and
             re.fullmatch(r"WATER_B_NO_SEND_[A-Za-z0-9_-]+\.json", report_name),
             "INVALID_REPORT_NAME")
    report, handoff = _decode(report_bytes), _decode(handoff_bytes)
    _shadow(report)
    _shadow(handoff)
    _require(report.get("agency") == "water" and report.get("mode") == "NO_SEND"
             and type(report.get("schema_version")) is int and report["schema_version"] == 3,
             "UNSUPPORTED_REPORT")
    _require(handoff.get("schema") == "KWATER_A_HANDOFF_SHADOW_V1"
             and handoff.get("mode") == "SHADOW_NO_SEND", "UNSUPPORTED_HANDOFF")
    ref = handoff.get("b_source")
    _require(isinstance(ref, str) and PurePosixPath(ref).name == report_name,
             "REPORT_NAME_MISMATCH")
    digest = _sha(report_bytes)
    _require(handoff.get("b_source_sha256") == digest, "REPORT_HASH_MISMATCH")
    _require(handoff.get("review_complete") is True and
             handoff.get("pending_candidates") == [] and handoff.get("review_errors") == [],
             "INCOMPLETE_HANDOFF")
    listing, documents = report.get("source_list_proof"), report.get("official_document_review")
    _shadow(listing)
    _shadow(documents)
    _require(listing.get("source_complete") is True, "INCOMPLETE_LIST_PROOF")
    _require(documents.get("all_candidates_reviewed") is True and
             documents.get("errors") == [] and documents.get("pending_candidates") == [],
             "INCOMPLETE_DOCUMENT_REVIEW")
    _require(_canonical(documents.get("verified_targets")) ==
             _canonical(report.get("verified_targets")), "TARGET_SET_MISMATCH")
    targets = _index(report.get("verified_targets"), "공고번호")
    records = _index(handoff.get("records"), "bid")
    _require(set(targets) == set(records), "NOTICE_SET_MISMATCH")
    bound = []
    for bid in sorted(targets):
        target, record = targets[bid], records[bid]
        q1, q2 = target.get("공식참가조건"), record.get("qualification")
        _shadow(q1)
        _shadow(q2)
        _require(_Q_REQUIRED.issubset(q1) and _Q_REQUIRED.issubset(q2),
                 "QUALIFICATION_FIELD_MISSING")
        _require(_canonical(q1) == _canonical(q2), "QUALIFICATION_MISMATCH")
        _require(isinstance(q1["참가자격원문"], str) and q1["참가자격원문"].strip()
                 and isinstance(q1["공동계약원문"], str) and q1["공동계약원문"].strip(),
                 "QUALIFICATION_SOURCE_MISSING")
        _same_fields(record, q2, _HANDOFF_FIELDS)
        _same_fields(target, q1, _TARGET_FIELDS)
        _require("차수확인상태" in target, "REVISION_STATUS_MISSING")
        rev = q1["공식차수"]
        _require(rev is None or isinstance(rev, str), "INVALID_REVISION_TYPE")
        count = record.get("candidate_recipient_count")
        _require(type(count) is int and count >= 0, "INVALID_CANDIDATE_COUNT")
        # No independent official revision or qualification verification in this function.
        # Preserve None and strings exactly, including explicit "000"; NEVER create a key.
        bound.append({
            "bid": bid, "official_revision_observed": rev,
            "target_revision_status": target["차수확인상태"],
            "qualification_revision_status": q1["차수확인상태"],
            "qualification_sha256": _sha(_canonical(q1)),
            "qualification_field_count": len(q1),
            "candidate_recipient_count": count,
            "dispatch_key": None, "production_send_allowed": False,
            "blockers": ["OFFICIAL_REVISION_EVIDENCE_REQUIRED",
                         "REGIONAL_QUALIFICATION_EVIDENCE_REQUIRED",
                         "A_POSTPROCESSOR_COMPATIBILITY_REQUIRED",
                         "HISTORY_CALENDAR_ROLLBACK_EVIDENCE_REQUIRED"],
        })
    return {
        "status": "BOUND_SHADOW_EVIDENCE_ONLY", "integrity": "UNVERIFIED",
        "report_sha256": digest, "handoff_sha256": _sha(handoff_bytes),
        "bound_record_count": len(bound), "records": bound,
        "production_ready_count": 0, "production_send_allowed": False,
        "production_state_written": False,
    }
