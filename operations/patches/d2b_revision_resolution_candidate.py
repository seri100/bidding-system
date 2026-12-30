"""Isolated, read-only status classifier for revision/cancellation ties.

Candidate only, not a collector or notification selector. Inputs must be
normalized from verified native source rows by the caller; a public suffix is
not a native revision. Validate source completeness, identity, timestamps and
SHA-256 upstream. This function verifies shape, not the truth of evidence.
Never use its result alone to send, cancel or modify a calendar entry. It
intentionally does not choose a payload row or merge other notice fields.
Run `python d2b_revision_resolution_candidate.py` for fabricated tests.
"""
from dataclasses import dataclass
from datetime import datetime
import hashlib
from itertools import permutations
import re
import unittest


@dataclass(frozen=True)
class Row:
    group: str
    decision_id: str
    native_revision: int | None
    public_suffix: str | None
    observed_status: str  # ACTIVE or CANCELLED; other values are unconfirmed
    cancellation_flag: bool | None
    source_updated_at: str | None  # authoritative timestamp, not collection time
    row_sha256: str  # digest of source row supplied and verified by caller


@dataclass(frozen=True)
class Finding:
    status: str  # ACTIVE_OBSERVED, CANCELLED_OBSERVED, or HOLD
    reason: str
    native_revision: int | None
    evidence: tuple[str, ...]
    authorizes_writes: bool = False


def classify(rows: list[Row]) -> Finding:
    """Classify one complete source grouping, independent of row order.

    HOLD on mixed groups/ambiguous decision identity or absent native revision.
    Keep every row digest (including duplicates) as evidence. A known newer
    native revision ranks before a lower revision. Within one revision a known
    newer cancellation may resolve a status conflict; an equal timestamp needs
    an explicit cancellation flag. Never select by input order or a public
    suffix. A newer active row within the same revision after a cancellation
    is unresolved without further lifecycle evidence. No writes are authorized.
    """
    evidence = tuple(sorted(r.row_sha256 for r in rows if isinstance(r, Row) and
                            isinstance(r.row_sha256, str)))

    def hold(reason: str) -> Finding:
        return Finding('HOLD', reason, None, evidence)

    if not rows or any(not isinstance(r, Row) for r in rows):
        return hold('missing_or_invalid_rows')
    if any(not isinstance(r.group, str) or not r.group.strip() or
           not isinstance(r.decision_id, str) or not r.decision_id.strip() or
           not isinstance(r.row_sha256, str) or
           re.fullmatch(r'[0-9a-f]{64}', r.row_sha256) is None for r in rows):
        return hold('unverified_identity_or_digest')
    if len({r.group for r in rows}) != 1 or len({r.decision_id for r in rows}) != 1:
        return hold('conflicting_identity')
    if any(type(r.native_revision) is not int or r.native_revision < 0 for r in rows):
        return hold('unknown_native_revision')
    if any(r.observed_status not in ('ACTIVE', 'CANCELLED') or
           (r.cancellation_flag is not None and type(r.cancellation_flag) is not bool)
           for r in rows):
        return hold('unknown_status')
    if any(r.cancellation_flag is not None and
           r.cancellation_flag != (r.observed_status == 'CANCELLED') for r in rows):
        return hold('contradictory_cancellation_signal')
    timestamps = []
    for r in rows:
        if r.source_updated_at is None:
            timestamps.append(None)
            continue
        try:
            if not isinstance(r.source_updated_at, str):
                raise ValueError('wrong type')
            t = datetime.fromisoformat(r.source_updated_at.replace('Z', '+00:00'))
            if t.tzinfo is None or t.utcoffset() is None:
                raise ValueError('no offset')
        except (ValueError, TypeError, OverflowError):
            return hold('invalid_source_timestamp')
        timestamps.append(t)

    # A row digest may repeat for identical evidence; not for conflicting facts.
    normalized = {}
    for r, timestamp in zip(rows, timestamps):
        facts = (r.group, r.decision_id, r.native_revision, r.public_suffix,
                 r.observed_status, r.cancellation_flag, timestamp)
        if r.row_sha256 in normalized and normalized[r.row_sha256] != facts:
            return hold('digest_facts_conflict')
        normalized[r.row_sha256] = facts

    latest = max(r.native_revision for r in rows)
    ranked = [(r, t) for r, t in zip(rows, timestamps) if r.native_revision == latest]
    statuses = {r.observed_status for r, _ in ranked}
    if len(statuses) == 1:
        return Finding(next(iter(statuses)) + '_OBSERVED', 'native_revision_consensus',
                       latest, evidence)
    if any(t is None for _, t in ranked):
        return hold('same_revision_order_unconfirmed')
    newest = max(t for _, t in ranked)
    tied = [r for r, t in ranked if t == newest]
    latest_states = {r.observed_status for r in tied}
    if latest_states == {'CANCELLED'}:
        return Finding('CANCELLED_OBSERVED', 'newer_source_cancellation', latest, evidence)
    if latest_states == {'ACTIVE', 'CANCELLED'} and any(
        r.observed_status == 'CANCELLED' and r.cancellation_flag is True for r in tied
    ):
        return Finding('CANCELLED_OBSERVED', 'explicit_cancellation_at_same_rank',
                       latest, evidence)
    return hold('same_revision_conflicting_lifecycle')


