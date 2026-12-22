# Road regional-joint scope correction (2026-12-22)

A NO_SEND comparison found a real selection mismatch: four electrical construction notices that the current A workflow sent and added to the calendar were collected by B but excluded as local-only.

Cause: the document parser selected the first table-of-contents-like joint-contract heading and required one hard-coded province layout. The actual notice body used a generic regional mandatory joint-contract layout with whitespace variants and two- or three-member groups.

The guard now:

- selects the real joint-contract section by its regional mandatory joint marker;
- separates unrestricted main-bidder eligibility from the local member residency rule;
- requires general competition, electrical registration, joint execution, a 30% local share, a 10% member minimum, a 50% representative minimum, an extractable region, and a two- or three-member limit;
- fails closed when the JV marker, 30% rule, or unrestricted main eligibility is absent.

Regression evidence used six official documents: four must be nationwide-main-bidder cases and two must remain local-only. Three adversarial variants remain local or review. Transport, calendar, and history writes were zero during the test.

The A-side independent NO_SEND ingress policy was updated separately after it correctly rejected the new B decisions under its older province-specific rule. Its price guard now recognizes the official document's optional 금 prefix and verifies the document's net estimated price against the source VAT-inclusive amount with the existing one-billion-won threshold. The scheduled B output hash matched its NAS copy. The independent review then verified all six documents: four handover holds and two local exclusions. Its adversarial ingress suite passed 22 cases, with provider, calendar and history writes still zero.

The four corrected notices each had the expected recipient-specific prepared and delivered keys in the shared history. A read-only Calendar query found exactly one confirmed event per notice and no duplicates. One notice was absent from the latest update plan after a transient detail-schedule response warning, but its existing Calendar event remained confirmed and was not deleted.

This correction does not by itself authorize production cutover. It establishes the first post-fix scheduled run only. Two more normal scheduled runs, an owned change/cancel case, B production-path shared-history and Calendar guards, and rollback evidence remain required.
