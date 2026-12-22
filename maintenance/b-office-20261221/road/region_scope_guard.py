"""Fail-closed helper for Road notices with mandatory regional joint contracting.

This module contains no credentials, endpoints, recipient data, or transport code.
It mirrors the reviewed classification guard used by the NO_SEND collector.
"""
from __future__ import annotations

import re
from typing import Match


SECTION = r"(?ms)^\s*\d+\.\s*{title}[^\n]*\n(.*?)(?=^\s*\d+\.\s|\Z)"


def _section(text: str, title: str, marker: str = "") -> Match[str] | None:
    matches = list(re.finditer(SECTION.format(title=title), text))
    if marker:
        return next(
            (match for match in matches if re.search(marker, match.group(0))),
            None,
        )
    return matches[-1] if matches else None


def classify_electrical_regional_joint(text: str) -> dict[str, object] | None:
    """Return a nationwide-main-bidder decision only when every guard is met."""
    qualification = _section(text, "입찰참가자격")
    joint = _section(text, r"공동계약에\s*관한\s*사항", r"지역의무\s*공동도급")
    if not qualification or not joint:
        return None

    q = re.sub(r"\s+", "", qualification.group(1))
    raw_joint = joint.group(0)
    j = re.sub(r"\s+", "", raw_joint)
    region_match = re.search(
        r"공사현장\s*관할지역(?:\s*\(([^)]+)\)|은\s*([^\n.]+?)(?:이며|이고|로서))",
        raw_joint,
    )
    member_match = re.search(r"대표사\s*포함\s*([0-9]+)개사\s*이내", raw_joint)
    region = (
        (region_match.group(1) or region_match.group(2)).strip()
        if region_match else ""
    )
    members = int(member_match.group(1)) if member_match else 0

    reviewed = (
        "전기공사업등록업체" in q
        and "일반경쟁" in re.sub(r"\s+", "", text)
        and not re.search(r"본점|사업장|주된영업소|소재|지역제한|지역요건|실적", q)
        and "공동이행방식" in j
        and "지역의무공동도급" in j
        and "단독입찰이가능" in j
        and "지역업체의합산시공비율이30%이상" in j
        and (
            "구성원별계약참여최소지분율은10%이상" in j
            or "구성원별10%이상" in j
        )
        and "최소지분율50%이상" in j
        and bool(region)
        and members in (2, 3)
    )
    if not reviewed:
        return None
    return {
        "participation_scope": "NATIONWIDE",
        "participation_region": "전국",
        "joint_method": "공동이행방식(지역의무공동도급)",
        "joint_region": region,
        "joint_rate": "30% 이상",
        "joint_member_min_rate": "10% 이상",
        "joint_leader_min_rate": "50% 이상",
        "joint_max_members": members,
    }
