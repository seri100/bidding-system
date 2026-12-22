# Scheduler ownership policy

This directory contains recovery controls for the B-side NO_SEND validators.

- Each agency has one active scheduler owner: its systemd timer.
- Temporary or duplicate cron entries remain commented for rollback evidence; they must not run alongside the timer.
- Agency locks remain the final duplicate-execution guard.
- Timer runs record execution state atomically. A successful process exit does not imply procurement-integrity PASS.
- Failure retries are bounded by the service start limit and backoff; the next regular timer is the fallback.
- Remote-control agent recovery is independent from collector timers and synchronization jobs.
- Production sending stays disabled until the separate integrity gate passes.
- Immutable evidence may use create-once synchronization, but mutable execution and recovery-health JSON must bypass `--ignore-existing` and be atomically refreshed on the A-side copy.
- An evidence publisher that immediately invokes an A-side consumer must wait for the shared synchronization lock, require a completed transfer, and only then run the consumer. A lock-contention skip is not transfer success for this path.
- During a verified external transfer or archive, the single synchronization job limits itself to recent evidence so that safety copies and current checkpoints do not starve each other. The publisher keeps a bounded extended synchronization timeout and relies on the existing service backoff for retry.
- Cancellation or change handling must prove ownership from the A-side send history or calendar before deleting or mutating anything. An official cancellation with no owned record is an explicit `NO_OP_UNOWNED`, not an error and not a deletion request.
- A negative unowned-cancellation case proves safe non-mutation only. Cutover still requires a positive owned cancellation or change case (actual or controlled fixture) that verifies the intended history/calendar action without sending.

Validation expectations:

1. All agency timers are enabled and active after schedule consolidation.
2. No agency collector entry remains active in user cron.
3. Remote-agent termination and automatic restart do not stop or duplicate collectors.
4. Synchronization continues independently and preserves file hashes.
5. After at least one health refresh, the B-side and A-side mutable-state hashes match.
6. Repeated health snapshots continue to update rather than leaving the first copied snapshot on A.
7. A scheduled handoff under synchronization contention completes in order: evidence creation, confirmed transfer, read-only A-side validation, and matching evidence hashes with zero send/calendar/history mutations.
8. Every cancellation/change checkpoint records the official notice identity, ownership evidence, selected action, and mutation counts. Unowned notices remain `NO_OP_UNOWNED`.
9. The migration gate remains closed until at least one owned cancellation/change case validates the intended history and calendar behavior.
10. A real timeout caused by archive contention is followed by a bounded automatic retry that completes the handoff, A-side read-only review, and B/A hash comparison without any send, calendar, or production-history mutation.
