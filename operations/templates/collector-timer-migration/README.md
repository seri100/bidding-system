# Daily collector cron to systemd migration

A configuration-driven installer for moving a reviewed daily collector schedule from cron to a system timer. It preserves the existing runner, its lock and environment-loading behavior. It does not change collection filters, sending permissions, other collector schedules, or operating-system maintenance jobs.

Machine-specific unit definitions, account names, paths, real schedules, configuration files and original crontabs remain private. The public files here are a reusable installer, synthetic tests and unrendered examples.

## Requirements
Linux with systemd, Python 3.9 or later, an existing non-root collector account, reviewed unit files and an existing runner lock file.

## Workflow
1. Prepare the private service and timer from the examples, preserving the exact daily schedule and runner.
2. Record their SHA256 digests in a private configuration. Configure the exact legacy cron line, comment marker, runner lock, unrelated timers to preserve and any old equivalent timer that must not also be active.
3. Run the non-mutating preflight:
   `python3 migrate_timer.py --config /path/to/private-config.json`
4. Review the configuration and authenticate locally for installation:
   `sudo python3 migrate_timer.py --config /path/to/private-config.json --apply`
5. Confirm the resulting timer is enabled and active, the matching cron line is commented, and unrelated timer definitions are unchanged.
6. Check the first actual scheduled run separately. Enabling a timer is not evidence that the collector has completed successfully.

The example JSON is intentionally incomplete and cannot be applied without replacing its placeholders and reviewing the real files. Never place real authentication settings or an original crontab in this public directory.

## Preserving cron semantics
The timer must use the reviewed daily calendar entries, zero randomized delay and `Persistent=false`. Thus installation or a reboot does not introduce an immediate catch-up run. The installer refuses to migrate close to a scheduled execution boundary or while the runner lock is held. Retry after the scheduled run finishes.

## Safety and recovery
- Unit filenames and non-root account names are validated.
- Reviewed unit hashes and the exact cron entry must match.
- An unexpected installed unit, duplicate runner cron, active legacy timer or protected root collector cron stops the operation.
- Backups are access-restricted and remain on the machine.
- The exact cron line is commented before the new timer is enabled.
- The installer rechecks cron content and unrelated timer definitions.
- On a failure it first stops the new timer, restores the previous unit definitions and restores only the affected cron entry while preserving concurrent unrelated changes.
- If the new timer cannot be stopped, it does not reactivate cron; manual recovery is required to avoid two schedulers.
- It does not add passwordless sudo access or transmit administrator credentials.

## Tests
`python3 -m unittest -v test_migrate_timer`

The 21 synthetic tests cover exact replacement, duplicate rejection, line endings, digest and symlink checks, daily cadence and catch-up protection, schedule-boundary exclusion, activation failure, rollback, concurrency and prior-state recovery. They use temporary files and a fake cron/systemd backend; no collector or notification is executed.

Actual application and private operational evidence must be recorded separately. Installation is not complete until the administrator command and post-install verification succeed.
