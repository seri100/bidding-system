"""Pure, read-only candidate for a calendar metadata comparison gate.

A result is comparison-only, never production readiness. Call only after the
existing source-digest, notice/revision, ownership and time gates; the caller
must independently establish which source values are official, and positively
prove any non-applicability. No APIs, files, credentials, dispatch or writes.
"""
import re
import unicodedata
from decimal import Decimal, InvalidOperation

# Explicit aliases only; notably design/estimated amount is NOT base amount.
FIELDS = {
    "lower_rate": (("하한율", "낙찰하한율"), ("하한율", "낙찰하한율"), "percentage"),
    "local_region": (("공동도급지역",), ("공동도급지역",), "text"),
    "local_share": (("공동도급비율",), ("공동도급비율",), "percentage"),
    "joint_method": (("공동도급방식",), ("공동도급방식",), "text"),
    "member_min": (("구성원별최소지분율", "구성원최소지분율"),
                   ("구성원최소지분율", "구성원별최소지분율"), "percentage"),
    "base_amount": (("기초금액",), ("기초금액",), "amount"),
}
UNKNOWN = {"", "-", "—", "미확인", "미정", "n/a", "null", "none", "없음", "해당없음"}
LINE = re.compile(r"^[ \t]*([^:\uff1a\r\n]+)[ \t]*[:\uff1a][ \t]*(.*?)[ \t]*$")

def compact(value):
    if value is None or isinstance(value, bool):
        return ""
    if not isinstance(value, (str, int, float, Decimal)):
        return ""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(value))).lower()

def normalized(value, kind):
    v = compact(value)
    if v in UNKNOWN:
        return None
    if kind == "text":
        return v
    try:
        if kind == "percentage":
            m = re.fullmatch(r"(\d+(?:\.\d+)?)%(이상|이하|초과|미만)?", v)
            if not m:
                return None
            number = Decimal(m.group(1))
            if not (0 < number <= 100):
                return None
            # Preserve comparator: bare 30% and 30% 이상 are not silently equal.
            return (number, m.group(2) or "")
        if kind == "amount":
            m = re.fullmatch(r"(\d+|\d{1,3}(?:,\d{3})+)(원)?", v)
            if not m:
                return None
            amount = int(m.group(1).replace(",", ""))
            return amount if amount > 0 else None
    except (InvalidOperation, ValueError):
        return None
    return None

def description_values(description):
    result = {}
    if not isinstance(description, str):
        return result
    for line in description.splitlines():
        m = LINE.fullmatch(line)
        if m:
            result.setdefault(compact(m.group(1)), []).append(m.group(2))
    return result

def compare_metadata(record, description, verified_not_applicable=()):
    """Compare explicit field values without mutation or interpreting raw clauses.

    Caller-supplied verified_not_applicable is a list of field names with
    positive official evidence. Never derive it from a blank record. An
    unknown/ambiguous input or duplicate label fails closed. In particular
    a bare design amount may never establish base amount. The result contains
    field statuses only, not original bid/event values or identities.
    """
    if not isinstance(record, dict):
        record = {}
    event = description_values(description)
    applicable = set(verified_not_applicable)
    result = {}
    for field, (source_keys, event_keys, kind) in FIELDS.items():
        source = [record[k] for k in source_keys if k in record]
        observed = [v for k in event_keys for v in event.get(compact(k), [])]
        if len(observed) > 1:
            status = "AMBIGUOUS_EVENT"
        elif len(source) > 1:
            status = "AMBIGUOUS_SOURCE"
        elif field in applicable:
            # A conflicting nonblank collected source/event is not a pass.
            status = ("NOT_APPLICABLE" if
                      all(compact(v) in UNKNOWN for v in source + observed)
                      else "APPLICABILITY_CONFLICT")
        elif not source or normalized(source[0], kind) is None:
            status = "UNKNOWN_SOURCE"
        elif not observed or compact(observed[0]) in UNKNOWN:
            status = "MISSING_EVENT"
        elif normalized(observed[0], kind) is None:
            status = "INVALID_EVENT"
        elif normalized(source[0], kind) != normalized(observed[0], kind):
            status = "MISMATCH"
        else:
            status = "MATCH"
        result[field] = status
    return {"metadata_comparison_complete":
            all(status in {"MATCH", "NOT_APPLICABLE"} for status in result.values()),
            "fields": result, "production_ready": False}


# Only an explicit award-floor label plus a percentage is accepted.
_NR_RATE_LABEL = re.compile(r"낙찰\s*하한\s*(?:율|선)")
_NR_RATE_VALUE = re.compile(
    r"\s*(?::\s*|\(\s*(?:추첨\s*평균\s*예정\s*가격|예정\s*가격)\s*대비\s*)?"
    r"([+-]?\d+(?:\.\d+)?)\s*%(?![\d.])"
)

def extract_nr_lower_rate(official_text):
    """Read an explicit NR floor, not any percentage in the notice.

    Input must already be verified against the official attachment by the caller.
    Conflicting valid claims, an explicitly numeric but invalid floor, and no
    explicit numeric claim return None. No guesses or production decisions.
    """
    if not isinstance(official_text, str):
        return None
    text = unicodedata.normalize("NFKC", official_text)
    values = set()
    for label in _NR_RATE_LABEL.finditer(text):
        match = _NR_RATE_VALUE.match(text, label.end())
        if not match:
            continue
        value = Decimal(match.group(1))
        if not (0 < value <= 100):
            return None
        values.add(value)
    if len(values) != 1:
        return None
    return format(next(iter(values)).normalize(), "f") + "%"

