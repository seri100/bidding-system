"""Offline KEPCO metadata reconciliation candidate. No provider or storage I/O.

Caller must independently verify the official evidence, complete event lookup,
private ownership, and any legacy revision alias against the real ledger. This
module cannot authenticate those attestations and never authorizes a write.
The input deadline is the notice deadline in event metadata, not event.end.
"""
from datetime import datetime
from copy import deepcopy
import re
import unittest

SOURCE = "KEPCO_SRM"
PRICE_VAT = {"base_price": "INCLUDED", "direct_cost": "INCLUDED", "a_value": "EXCLUDED"}
FIELDS = ("base_price", "direct_cost", "a_value", "award_method")


def revision(value):
    # An explicit SRM detail revision is required; 000 is not a verified revision.
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,3}", value):
        return None
    return value.zfill(3)


def aware_time(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None and dt.utcoffset() is not None else None
    except (ValueError, TypeError, OverflowError):
        return None


def verified_fields(fields):
    """Accept explicit, source-qualified values; UNKNOWN is not 0 or N/A."""
    known, unresolved, invalid = {}, [], []
    for key in FIELDS:
        v = fields.get(key) if isinstance(fields, dict) else None
        if v is None or (isinstance(v, dict) and v.get("state") == "UNKNOWN"):
            unresolved.append(key)
            continue
        if not isinstance(v, dict) or v.get("verified") is not True:
            invalid.append(key)
            continue
        if v.get("state") == "NOT_APPLICABLE":
            if key not in ("direct_cost", "a_value") or v.get("value") is not None:
                invalid.append(key)
            else:
                known[key] = {"state": "NOT_APPLICABLE"}
        elif v.get("state") == "VALUE":
            value = v.get("value")
            if key in PRICE_VAT:
                # Rates or gross/net amounts must not silently replace a price.
                if type(value) is not int or value < 0 or v.get("vat") != PRICE_VAT[key] or v.get("currency") != "KRW":
                    invalid.append(key)
                    continue
                if key == "base_price" and value == 0:
                    invalid.append(key)
                    continue
                known[key] = {"state": "VALUE", "value": value, "currency": "KRW", "vat": PRICE_VAT[key]}
            elif isinstance(value, str) and value.strip() and v.get("kind") == "AWARD_METHOD":
                known[key] = {"state": "VALUE", "value": value.strip()}
            else:
                invalid.append(key)
        else:
            invalid.append(key)
    return known, unresolved, invalid


def canonical_current(v, key):
    # Current metadata need not be verified; malformed or placeholders are not values.
    if not isinstance(v, dict):
        return None
    if v.get("state") == "NOT_APPLICABLE" and v.get("value") is None:
        return {"state": "NOT_APPLICABLE"}
    if v.get("state") != "VALUE":
        return None
    if key in PRICE_VAT:
        if (type(v.get("value")) is not int or v.get("value") < 0 or
                v.get("currency") != "KRW" or v.get("vat") != PRICE_VAT[key]):
            return None
        return {"state": "VALUE", "value": v["value"], "currency": "KRW", "vat": PRICE_VAT[key]}
    value = v.get("value")
    return {"state": "VALUE", "value": value.strip()} if isinstance(value, str) and value.strip() else None


def assess(official, events, *, lookup_complete=False, alias_proof=None):
    result = {"classification": "HOLD", "reasons": [], "event_id": None, "snapshot_etag": None,
              "metadata_differences": {}, "unresolved_fields": [], "write_allowed": False,
              "send_allowed": False, "create_allowed": False, "delete_allowed": False,
              "production_ready": False}

    def hold(reason):
        result["reasons"].append(reason)
        return result

    if not isinstance(official, dict) or official.get("source") != SOURCE or official.get("verified") is not True:
        return hold("official_identity_unverified")
    notice = official.get("notice_id")
    rev = revision(official.get("revision"))
    if not isinstance(notice, str) or not re.fullmatch(r"[A-Za-z0-9-]+", notice) or rev in (None, "000"):
        return hold("official_identity_or_revision_missing")
    if official.get("status") != "ACTIVE":
        return hold("not_active_metadata_case")
    if official.get("time_conflict") is not False:
        return hold("time_evidence_conflicted_or_unverified")
    start, deadline = aware_time(official.get("start")), aware_time(official.get("deadline"))
    if start is None or deadline is None or deadline <= start:
        return hold("invalid_official_times")
    known, unresolved, invalid = verified_fields(official.get("fields"))
    result["unresolved_fields"] = unresolved + invalid
    if invalid:
        return hold("unqualified_or_invalid_official_fields")
    if lookup_complete is not True or not isinstance(events, list):
        return hold("event_lookup_incomplete")
    # The caller must search all potentially matching event IDs, including legacy aliases.
    if len(events) != 1:
        return hold("owned_event_missing_or_ambiguous")
    e = events[0]
    if (not isinstance(e, dict) or e.get("private_owner_verified") is not True or
            e.get("owner_source") != SOURCE or e.get("owner_notice_id") != notice or
            e.get("status") != "confirmed" or not isinstance(e.get("id"), str) or not e["id"].strip() or
            not isinstance(e.get("etag"), str) or not e["etag"].strip()):
        return hold("event_ownership_or_snapshot_unverified")
    result.update(event_id=e["id"], snapshot_etag=e["etag"])
    old_rev = revision(e.get("revision"))
    if old_rev is None:
        return hold("event_revision_unverified")
    if old_rev != rev:
        # A placeholder revision may only be corrected with a separate verified,
        # exact, same-event mapping from the original ledger. Other revisions
        # require lifecycle reconciliation, not this metadata-only review.
        if not (old_rev == "000" and rev == "001" and isinstance(alias_proof, dict) and
                alias_proof.get("verified") is True and alias_proof.get("legacy_placeholder") is True and
                alias_proof.get("delivery_history_checked") is True and
                alias_proof.get("source") == SOURCE and alias_proof.get("notice_id") == notice and
                alias_proof.get("event_id") == e["id"] and alias_proof.get("event_etag") == e["etag"] and
                revision(alias_proof.get("previous_revision")) == old_rev and
                revision(alias_proof.get("official_revision")) == rev):
            return hold("revision_requires_lifecycle_or_verified_alias")
    if aware_time(e.get("start")) != start or aware_time(e.get("deadline")) != deadline:
        return hold("schedule_difference_requires_lifecycle_review")
    # A review can describe only differences on the exact existing event.
    # Never build a new event, new delivery key or provider update request.
    diff = result["metadata_differences"]
    if old_rev != rev:
        diff["revision"] = {"before": old_rev, "official": rev}
    current = e.get("fields") if isinstance(e.get("fields"), dict) else {}
    for name, v in known.items():
        old = canonical_current(current.get(name), name)
        if old != v:
            diff[name] = {"before": old, "official": v}
    if diff:
        result["classification"] = "METADATA_REVIEW"
    elif unresolved:
        result["classification"] = "INCOMPLETE_EVIDENCE"
    else:
        result["classification"] = "NO_METADATA_DIFFERENCE"
    if unresolved:
        result["reasons"].append("unresolved_official_fields_preserved")
    return result


# Synthetic tests only. These values, keys and event IDs are invented.
def example():
    off = {"source": SOURCE, "notice_id": "EXAMPLE-1", "revision": "001", "status": "ACTIVE", "verified": True,
           "start": "2026-01-01T09:00:00+09:00", "deadline": "2026-01-15T10:00:00+09:00", "time_conflict": False,
           "fields": {"base_price": {"state": "VALUE", "value": 110000000, "vat": "INCLUDED", "currency": "KRW", "verified": True},
                      "direct_cost": {"state": "NOT_APPLICABLE", "verified": True},
                      "a_value": {"state": "UNKNOWN"},
                      "award_method": {"state": "VALUE", "value": "종합심사낙찰제", "kind": "AWARD_METHOD", "verified": True}}}
    e = {"id": "fixture-event", "etag": "fixture-version", "owner_source": SOURCE, "owner_notice_id": "EXAMPLE-1",
         "private_owner_verified": True, "status": "confirmed", "revision": "000",
         "start": off["start"], "deadline": off["deadline"], "fields": {}}
    proof = {"verified": True, "legacy_placeholder": True, "delivery_history_checked": True,
             "source": SOURCE, "notice_id": "EXAMPLE-1", "event_id": e["id"], "event_etag": e["etag"],
             "previous_revision": "000", "official_revision": "001"}
    return off, e, proof


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.o, self.e, self.p = example()

    def check(self, status, *, events=None, proof=True, complete=True):
        results = assess(self.o, [self.e] if events is None else events, lookup_complete=complete,
                         alias_proof=self.p if proof else None)
        self.assertEqual(results["classification"], status)
        self.assertEqual([results[k] for k in ("write_allowed", "send_allowed", "create_allowed", "delete_allowed", "production_ready")], [False]*5)
        return results

    def test_legacy_review(self):
        result = self.check("METADATA_REVIEW")
        self.assertEqual(set(result["metadata_differences"]), {"revision", "base_price", "direct_cost", "award_method"})
        self.assertEqual(result["unresolved_fields"], ["a_value"])
        self.assertEqual(result["event_id"], self.e["id"])

    def test_no_alias(self): self.check("HOLD", proof=False)
    def test_no_history(self): self.p["delivery_history_checked"] = False; self.check("HOLD")
    def test_wrong_alias_id(self): self.p["event_id"] = "other"; self.check("HOLD")
    def test_stale_alias_etag(self): self.e["etag"] = "new"; self.check("HOLD")
    def test_real_revision_change(self): self.o["revision"] = "002"; self.p["official_revision"] = "002"; self.check("HOLD")
    def test_older_official(self): self.e["revision"] = "002"; self.check("HOLD")
    def test_official_zero_revision(self): self.o["revision"] = "000"; self.check("HOLD")
    def test_missing_event_revision(self): self.e["revision"] = None; self.check("HOLD")
    def test_no_event(self): self.check("HOLD", events=[])
    def test_duplicate_event(self): self.check("HOLD", events=[self.e, deepcopy(self.e)])
    def test_incomplete_lookup(self): self.check("HOLD", complete=False)
    def test_public_match_not_owner(self): self.e["private_owner_verified"] = False; self.check("HOLD")
    def test_wrong_owner_notice(self): self.e["owner_notice_id"] = "EXAMPLE-2"; self.check("HOLD")
    def test_wrong_source(self): self.e["owner_source"] = "OTHER"; self.check("HOLD")
    def test_missing_etag(self): self.e["etag"] = ""; self.check("HOLD")
    def test_cancelled_event(self): self.e["status"] = "cancelled"; self.check("HOLD")
    def test_cancelled_official(self): self.o["status"] = "CANCELLED"; self.check("HOLD")
    def test_official_unverified(self): self.o["verified"] = False; self.check("HOLD")
    def test_conflicting_time(self): self.o["time_conflict"] = True; self.check("HOLD")
    def test_start_mismatch(self): self.e["start"] = "2026-01-01T10:00:00+09:00"; self.check("HOLD")
    def test_deadline_mismatch(self): self.e["deadline"] = "2026-01-16T10:00:00+09:00"; self.check("HOLD")
    def test_timezone_equivalence(self): self.e["start"] = "2026-01-01T00:00:00Z"; self.check("METADATA_REVIEW")
    def test_naive_time(self): self.o["start"] = "2026-01-01T09:00:00"; self.check("HOLD")
    def test_wrong_vat(self): self.o["fields"]["base_price"]["vat"] = "EXCLUDED"; self.check("HOLD")
    def test_zero_base(self): self.o["fields"]["base_price"]["value"] = 0; self.check("HOLD")
    def test_wrong_award_source(self): self.o["fields"]["award_method"]["kind"] = "CONTRACT_METHOD"; self.check("HOLD")
    def test_unknown_never_erases_existing(self):
        self.e["fields"]["a_value"] = {"state": "VALUE", "value": 12345, "vat": "EXCLUDED", "currency": "KRW"}
        self.assertNotIn("a_value", self.check("METADATA_REVIEW")["metadata_differences"])
    def test_exact_revision_and_idempotence(self):
        self.e["revision"] = "001"
        self.o["fields"]["a_value"] = {"state": "NOT_APPLICABLE", "verified": True}
        r = self.check("METADATA_REVIEW", proof=False)
        self.e["fields"] = {k: v["official"] for k, v in r["metadata_differences"].items()}
        self.check("NO_METADATA_DIFFERENCE", proof=False)
    def test_same_known_incomplete(self):
        self.e["revision"] = "001"
        r = self.check("METADATA_REVIEW", proof=False)
        self.e["fields"] = {k: v["official"] for k, v in r["metadata_differences"].items()}
        self.check("INCOMPLETE_EVIDENCE", proof=False)
    def test_no_mutation(self):
        snapshot = deepcopy((self.o, self.e, self.p)); self.check("METADATA_REVIEW")
        self.assertEqual((self.o, self.e, self.p), snapshot)

if __name__ == "__main__":
    unittest.main()
