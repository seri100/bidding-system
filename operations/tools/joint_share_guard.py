"""Conservative extraction of explicitly labelled minimum consortium shares.

Prototype for offline comparison only. It does not determine applicability,
interpret unsegmented documents, validate source evidence, or authorize sends.
Supply separately delimited clauses from a verified source; unknown values stay
unknown. The caller must keep the original evidence and all readiness gates.
"""
from dataclasses import dataclass
from decimal import Decimal
import re
import unicodedata
from typing import Iterable, Optional


@dataclass(frozen=True)
class Share:
    status: str
    percent: Optional[Decimal] = None
    reason: str = ""


# Only explicit labels; deliberately no "regional company ... first percent"
# fall-back. Full matching rejects negated/conditional/trailing prose.
_NUMBER = r"(?P<value>[0-9]+(?:\.[0-9]+)?)\s*%\s*이상"
_END = r"(?:\s*(?:이어야\s*(?:한다|합니다|함)|이여야\s*(?:한다|합니다)|임))?\s*[.。;]?"
_REGION = re.compile(r"지역\s*업체(?:의)?\s*(?:합산\s*)?(?:계약\s*참여\s*)?(?:최소\s*)?지분\s*율(?:은|이)?\s*" + _NUMBER + _END)
_MEMBER = re.compile(r"구성원\s*별(?:\s*계약\s*참여)?\s*(?:최소\s*)?지분\s*율(?:은|이)?\s*" + _NUMBER + _END)
_LABELS = {
    "regional_share": (re.compile(r"지역\s*업체"), _REGION),
    "member_minimum_share": (re.compile(r"구성원\s*별"), _MEMBER),
}
_PREFIX = re.compile(r"^\s*(?:(?:\d+\.)+\d*\s+|[○●·-]\s*)")


def parse_explicit_minimum_shares(clauses: Iterable[str]) -> dict[str, Share]:
    """Return candidates only for unambiguous complete positive clauses.

    The caller must split into source clauses, not arbitrary lines. Passing a
    single string is rejected; callers must consciously delimit the clauses.
    Any unhandled clause that mentions a field prevents a positive result.
    Candidate status is not proof of official or operational correctness.
    """
    if isinstance(clauses, str):
        raise TypeError("Pass an iterable of separately delimited clauses")
    values = {name: set() for name in _LABELS}
    unresolved = {name: False for name in _LABELS}
    invalid = {name: False for name in _LABELS}
    for raw in clauses:
        if not isinstance(raw, str):
            raise TypeError("Each clause must be text")
        clause = unicodedata.normalize("NFKC", raw).strip()
        clause = _PREFIX.sub("", clause, count=1)
        for name, (label, pattern) in _LABELS.items():
            if not label.search(clause):
                continue
            match = pattern.fullmatch(clause)
            if match is None:
                unresolved[name] = True
                continue
            value = Decimal(match.group("value"))
            if not Decimal(0) <= value <= Decimal(100):
                invalid[name] = True
                continue
            values[name].add(value)
    result = {}
    for name in _LABELS:
        if invalid[name]:
            result[name] = Share("INVALID", reason="percentage out of range")
        elif len(values[name]) > 1:
            result[name] = Share("CONFLICT", reason="distinct explicit minima")
        elif unresolved[name]:
            result[name] = Share("UNKNOWN", reason="unhandled or ambiguous clause")
        elif len(values[name]) == 1:
            result[name] = Share("CANDIDATE", percent=next(iter(values[name])))
        else:
            result[name] = Share("UNKNOWN", reason="explicit minimum absent")
    return result
