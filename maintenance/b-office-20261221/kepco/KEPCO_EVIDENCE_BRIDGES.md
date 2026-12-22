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

The first systemd-dispatched run completed with the official list 865/865 and five candidate details. Core evidence and legacy compatibility review passed. Owned-calendar, shared-state, and cancellation-input stages remained on hold because the prior specifically owned notice is absent from the current rolling candidate batch and an active owned notice is not yet represented in the cancellation watch set.

A remains the production owner and B remains NO_SEND. Resolve the owned lifecycle coverage before cutover.

## Recovery

If the user timer must be rolled back, stop and disable it, restore the preserved crontab backup, reload the user manager, and verify that exactly one scheduler owns each job. Never enable cron and the timer simultaneously.
