# KEPCO calendar metadata regression — archived-source review

Status: offline regression evidence only; not a deployed patch or production acceptance.

## Reproduction scope

Extract the individual Python function definitions from the archived source using the AST, without executing module-level initialization. Use synthetic input only, a mock calendar provider and dry-run mode. Do not access a live database, send notifications or change calendars.

Archived source under review:
- `kepco_srm_collect.py` — list row transformation.
- `srm_modules/04_JoinPublicAnnounceList.js` — award selection display binding.
- `kepco_srm_operate.py` — calendar adapter and local delivery fingerprint.
- `main_send.py` — base calendar message formatter, not subsequent wrappers.

## Offline results

Five assertion groups passed; four mocked dry-run renders captured.

1. The archived row transformer routes the list `bidType` into the contract-method field rather than a dedicated award-method field. Base price remains unconfirmed; direct construction cost and A value are absent. Missing prices must not be interpreted as zero or inferred from an estimate.
2. Supplying canonical, source-qualified price fields, award method and revision reaches the archived base formatter.
3. The calendar adapter correctly suppresses an unconfirmed base price.
4. When start-time aliases conflict, the archived adapter selects the first nonempty value without recording the conflict.
5. The archived local delivery fingerprint is unchanged for isolated changes in revision, base price, direct construction cost, A value, award method or start time; a deadline change is detected. This does not establish the behavior of the complete delivery chain or central deduplication guard.

## Next verification

- Compare the deployed source versions with the archive before proposing any modification.
- Confirm the official detail field definitions, units, VAT semantics, display labels, revision and provenance. Resolve conflicting start times from original sources; retain unresolved conflicts for review rather than silently overwriting them.
- Keep distinct calendar metadata change detection separate from notification deduplication; a metadata-only correction must not trigger a new delivery on its own.
- Exercise the full adapter/formatter with current official evidence in NO_SEND, checking existing calendar ownership, unchanged delivery history, revision updates, cancellation and rollback. Preserve the existing schedule and avoid duplicate requests.
- Require verified actual results on three consecutive normal runs plus necessary lifecycle cases before acceptance.

No live server, calendar, notification, schedule or collector configuration was changed by this offline review.
