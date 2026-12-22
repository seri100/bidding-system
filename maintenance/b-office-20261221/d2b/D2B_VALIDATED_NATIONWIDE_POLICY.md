# D2B verified nationwide classification

## Policy

A D2B notice may be classified as nationwide without a manual hold only when all of these checks pass:

1. The official detail region table contains no regional restriction.
2. The complete official qualification section is present and contains no regional restriction wording.
3. The official estimated price is at least KRW 1,000,000,000.
4. The existing nationwide-over-threshold business policy applies.

If the estimated price is below the threshold, either official source is incomplete, or any regional restriction wording is found, the notice remains held for review.

## Regression evidence

- A retained active notice above the threshold passed the positive branch.
- A retained notice below the threshold remained held.
- Syntax compilation and the positive/negative decision tests passed.
- B remains NO_SEND; this change does not authorize a cutover or provider send.

## First scheduled live result

The first scheduled run after the change read 1,021 official rows, retained 491 construction rows, and tested all 365 eligible latest notices with zero collection errors. All 23 active matching notices had both region and estimated price. The active positive case passed the verified nationwide branch. Document review issues fell from 25 to 4; the remaining four were already closed historical notices and remain held. Production readiness and cutover remain false.

The full internal collector implementation and connection details are intentionally not published.