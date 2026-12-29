# Calendar metadata completeness: read-only regression plan

This supplements the ownership/deadline verifier. A matching notice ID and opening/closing times do not prove that actionable procurement metadata was transferred correctly.

## Contract

- Bind each evaluation to the same official notice ID, explicit revision, verified source/attachment digest and execution ID. Use the official structured detail and verified notice document as separate evidence; a filename extension alone does not establish the file format.
- Preserve amount labels (design, estimate, base) independently. Do not silently rename a design or estimate amount as a base amount without verified source semantics. Preserve units.
- Compare an official published minimum bid ratio, required qualification, mandatory local consortium region and share, consortium method, minimum member share, and separate submission/consortium/qualification deadlines where applicable. Normalize dates, explicit identifiers, numeric units and percentage notation without inventing a missing value.
- Distinguish VERIFIED, MISSING, MISMATCH, UNKNOWN, and NOT_APPLICABLE. The last state requires positive source evidence; blank/ambiguous/conflicting source fields remain UNKNOWN. Multiple conflicting description lines are ambiguous, not a valid match. An explicit mandatory value on the official document cannot be treated as optional metadata just because the destination line is blank.
- Keep a unique institution/full notice/revision ownership match and all existing source/hash checks. In NO_SEND, classify discrepancies as correction candidates only; no event write, deletion, resend, dispatch-ledger mutation or production readiness. A real correction must preserve the existing event ID and unrelated user content, require a complete source and authorized production path, and be re-read after the operation. Never create a second event to fill missing fields.

## Synthetic regression cases for the deployed parser and verifier

| Case | Expected result |
| --- | --- |
| Official mandatory local consortium region, share, method, member share and published minimum rate; all destination fields blank | Five MISSING results; unchanged-content approval and production readiness blocked |
| All normalized values match, including percent notation | Metadata comparison passes; does not imply full cutover PASS |
| One wrong share or minimum rate | MISMATCH for each differing field; preserve original event in NO_SEND |
| Source or destination has duplicate contradictory rate or share lines | UNKNOWN/ambiguous; no write |
| Explicit non-applicable consortium with no value vs unknown consortium requirement | Only explicit non-applicability is accepted; unknown remains HOLD |
| Design/estimate amount numerically equal, base amount not explicitly published | Base amount UNKNOWN; numeric equality does not authorize semantic relabeling |
| Consortium and qualification deadlines differ | Compare each to its own field; do not copy one into the other |
| Attachment is HTML/truncated despite an expected document name, or its verified digest is absent | Reject evidence, no metadata approval |
| A prior run or different notice/revision is supplied | Reject evidence; no writes |
| Re-evaluation of the same valid source and unchanged event | No duplicate event, notification or ledger write |

Before deployment, inspect the actual parser, mapper, renderer and read-only verifier; preserve baseline files and verify the live field mapping using an isolated copy of authorized evidence. Run these cases using synthetic inputs first, then verify an actual scheduled NO_SEND case with matched source digests and the required fields. Follow existing ownership, duplicate guard, change/cancellation and rollback gates. This is a test plan, not a deployed patch or passed execution.

## Extractor completeness and negative-language regressions

A legacy extraction pattern can mistakenly treat any single populated consortium field as complete. Test the following **synthetic** input variants against extraction and the completeness decision separately:

| Input variant | Required behavior |
| --- | --- |
| All four explicitly mandatory consortium fields in canonical wording | Extract the region, regional share, method and member minimum; require each value to match its own source clause |
| Explicit mandatory conditions with whitespace changes (e.g. “지역 업체”, “계약 참여”, “공동이행 방식”, “최소 지분율”) | Recover the values if the clauses are unambiguous; otherwise HOLD with the missing fields identified |
| One positive method match while the other explicitly mandatory fields are missing | Partial/UNKNOWN, never complete |
| Negative instruction such as “공동도급은 허용하지 않습니다. 공동이행방식은 적용하지 않습니다.” | Do not interpret the method name alone as positive evidence. Accept non-applicability only if the entire relevant clause is unambiguous; otherwise HOLD |

A read-only replay of a legacy parser against these four synthetic variants returned a full match for the canonical wording, but reported completion for a region-only match, a method-only match, and a method match in negative wording. This establishes a legacy regression to guard against, not a finding about the currently deployed parser. Check source revisions and the subsequent mapper before changing code. Re-run these cases after any correction and retain the official structured minimum bid ratio separately from the consortium parser.

## Share-field isolation: offline candidate

Three additional synthetic legacy-parser regressions were reproduced: a member minimum of 10% was also returned as the regional share when no regional minimum was specified; contradictory regional minimum clauses (30% / 40%) were silently resolved to the first value; and out-of-range 130% / 110% values were accepted.

The standalone [explicit share parser](../tools/joint_share_guard.py) and [synthetic tests](../tools/test_joint_share_guard.py) provide a conservative candidate for comparison, not a change to any running collector. They accept separately delimited, explicit positive source clauses with the corresponding label, normalize whitespace and percentage notation, detect contradictory or out-of-range values, and mark unhandled clauses as UNKNOWN. They do not determine applicability or interpret an entire notice, and CANDIDATE is not VERIFIED. No general "regional company ... first percentage" fallback is permitted. Eleven synthetic tests passed, including ambiguous/negative clauses and cross-field isolation.

Run the tests offline from the tools directory. Before adopting, inspect the actual deployed source, verify how notice clauses are delimited and how required/non-applicable fields are represented, and replay verified official inputs through the complete mapping and read-only comparison. Existing region, method, amount, revision, ownership, no-send, history, and rollback gates remain separate. Do not promote the prototype automatically.
