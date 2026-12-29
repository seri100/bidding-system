#!/usr/bin/env python3
"""Offline correlation of duplicate-audit groups with normalized verified evidence.

No attachment I/O, deletion, renaming, downloads, or deployment. The producer
must first verify official identity, report integrity, and the attachment hash,
then export rows with: path (relative POSIX path exactly as in the audit),
notice, revision (official, not guessed/defaulted), attachment_id,
official_filename, official_size, verified_sha256, report_sha256, evidence_ref.
An incomplete or ambiguous identity must not be exported as verified.

Call with audit.json evidence.json; evidence.json is a list of rows. Report
hashes are checked for format only: this tool does not certify the source
report, freshness, complete reference graph, or reclaimable physical space.
Use this only after the existing reader has verified the audit and source
reports under the collector lock. Output is a review aid, never a deletion or
reuse authorization. Keep operational input/output in the authorized workspace.

Run --self-test for isolated synthetic checks.
"""
import argparse
from collections import defaultdict
import json
from pathlib import PurePosixPath
import re
import sys

SHA = re.compile(r"[0-9a-f]{64}\Z")
FIELDS = ("notice", "revision", "attachment_id", "official_filename", "evidence_ref")


def sha(value):
    return isinstance(value, str) and bool(SHA.fullmatch(value))


def relative(value):
    if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
        return False
    path = PurePosixPath(value)
    return not path.is_absolute() and value == path.as_posix() and value != "." and ".." not in path.parts


def size(value):
    return type(value) is int and value >= 0


def identity(value):
    return (value["notice"], value["revision"], value["attachment_id"])


def metadata(value):
    return (value["official_filename"], value["official_size"], value["verified_sha256"])


def reconcile(audit, rows):
    if not isinstance(audit, dict) or not isinstance(rows, list):
        raise ValueError("audit must be an object and evidence must be a list")
    if audit.get("status") not in ("complete", "partial"):
        raise ValueError("unknown audit completeness")
    groups = audit.get("identical_content_groups")
    if not isinstance(groups, list):
        raise ValueError("audit groups missing")

    by_path, by_identity = defaultdict(list), defaultdict(set)
    errors = []
    for i, row in enumerate(rows):
        if (not isinstance(row, dict)
                or not relative(row.get("path"))
                or not all(isinstance(row.get(f), str) and row[f].strip() for f in FIELDS)
                or row.get("revision", "").strip().lower() in ("unknown", "unverified", "미확인")
                or not size(row.get("official_size"))
                or not sha(row.get("verified_sha256"))
                or not sha(row.get("report_sha256"))):
            errors.append({"evidence_index": i, "reason": "invalid_or_unverified_record"})
            continue
        by_path[row["path"]].append(row)
        by_identity[identity(row)].add(metadata(row))

    decisions, used_paths = [], set()
    for i, group in enumerate(groups):
        if (not isinstance(group, dict)
                or not sha(group.get("sha256"))
                or not size(group.get("size"))
                or not isinstance(group.get("paths"), list)
                or len(group["paths"]) < 2
                or not all(relative(p) for p in group["paths"])
                or len(set(group["paths"])) != len(group["paths"])):
            raise ValueError(f"invalid duplicate group {i}")
        paths = group["paths"]
        if used_paths.intersection(paths):
            raise ValueError("a path appears in multiple digest groups")
        used_paths.update(paths)
        links, unresolved, conflicting = defaultdict(set), [], set()
        for path in paths:
            claims = by_path.get(path, [])
            matching = [r for r in claims if r["official_size"] == group["size"]
                        and r["verified_sha256"] == group["sha256"]]
            if not matching:
                unresolved.append(path)
            # A stale/conflicting record is not silently discarded even if another matches.
            if len(matching) != len(claims):
                conflicting.add(path)
            for row in matching:
                key = identity(row)
                links[key].add(path)
                if len(by_identity[key]) != 1:
                    conflicting.add(path)
        if conflicting:
            disposition = "metadata_conflict_hold"
        elif unresolved:
            disposition = "unresolved_reference_hold"
        elif len(links) != 1:
            disposition = "multiple_identities_preserve"
        else:
            disposition = "same_identity_review_candidate"
        decisions.append({
            "sha256": group["sha256"], "size": group["size"],
            "paths": paths, "identity_paths": [
                {"notice": k[0], "revision": k[1], "attachment_id": k[2],
                 "paths": sorted(v)} for k, v in sorted(links.items())],
            "unresolved_paths": unresolved, "conflicting_paths": sorted(conflicting),
            "disposition": disposition,
        })

    counts = defaultdict(int)
    for group in decisions:
        counts[group["disposition"]] += 1
    unresolved = counts["metadata_conflict_hold"] + counts["unresolved_reference_hold"]
    return {
        "status": "partial" if audit["status"] != "complete" or errors or unresolved else "review_only",
        "source_audit_status": audit["status"],
        "invalid_evidence": errors,
        "groups": decisions, "disposition_counts": dict(counts),
        "physical_bytes_reclaimable": None,
        "deletion_or_reuse_authorized": False,
        "scope": "duplicate groups only; not verification of all attachments or references",
    }


