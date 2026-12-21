# Scheduler ownership policy

This directory contains recovery controls for the B-side NO_SEND validators.

- Each agency has one active scheduler owner: its systemd timer.
- Temporary or duplicate cron entries remain commented for rollback evidence; they must not run alongside the timer.
- Agency locks remain the final duplicate-execution guard.
- Timer runs record execution state atomically. A successful process exit does not imply procurement-integrity PASS.
- Failure retries are bounded by the service start limit and backoff; the next regular timer is the fallback.
- Remote-control agent recovery is independent from collector timers and synchronization jobs.
- Production sending stays disabled until the separate integrity gate passes.

Validation expectations:

1. All agency timers are enabled and active after schedule consolidation.
2. No agency collector entry remains active in user cron.
3. Remote-agent termination and automatic restart do not stop or duplicate collectors.
4. Synchronization continues independently and preserves file hashes.
