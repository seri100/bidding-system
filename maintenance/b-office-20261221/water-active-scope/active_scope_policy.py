"""NO_SEND water validation scope policy.

Known-expired notices are retained as historical evidence but are not treated as
current send candidates. Unknown or malformed deadlines stay active (fail safe).
"""

from __future__ import annotations

from datetime import datetime
from typing import Iterable


def split_review_scope(
    notices: Iterable[dict],
    *,
    now: datetime,
    deadline_key: str = "입찰마감일시",
) -> tuple[list[dict], list[dict]]:
    active: list[dict] = []
    historical: list[dict] = []

    for notice in notices:
        raw = str(notice.get(deadline_key, "") or "").strip()
        try:
            deadline = datetime.strptime(raw, "%Y-%m-%d %H:%M")
        except (TypeError, ValueError):
            active.append(dict(notice))
            continue

        if deadline < now:
            item = dict(notice)
            item["review_status"] = "EXPIRED_BEFORE_OFFICIAL_DOCUMENT_REVIEW"
            historical.append(item)
        else:
            active.append(dict(notice))

    return active, historical


def _self_test() -> None:
    now = datetime(2026, 12, 21, 23, 0)
    notices = [
        {"공고번호": "expired", "입찰마감일시": "2026-12-17 10:00"},
        {"공고번호": "future", "입찰마감일시": "2026-12-23 10:00"},
        {"공고번호": "unknown", "입찰마감일시": ""},
        {"공고번호": "malformed", "입찰마감일시": "not-a-date"},
    ]
    active, historical = split_review_scope(notices, now=now)
    assert [x["공고번호"] for x in active] == ["future", "unknown", "malformed"]
    assert [x["공고번호"] for x in historical] == ["expired"]
    assert historical[0]["review_status"] == (
        "EXPIRED_BEFORE_OFFICIAL_DOCUMENT_REVIEW"
    )


if __name__ == "__main__":
    _self_test()
    print("PASS")
