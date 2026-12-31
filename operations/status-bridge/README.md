# Status bridge (staged, not deployed)
 
Read-only health snapshot, deliberately separate from collection and sending. The script never consumes instructions from Google Drive. It only exports allowlisted service metadata, disk/uptime and a small notice health summary; never raw logs, credentials, bids, attachments, IP addresses or recipients.
 
1. Verify the target host, existing timers and recovery settings. Do not recreate or restart active collector services. Deploy the reviewed script privately under the intended service user.
2. Run `python3 status_bridge.py --role A` or `--role B` and inspect only the safe snapshot at `~/.local/state/bid-status-bridge/status.json`.
3. Configure a dedicated rclone remote named `bid-status` using Google Drive's `drive.file` scope (rclone-created files only). Follow the headless authorization documentation if needed; keep OAuth tokens local, do not copy them to chat or source control. Do not reuse calendar credentials. Verify the destination account. The script creates separate status file paths for each role under its own rclone-created folder.
4. Run `python3 status_bridge.py --role A --publish` (or B). Success requires actual upload and exact readback. Confirm that the intended authorized Drive reader can independently retrieve the resulting file. If file-scope permissions prevent access, resolve without broadening Drive access by default.
5. Register a distinct 10-minute timer or cron under the correct user only after the manual check; ensure persistent execution after reboot, no duplicate registrations, bounded runtime and no raw credential logging. Use the existing systemd recovery mechanisms for collector services; this status bridge is not a collector recovery daemon. Treat a missing, stale, or unreadable snapshot as UNVERIFIED, not healthy.
6. Confirm three scheduled uploads, service stability, no changes to collector/send state, and safe rollback. To roll back, remove only the status bridge's scheduler entry (not existing collectors or data). Retain the local snapshot for inspection.
 
Official docs: https://rclone.org/drive/ and https://rclone.org/remote_setup/. Tests performed with local mock systemctl/rclone; actual server/OAuth/Drive and boot recovery tests are outstanding.
