# Defer an absent positive history case without passing validation

A read-only NO_SEND collector can successfully validate current public data but have no current-window row that matches an actual previously sent route. This is an evidence gap, not proof of delivery integrity. An immediate restart of the full collection generally cannot produce the missing case.

## Narrow change

When using a service whose existing `RestartPreventExitStatus` includes exit status 3, distinguish the explicit zero-route evidence gate from exceptions that could be transient. Preserve the existing lock, scheduler, timeout, immutable evidence, existing ledger checks and NO_SEND flag.

Before:
```python
if not routes:
    raise RuntimeError("no actual sent route matched current validation")
```

After:
```python
if not routes:
    # No current-window positive history evidence: keep NO_SEND blocked.
    # Exit 3 defers another full crawl to the existing timer, not a PASS.
    print("[PROVIDER_HISTORY_BLOCKED] no actual sent route matched current validation; retry next scheduled check", flush=True)
    raise SystemExit(3)
```

Do not reuse a previous positive case to create a current route that did not match. Do not permit a new calendar write, notification or history mutation. All other exceptions, including a mismatch of the live ledger and snapshot, remain unchanged. A nonempty route set continues to the existing downstream validation gates. Service exit 3 is still nonzero; the state recorder may classify it as a failure until the reason is explicitly supported by its evidence schema. Never count it toward the consecutive normal run or readiness threshold.

## Deployment and checks

1. Inspect the current unit/service, wrapper and gate. Verify the exit 3 restart prevention and actual current execution evidence demonstrating this exact failure. Do not generalize to other exceptions or to another service.
2. Check the existing process lock and idle state. Verify source fingerprint and exact single match. Preserve the existing owner and mode, create a unique verified backup, compile the proposed source, and replace atomically while holding the existing lock.
3. Isolated AST gate test: an empty route list exits 3; a nonempty list proceeds. Compile the complete candidate and verify that reversing the narrow replacement reconstructs the unchanged preimage. Do not execute the real collector or import its provider in the isolated test.
4. Read back the deployed source and verify hashes and permissions. Do not launch a duplicate collector. At the next regular timer, inspect the actual new invocation ID, fresh checkpoint and nonzero result (or successful downstream validation only when a real route exists); verify no automatic restart after exit 3, next scheduled trigger, NAS evidence, and no send/history/calendar writes.
5. If the new result is inconsistent, restore the exact verified backup under the same lock during an idle slot, then verify its fingerprint and wait for the existing schedule. Do not hide the unresolved positive-case or integrity requirement.

Deployment details and actual run evidence belong in the authorized internal operations record. The two isolated cases are not a real scheduled test or a migration approval.
