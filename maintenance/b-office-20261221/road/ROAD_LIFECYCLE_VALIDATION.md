# Road lifecycle NO_SEND validation

Date: 2026-12-22 KST

## Scope

- Public construction notices from the official 30-day all-status view.
- Read-only detail recheck for official lifecycle states.
- `NO_SEND`: no notification provider call and no calendar write.

## Latest scheduled evidence

- Official rows: 19
- Active state (`EY`): 9
- Cancelled state (`CB`): 10
- Cancelled candidates rechecked in detail: 10/10
- List/detail state, notice identity, revision and refreshed list identity: matched for all 10
- Remaining lifecycle candidates: 0
- Evidence copy integrity: B output and A NAS SHA-256 matched
- Notification provider calls: 0
- Calendar writes: 0

## Scheduler consolidation

- The lifecycle runner now uses a dedicated systemd timer at the preserved weekday 15/45-minute cadence.
- The former cron entry is retained as a commented rollback reference; it is not active.
- The first timer-triggered run at 14:15 KST completed successfully with exit status 0.
- The service continues to use the existing collector lock and remains read-only/NO_SEND.

## Readiness decision

This confirms that the public cancellation source, detail recheck, and scheduler handoff are complete for this run. It does not authorize production cutover. A positive lifecycle case that is owned by A's send/calendar history is still required to prove the guarded change/cancel application and duplicate suppression path. Until then, A remains production and B remains `NO_SEND`.
