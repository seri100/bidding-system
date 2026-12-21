# B-server unattended validation and recovery plan

Status on 2026-12-21 KST: prepared only. Installation and recovery tests have not been completed because no authorized remote path was reachable during this run.

## First connected-session inventory

Record the following read-only evidence before changing any configuration.

- Host identity, current user and boot time
- Installed systemd units and timers for all five collectors and NAS synchronization
- Exact `ExecStart`, NO_SEND environment, timeouts, restart policy and lock files
- User crontab and system cron entries to detect duplicate schedulers
- Latest run IDs, logs, output manifests and NAS synchronization result
- Disk space, mount status, network reachability, SSH and Tailscale status
- Existing backups and rollback commands

## Reuse and design rules

- Reuse the existing systemd services, timers, flock locks and synchronization service where they meet the requirements.
- Do not create a parallel scheduler for an existing job.
- Keep production on A until an agency passes integrity review.
- Store an atomic run record containing start, finish, run ID, agency, notice/revision checkpoint, evidence path and PASS, FAIL or UNKNOWN.
- Resume from persisted checkpoints after service restart or reboot. Reprocessing must be idempotent and NO_SEND.
- Use bounded timeouts and bounded exponential backoff. Retry again on the next scheduled run after the bound is reached.
- Prevent concurrent agency runs and stale-lock deadlocks.
- Check disk, required mounts, network and collector health before running.
- Detect stale executions and timer failures without unbounded rapid restart.
- Keep credentials, contact details, official source data and delivery history out of GitHub and NAS diagnostic summaries.

## Required non-disruptive tests

1. Baseline scheduled NO_SEND run and atomic checkpoint write.
2. End the remote terminal while the server-side job continues.
3. Simulate a temporary network failure without weakening the firewall or SSH configuration.
4. Interrupt a validation run after a durable checkpoint, then verify idempotent resume.
5. Exercise one bounded failure and next-schedule retry.
6. Verify NAS synchronization and that no notification was sent.
7. Confirm three consecutive integrity-valid runs for each agency.
8. Consider a reboot test only after non-disruptive recovery is proven and rollback is documented.

## Remote access note

Desktop Commander Launcher officially supports managed automatic startup on Windows and macOS after user sign-in. The official Linux build is still described as needing more testing and the desktop Launcher does not provide pre-login server startup. Therefore it is not treated as a proven unattended B-server path. Existing Tailscale and SSH remain the primary server administration path. No existing access route should be removed.