class SyntheticTests(unittest.TestCase):
    def row(self, label='a', **change):
        fields = dict(group='synthetic-group', decision_id='synthetic-decision',
                      native_revision=1, public_suffix='01', observed_status='ACTIVE',
                      cancellation_flag=None, source_updated_at='2030-01-01T01:00:00+09:00',
                      row_sha256=hashlib.sha256(label.encode()).hexdigest())
        fields.update(change)
        return Row(**fields)

    def check_pair(self, a, b, expected, reason=None):
        result = classify([a, b])
        self.assertEqual(result, classify([b, a]))
        self.assertEqual(result.status, expected)
        self.assertFalse(result.authorizes_writes)
        self.assertEqual(result.evidence, tuple(sorted([a.row_sha256, b.row_sha256])))
        if reason:
            self.assertEqual(result.reason, reason)

    def test_higher_native_revision_same_public_suffix(self):
        self.check_pair(self.row(), self.row('b', native_revision=2, observed_status='CANCELLED'),
                        'CANCELLED_OBSERVED')

    def test_explicit_cancel_at_equal_rank(self):
        self.check_pair(self.row(), self.row('b', observed_status='CANCELLED', cancellation_flag=True),
                        'CANCELLED_OBSERVED')

    def test_newer_cancel(self):
        self.check_pair(self.row(), self.row('b', observed_status='CANCELLED',
                        source_updated_at='2030-01-01T01:01:00+09:00'), 'CANCELLED_OBSERVED')

    def test_equal_rank_text_only(self):
        self.check_pair(self.row(), self.row('b', observed_status='CANCELLED'), 'HOLD')

    def test_missing_timestamps(self):
        self.check_pair(self.row(source_updated_at=None), self.row('b', observed_status='CANCELLED',
                        source_updated_at=None), 'HOLD')

    def test_distinct_decisions(self):
        self.check_pair(self.row(), self.row('b', decision_id='other'), 'HOLD')

    def test_unknown_revision_no_public_suffix_fallback(self):
        self.check_pair(self.row(), self.row('b', native_revision=None, public_suffix='99'), 'HOLD')

    def test_different_group(self):
        self.check_pair(self.row(), self.row('b', group='other'), 'HOLD')

    def test_newer_active_same_revision(self):
        self.check_pair(self.row(source_updated_at='2030-01-01T01:01:00+09:00'),
                        self.row('b', observed_status='CANCELLED', cancellation_flag=True), 'HOLD')

    def test_conflicting_state_flag(self):
        self.check_pair(self.row(), self.row('b', observed_status='CANCELLED', cancellation_flag=False),
                        'HOLD')

    def test_unknown_status(self):
        self.check_pair(self.row(), self.row('b', observed_status='UNKNOWN'), 'HOLD')

    def test_naive_timestamp(self):
        self.check_pair(self.row(), self.row('b', source_updated_at='2030-01-01T01:00:00'), 'HOLD')

    def test_invalid_timestamp(self):
        self.check_pair(self.row(), self.row('b', source_updated_at='not-a-time'), 'HOLD')

    def test_digest_conflict(self):
        self.check_pair(self.row(), self.row(observed_status='CANCELLED', cancellation_flag=True), 'HOLD')

    def test_exact_duplicate_consensus(self):
        self.check_pair(self.row(), self.row(), 'ACTIVE_OBSERVED')

    def test_same_instant_different_offsets(self):
        self.check_pair(self.row(), self.row('b', observed_status='CANCELLED',
                        source_updated_at='2029-12-31T16:00:00Z'), 'HOLD')

    def test_missing_identity(self):
        self.check_pair(self.row(), self.row('b', decision_id=''), 'HOLD')

    def test_invalid_digest(self):
        self.check_pair(self.row(), self.row('b', row_sha256='bad'), 'HOLD')

    def test_three_row_permutations(self):
        rows = [self.row(), self.row('b', native_revision=2),
                self.row('c', native_revision=2, observed_status='CANCELLED',
                         cancellation_flag=True)]
        results = [classify(list(order)) for order in permutations(rows)]
        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(results[0].status, 'CANCELLED_OBSERVED')
        self.assertFalse(results[0].authorizes_writes)

    def test_empty_rows(self):
        result = classify([])
        self.assertEqual(result.status, 'HOLD')
        self.assertFalse(result.authorizes_writes)


if __name__ == '__main__':
    unittest.main(verbosity=2)
