# B office validation — 2026-12-21

## Changes

- D2B reads paired budget and estimated-price columns in official detail pages. An independently verified one-won rounding difference is accepted only without crossing a routing threshold. Other conflicts remain held.
- D2B recognizes the official electrical bid notice filename while excluding supporting documents. Inferred regions remain held for review.
- KEPCO permits a five-candidate NO_SEND detail batch. The wrapper requests all five within the existing time budget.
- NR date-partition and status-filter audits compare visible notice identities with the unfiltered list. The official displayed total mismatch remains unresolved.
- KEPCO shadow checks distinguish nationwide fire, local fire, and mechanical partner qualifications. Existing sent history, recipients and calendar events were compared read-only.

## Verification

- D2B handoff validation passed. Records requiring review remain quarantined.
- KEPCO one full batch verified all five document sets. Two nationwide fire records matched existing sent recipients and calendar content except the revision label. No calendar or notification writes were made.
- NR date partitions returned the same 148 visible identities while displayed totals summed to 164. Status filters did not reveal additional identities.
- Production cutover remains disabled. A remains responsible for production; existing timers and temporary validation schedules remain in place.

## Deployment and recovery

Back up the affected scripts before changes. Review the source changes against the installed versions and run the NO_SEND validators. Confirm the complete source list, attachment hashes, qualification and region routing, send history, and calendar lifecycle before any cutover. Restore the backed-up scripts if a validation fails. Keep A's original functions available during migration. Restore the original validation intervals after integrity is confirmed.

No credentials, contact details, source notices, or delivery databases are included.
