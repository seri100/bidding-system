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
