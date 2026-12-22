# B direct remote-agent recovery

## Test result — 2026-12-22 KST

The installed B remote-agent recovery path was tested while every collector was inactive.

- The running agent main process was terminated once.
- The device went offline as expected.
- systemd restarted the existing service after its bounded 90-second delay.
- The main PID changed and the restart counter increased from 2 to 3.
- The same device returned online; no reinstall or duplicate scheduler was created.
- No collector process was stopped.
- NAS synchronization completed successfully after recovery.
- No reboot or user authentication was required.

Detailed device identifiers and internal connection data remain only in the authorized internal operations evidence.