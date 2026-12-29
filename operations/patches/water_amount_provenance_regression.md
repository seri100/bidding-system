# K-water amount provenance regression (archived collector)

Status: archived-source regression only. Not a production patch, official attachment acceptance, or evidence of actual delivery impact.

## Scope and method

The archived `main_water.py` was reviewed using its individual amount conversion, detail label, DOM assignment, text extraction, sanitation and scope functions, without importing the collector or executing its entry point. The tests used placeholder data, with no live agency requests, databases, recipient selection or notification provider calls.

## Reproduced behavior

- A plain, single-field value remains valid and parses to the expected integer.
- The archived monetary validator accepts any text containing a digit, including a different monetary label. Thus a DOM pair with the budget key and a cost-labelled value is accepted.
- The archived fallback text parser does not delimit the net construction cost label separately. A single value may encompass both amounts. The archived conversion strips all non-digit characters and concatenates the two amounts, yielding an invalid large integer rather than rejecting the ambiguous input.
- The sanitation function repairs a value only when the validator rejects it. A mislabelled DOM value can survive sanitation even when the original text has an explicit correct budget.
- A synthetic correct value above the classification threshold and a mislabelled cost below it produce distinct amount-based scopes. An explicit award-method rule still overrides the amount; no recipient or actual delivery effect was tested.
- Net construction cost and A value were not emitted by the archived text extraction test; the fixed-cost label was used only as a boundary.

Seven assertion groups passed (reproducing existing behavior and positive controls). No server or runtime files were changed.

## Follow-up and acceptance

1. Compare the actual deployed A and B source versions and exact official evidence with this archive. Identify where the mismatch enters the DOM/text normalization path. Distinguish incorrect label assignment from a multi-value text extraction and from selection of the amount for classification.
2. Reuse the already validated B field-specific extraction rules where equivalent. Keep budget, estimate, base price, net construction cost and A value separate, preserving the unit and source. Require a single unambiguous value for each field, not arbitrary digit stripping. Contradictory or absent source values remain unconfirmed; do not infer one field from another.
3. Compare the before/after filter and routing results in NO_SEND with the current official originals and existing history, including valid input, blank values, multiple labels, inconsistent values and classification-boundary cases. Do not trigger automatic historical resend or calendar writes from this regression.
4. Preserve attachment size/hash checks. A readable or repeatedly identical download does not resolve a mismatch with the official attachment metadata. This amount regression does not explain attachment-size discrepancies.
5. Only deploy after backup and isolation tests with current code. Verify normal scheduled results, NAS evidence, correct official values and required delivery/calendar lifecycle cases before operational acceptance.