def map_nr_verified_metadata(verified_row, official_text):
    """Map already verified fields into event keys, without writing an event.

    Design, estimate and base are different monetary concepts. Only an
    explicitly verified base field may populate the base field. The caller
    must establish notice/revision, attachment digest and row applicability.
    """
    if not isinstance(verified_row, dict):
        verified_row = {}
    mapped = {}
    for field, (source_keys, event_keys, kind) in FIELDS.items():
        entries = [verified_row[k] for k in source_keys if k in verified_row]
        if field == "lower_rate":
            rate = extract_nr_lower_rate(official_text)
            if rate is not None and (not entries or
                    (len(entries) == 1 and (compact(entries[0]) in UNKNOWN or
                    normalized(entries[0], kind) == normalized(rate, kind)))):
                mapped[event_keys[0]] = rate
        elif len(entries) == 1 and normalized(entries[0], kind) is not None:
            mapped[event_keys[0]] = entries[0]
    for key in ("설계금액", "추정가격"):
        if normalized(verified_row.get(key), "amount") is not None:
            mapped[key] = verified_row[key]
    return mapped

def selftest():
    # Synthetic values only. Do not put real notice/event data in source control.
    source = {"하한율": "87.123%", "공동도급지역": "가상지역", "공동도급비율": "42% 이상",
              "공동도급방식": "공동이행방식", "구성원별최소지분율": "11% 이상",
              "기초금액": 123456789}
    event = ("하한율 : 87.123%\n공동도급지역 : 가상지역\n공동도급비율 : 42 % 이상\n"
             "공동도급방식 : 공동이행 방식\n구성원최소지분율 : 11% 이상\n"
             "기초금액 : 123,456,789원")
    n = 0
    def check(condition):
        nonlocal n
        assert condition
        n += 1
    def status(s, e, key, na=()):
        return compare_metadata(s, e, na)["fields"][key]
    check(compare_metadata(source, event)["metadata_comparison_complete"])
    check(not compare_metadata(source, event)["production_ready"])
    check(status(source, event.replace("42 % 이상", ""), "local_share") == "MISSING_EVENT")
    check(status(source, event.replace("42 % 이상", "41% 이상"), "local_share") == "MISMATCH")
    check(status(source, event.replace("42 % 이상", "42%"), "local_share") == "MISMATCH")
    check(status(source, event + "\n공동도급비율: 42% 이상", "local_share") == "AMBIGUOUS_EVENT")
    check(status(dict(source, 낙찰하한율="87.123%"), event, "lower_rate") == "AMBIGUOUS_SOURCE")
    check(status(dict(source, 하한율=""), event, "lower_rate") == "UNKNOWN_SOURCE")
    check(status(source, event.replace("87.123%", "130%"), "lower_rate") == "INVALID_EVENT")
    check(status({"설계금액":123456789}, event, "base_amount") == "UNKNOWN_SOURCE")
    check(status({}, "", "member_min") == "UNKNOWN_SOURCE")
    check(status({}, "", "member_min", ("member_min",)) == "NOT_APPLICABLE")
    check(status(source, event, "member_min", ("member_min",)) == "APPLICABILITY_CONFLICT")
    check(status(source, event.replace("11% 이상", "42% 이상"), "member_min") == "MISMATCH")
    check(status(source, event.replace("가상지역", "다른지역"), "local_region") == "MISMATCH")
    check(status(source, event.replace("123,456,789원", "123,45,6789원"), "base_amount") == "INVALID_EVENT")
    check(status(source, event.replace("87.123%", "８７．１２３％"), "lower_rate") == "MATCH")
    check(not compare_metadata(source, "")["metadata_comparison_complete"])
    check(all(x == "MISSING_EVENT" for x in compare_metadata(source, "")["fields"].values()))
    explicit = "개찰결과 낙찰하한선(추첨평균예정가격 대비 87.123%) 미만"
    check(extract_nr_lower_rate(explicit) == "87.123%")
    check(extract_nr_lower_rate("낙찰 하한율: ８７．１２３％") == "87.123%")
    check(extract_nr_lower_rate("공동도급비율 42% 이상") is None)
    check(extract_nr_lower_rate(explicit + "\n낙찰하한율: 88.2%") is None)
    check(extract_nr_lower_rate("낙찰하한율: 101%") is None)
    check(extract_nr_lower_rate("낙찰하한율: 0%") is None)
    check(extract_nr_lower_rate(explicit + "\n낙찰하한율: -5%") is None)
    check(extract_nr_lower_rate(explicit + "\n낙찰하한율: 87.123%") == "87.123%")
    mapped = map_nr_verified_metadata(dict(source, 설계금액=999, 추정가격=888), explicit)
    check(mapped["구성원최소지분율"] == "11% 이상" and "구성원별최소지분율" not in mapped)
    check(mapped["하한율"] == "87.123%" and mapped["공동도급비율"] == "42% 이상")
    check(mapped["기초금액"] == 123456789 and mapped["설계금액"] == 999)
    check("기초금액" not in map_nr_verified_metadata({"설계금액":999}, explicit))
    check("하한율" not in map_nr_verified_metadata({"하한율":"85%"}, explicit))
    check("하한율" not in map_nr_verified_metadata({"하한율":"87.123%"}, "다른 비율 87.123%"))
    check("구성원최소지분율" not in map_nr_verified_metadata(
        {"구성원최소지분율":"11%", "구성원별최소지분율":"11%"}, explicit))
    print("synthetic checks passed:", n)

if __name__ == "__main__":
    selftest()
