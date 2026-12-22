# NR guarded cutover and rollback

This document defines a reusable safety contract. Machine-specific unit names, paths,
credentials, schedules, recipients and runtime evidence stay in the private operations page.

## Preconditions

- Treat the collector and its independent calendar synchronizer as one production owner.
- Keep the current owner enabled until the replacement collector and calendar units are
  installed, disabled, checksum-reviewed and verified to share the same history guard.
- Require complete official-list evidence, attachment identity and content checks, exact
  routing/history parity, three stable scheduled runs, and an owned change/cancel case.
- A successful process exit is not integrity evidence.
- Refuse cutover while any replacement production unit is absent or any service is running.

## Transaction order

1. Snapshot both owners' unit definitions, enabled/active state, history digest and evidence digests.
2. Acquire the institution cutover lock and recheck that no collector or calendar job is running.
3. Disable both legacy timers and verify both are inactive.
4. Recheck the shared history digest; abort if it changed after the snapshot.
5. Enable the replacement collector and calendar timers.
6. Verify exactly one production owner, one collector schedule and one calendar schedule.
7. Run one guarded production cycle and confirm no resend, duplicate event or unexpected deletion.

## Failure and rollback

- Stop and disable the replacement owner first.
- Verify the replacement collector and calendar are inactive before restoring the legacy owner.
- Restore the legacy unit definitions and prior enabled/active state from the snapshot.
- Preserve unrelated concurrent changes and refuse a broad crontab or unit-file overwrite.
- Recheck history and calendar ownership after rollback.
- If replacement quiescence cannot be proved, keep the legacy owner disabled and require
  manual recovery; never allow two possible senders.

## Evidence classification

A fake-backend or temporary-state rehearsal may validate transaction ordering and rollback code,
but it does not count as a live cutover or live rollback. Production readiness remains false until
the exact installed replacement units pass the live guarded sequence with positive lifecycle evidence.
