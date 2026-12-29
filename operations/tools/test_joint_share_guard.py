"""Synthetic tests; no requests, credentials, data writes or dispatch."""
import unittest
from decimal import Decimal
from joint_share_guard import parse_explicit_minimum_shares as parse


class ShareTests(unittest.TestCase):
    def check(self, clauses, field, status, value=None):
        item = parse(clauses)[field]
        self.assertEqual(item.status, status)
        self.assertEqual(item.percent, None if value is None else Decimal(value))

    def test_exact_labels(self):
        clauses = ["지역업체의 지분율은 30% 이상.", "구성원별 최소지분율은 10% 이상."]
        self.check(clauses, "regional_share", "CANDIDATE", "30")
        self.check(clauses, "member_minimum_share", "CANDIDATE", "10")

    def test_spacing_unicode_numbering(self):
        clauses = ["3.1 지역 업체의 계약 참여 지분 율은 30％ 이상이어야 한다.",
                   "○ 구성원 별 계약 참여 최소 지분 율은 10.5% 이상"]
        self.check(clauses, "regional_share", "CANDIDATE", "30")
        self.check(clauses, "member_minimum_share", "CANDIDATE", "10.5")

    def test_cross_field_percentage_not_reused(self):
        clauses = ["지역업체가 참여합니다.", "구성원별 최소지분율은 10% 이상."]
        self.check(clauses, "regional_share", "UNKNOWN")
        self.check(clauses, "member_minimum_share", "CANDIDATE", "10")

    def test_distinct_explicit_minima_conflict(self):
        clauses = ["지역업체의 지분율은 30% 이상.", "지역업체의 지분율은 40% 이상."]
        self.check(clauses, "regional_share", "CONFLICT")

    def test_invalid_percentage(self):
        clauses = ["지역업체의 지분율은 130% 이상.", "구성원별 최소지분율은 110% 이상."]
        self.check(clauses, "regional_share", "INVALID")
        self.check(clauses, "member_minimum_share", "INVALID")

    def test_negation_is_not_positive(self):
        clauses = ["지역업체의 지분율은 30% 이상이 아닙니다."]
        self.check(clauses, "regional_share", "UNKNOWN")

    def test_positive_plus_ambiguous_remains_unknown(self):
        clauses = ["지역업체의 지분율은 30% 이상.", "지역업체의 지분율은 별도 조건에 따름."]
        self.check(clauses, "regional_share", "UNKNOWN")

    def test_unsegmented_clause_held(self):
        clauses = ["지역업체의 지분율은 30% 이상이며 구성원별 최소지분율은 10% 이상."]
        self.check(clauses, "regional_share", "UNKNOWN")
        self.check(clauses, "member_minimum_share", "UNKNOWN")

    def test_identical_equivalent_minima_not_conflicting(self):
        clauses = ["지역업체의 지분율은 30.0% 이상.", "지역업체의 지분율은 30% 이상."]
        self.check(clauses, "regional_share", "CANDIDATE", "30")

    def test_missing_field(self):
        self.check([], "member_minimum_share", "UNKNOWN")

    def test_raw_document_rejected(self):
        with self.assertRaises(TypeError):
            parse("지역업체의 지분율은 30% 이상.")


if __name__ == "__main__":
    unittest.main()