def self_test():
    a, b = "a" * 64, "b" * 64
    base = dict(notice="SYNTHETIC", revision="001", attachment_id="A",
                official_filename="sample.pdf", official_size=4,
                verified_sha256=a, report_sha256=b, evidence_ref="synthetic")
    audit = {"status":"complete", "identical_content_groups":[
        {"sha256":a, "size":4, "paths":["first.pdf", "second.pdf"]}]}
    r1, r2 = dict(base, path="first.pdf"), dict(base, path="second.pdf")
    def result(rows, data=audit):
        return reconcile(data, rows)
    def disposition(rows):
        return result(rows)["groups"][0]["disposition"]
    assert disposition([r1, r2]) == "same_identity_review_candidate"
    assert disposition([r1, r2, dict(r1, evidence_ref="another-synthetic")]) == "same_identity_review_candidate"
    assert disposition([r1, dict(r2, revision="002")]) == "multiple_identities_preserve"
    assert disposition([r1, dict(r2, attachment_id="B")]) == "multiple_identities_preserve"
    assert disposition([r1, dict(r2, notice="OTHER")]) == "multiple_identities_preserve"
    assert disposition([r1]) == "unresolved_reference_hold"
    assert disposition([r1, dict(r2, verified_sha256=b)]) == "metadata_conflict_hold"
    assert disposition([r1, r2, dict(r1, path="third.pdf", verified_sha256=b)]) == "metadata_conflict_hold"
    assert disposition([r1, dict(r2, official_filename="another.pdf")]) == "metadata_conflict_hold"
    assert disposition([r1, r2, dict(r1, attachment_id="B")]) == "multiple_identities_preserve"
    assert result([r1, r2], dict(audit, status="partial"))["status"] == "partial"
    assert result([r1, dict(r2, revision="미확인")])["status"] == "partial"
    assert result([r1, dict(r2, path="../second.pdf")])["status"] == "partial"
    assert result([r1, r2])["deletion_or_reuse_authorized"] is False
    assert result([r1, r2])["physical_bytes_reclaimable"] is None
    print("15 synthetic assertions passed; no operational data or writes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit", nargs="?")
    parser.add_argument("evidence", nargs="?")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        if args.audit or args.evidence:
            parser.error("self-test uses no input files")
        self_test()
        return 0
    if not args.audit or not args.evidence:
        parser.error("audit and evidence JSON are required")
    try:
        with open(args.audit, encoding="utf-8") as f:
            audit = json.load(f)
        with open(args.evidence, encoding="utf-8") as f:
            rows = json.load(f)
        result = reconcile(audit, rows)
    except (OSError, ValueError) as exc:
        # Do not print source file content or stack traces.
        print(f"Input invalid: {type(exc).__name__}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result["status"] == "partial" else 0


if __name__ == "__main__":
    raise SystemExit(main())
