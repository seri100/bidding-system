# Road regional-joint scope correction (2026-12-22)

A NO_SEND comparison found a real selection mismatch: four electrical construction notices that the current A workflow sent and added to the calendar were collected by B but excluded as local-only.

Cause: the document parser selected the first table-of-contents-like joint-contract heading and required one hard-coded province layout. The actual notice body used a generic regional mandatory joint-contract layout with whitespace variants and two- or three-member groups.

The guard now:

- selects the real joint-contract section by its regional mandatory joint marker;
- separates unrestricted main-bidder eligibility from the local member residency rule;
- requires general competition, electrical registration, joint execution, a 30% local share, a 10% member minimum, a 50% representative minimum, an extractable region, and a two- or three-member limit;
- fails closed when the JV marker, 30% rule, or unrestricted main eligibility is absent.

Regression evidence used six official documents: four must be nationwide-main-bidder cases and two must remain local-only. Three adversarial variants remain local or review. Transport, calendar, and history writes were zero during the test.

This correction does not by itself authorize production cutover. Scheduled NO_SEND reruns, document/hash parity, shared history, lifecycle update/cancel behavior, and rollback remain required.
