# KEPCO evidence bridge operations

## Purpose

The A production collector remains unchanged. These user-level units run the B evidence import, legacy compatibility review, owned-calendar review, shared-state review, and cancellation input review without depending on an interactive terminal.

## Scheduling

- Timer: `bid-kepco-evidence-bridges.timer`
- Service: `bid-kepco-evidence-bridges.service`
- Cadence: every two minutes, matching the removed temporary cron entries
- Existing per-job `flock` locks and log files are retained.
- The original crontab is backed up before the five KEPCO entries are removed.

## State semantics

The dispatcher writes `KEPCO_EVIDENCE_BRIDGES_STATE_V1` atomically to local state and the authorized NAS evidence area.

- `scheduler_completed=true` only means that every bridge was attempted.
- `overall=INTEGRITY_HOLD` means at least one evidence gate remains blocked.
- A service exit status of zero does not mean migration integrity passed.
- `production_ready` remains false until every separate migration gate passes.

## Current validation (2026-12-22 KST)

The owned notice `E012608427` is now retained in official lifecycle watch for 30 days after its deadline. The 2026-12-22 12:31 KST NO_SEND run expanded the source window to 21 days, read 1,334 of 1,334 official rows, rechecked the exact detail revision and official attachment metadata for all six candidates, and validated the retained bytes for 47 files. The full detail batch completed with no errors. A preceding real run correctly held on a numbered notice filename; the parser now accepts a bounded numeric prefix such as `2. 입찰공고문` and rejects unrelated names.

Previously verified attachment bytes are reused only when the current native row hash, exact detail revision, official filename, size, and SHA-256 metadata all match and the retained local bytes still match their recorded SHA-256.

The first post-fix automatic A bridge run passed all five evidence stages. The owned calendar was `UNCHANGED`; notification calls, calendar writes/deletions, provider calls, and institution cutovers were all zero. Four recipient decisions were `ALREADY_SENT`. This is stability pass 1 of the required 3, so `production_ready` remains false, A remains the production owner, and B remains NO_SEND.

## Recovery

If the user timer must be rolled back, stop and disable it, restore the preserved crontab backup, reload the user manager, and verify that exactly one scheduler owns each job. Never enable cron and the timer simultaneously.