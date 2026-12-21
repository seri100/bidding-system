#!/usr/bin/env python3
"""Auditable D2B estimated-price reconciliation policy.

This reference contains no credentials or internal host paths.  The deployed
collector keeps the same evidence fields and remains NO_SEND until the wider
integrity gate passes.
"""

THRESHOLDS = (30_000_000, 1_000_000_000)


def reconcile_price(screen_price, notice_price, gross_values):
    """Return a canonical price only for a bounded, threshold-safe mismatch."""
    if not screen_price or not notice_price:
        return None

    same_bucket = all(
        (screen_price >= threshold) == (notice_price >= threshold)
        for threshold in THRESHOLDS
    )
    if not same_bucket:
        return None

    gross_values = sorted({int(value) for value in gross_values if value})
    minor_difference = 0 < abs(screen_price - notice_price) <= 1_000
    gross_support = any(
        abs(round(gross * 10 / 11) - screen_price) <= 1
        and abs(round(gross * 10 / 11) - notice_price) <= 1_000
        for gross in gross_values
    )
    if not (minor_difference and gross_support):
        return None

    return {
        "canonical_price": screen_price,
        "screen_price": screen_price,
        "notice_price": notice_price,
        "gross_values": gross_values,
        "reason": "official gross VAT reversal with <= 1,000 KRW display gap",
    }


def _self_test():
    accepted = reconcile_price(873_603_636, 873_603_811, [960_964_000])
    assert accepted and accepted["canonical_price"] == 873_603_636
    assert reconcile_price(873_603_636, 873_605_000, [960_964_000]) is None
    assert reconcile_price(999_999_900, 1_000_000_100, [1_100_000_000]) is None


if __name__ == "__main__":
    _self_test()
