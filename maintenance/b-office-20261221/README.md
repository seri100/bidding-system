# B office validation — 2026-12-21

## Changes

- D2B reads paired budget and estimated-price columns in official detail pages. An independently verified one-won rounding difference is accepted only without crossing a routing threshold. Other conflicts remain held.
- D2B provider/history shadows compare an immutable dispatch snapshot with the live normalized ledger, require every matched route to remain already sent, and execute the installed provider with network access blocked.
- D2B Calendar shadows read only events carrying D2B ownership metadata, compare current-window revision, policy fields and duplicates, and quarantine legacy or out-of-window events without deleting them.
- D2B recognizes the official electrical bid notice filename while excluding supporting documents. Inferred regions remain held for review.
- KEPCO permits a five-candidate NO_SEND detail batch. The wrapper requests all five within the existing time budget.
- NR date-partition and status-filter audits compare visible notice identities with the unfiltered list.
- KEPCO shadow checks distinguish nationwide fire, local fire, and mechanical partner qualifications. Existing sent history, recipients and calendar events were compared read-only.
- Road shadow checks execute the installed provider in dry-run mode, require exact-once continuity in the shared prepared and delivered histories, and classify existing calendar events without writes.

## Verification

- D2B handoff validation passed. Records requiring review remain quarantined.
- D2B ledger probes fail closed on any live/snapshot difference, non-final status, replayable route, provider network attempt, or missing current/preserved positive case tied to the same runtime references.
- D2B Calendar probes fail closed on current-window duplicates or policy mismatches. Already-cancelled events are observed without writes, while legacy events lacking a trustworthy revision remain held.
- KEPCO full batches verify official list completeness, core document membership and hashes, shared sent history, and existing calendar ownership without notification sends.
- NR construction-scope list completeness and A/B parity are checked independently from process exit status.
- Road provider probes fail closed unless sending is disabled, positive targets exist, every dispatch route is already recorded exactly once, and the provider performs no network call.
- Road calendar probes treat duplicate events as blockers and report creates or field updates as unresolved work rather than silently accepting them.
- Production cutover remains disabled until the institution-specific lifecycle, shared-history, rollback, and positive-case gates pass. A remains responsible for production.

## Scheduler consolidation

- The five B validation collectors run only through their existing systemd service and timer units.
- The road lifecycle validation also runs through a systemd timer at its original weekday cadence.
- Superseded collector and lifecycle cron entries are retained as comments for rollback and do not execute.
- Existing flock locks, NO_SEND boundaries, timeouts, bounded restart policy, execution-state recording, and NAS synchronization remain in force.
- Successful scheduled Road collections run the provider/history shadow first and then the read-only calendar shadow. Either shadow failure makes the validation service fail closed.
- Successful scheduled D2B validations publish the handoff manifest, run the provider/history shadow, and then run the read-only Calendar shadow within the existing bounded service budget; insufficient time or either failed shadow closes the service without sending.
- The KEPCO evidence dispatcher uses a longer bounded timeout only for attachment-heavy core hash verification; timed-out child process groups are terminated before the next scheduled run, while other bridge steps retain the shorter default timeout.
- A production schedules are unchanged until an institution passes every cutover gate.

## Deployment and recovery

Back up the affected scripts and schedule definitions before changes. Review the source changes against the installed versions and run the NO_SEND validators. Confirm the complete source list, attachment hashes, qualification and region routing, send history, and calendar lifecycle before any cutover. Restore the backed-up scripts if a validation fails. Keep A's original functions available during migration. Restore the original validation intervals after integrity is confirmed.

No credentials, contact details, source notices, internal connection data, or delivery databases are included.
