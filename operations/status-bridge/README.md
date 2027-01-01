# Status bridge (staged, not deployed)

The bridge publishes only a small, allowlisted server health snapshot. It is separate from collection and sending. It never consumes commands from OneDrive, uploads raw logs, credentials, bids, attachments, IP addresses or recipients, or modifies an existing collector or calendar.

## Deployment gates

1. From an already authorized session, verify the target host, actual local user/home directory, existing service/timer/cron entries, lock usage, disk headroom, recovery status and pending work. Reuse equivalent existing scheduler entries; do not create a duplicate. Do not change any collection/send/NO_SEND path.
2. Use an explicit separate private rclone config and a dedicated remote called `bid-status-onedrive`. Check the actual target rclone version and its supported OneDrive settings. For a personal Microsoft account, test the app-folder delegated scope `Files.ReadWrite.AppFolder` and `offline_access` only, with a dedicated registered app; do not approve the default broad scopes. The authenticated provider metadata must identify the actual client, drive and app root, and the actual consent must match the intended scopes. A folder path restriction alone does not limit OAuth permissions. If rclone cannot discover/use the app root with these scopes, stop rather than expanding access; evaluate a dedicated Graph app-folder integration instead. The initial authorized Graph `GET /me/drive/special/approot` can create the app folder if absent, so do not issue it as a supposedly side-effect-free check prior to approval.
3. Use the same approved app identity and intended app root for both roles if the files are to be visible together, with independently authorized server credentials, not copied tokens. Keep these private, separate from other cloud/calendar config. Do not log token data, raw config, authorization URLs/codes or private IDs. Keep the config directory 0700 and dedicated rclone config 0600, owned by the actual service account. No real values belong in source control.
4. Review actual permitted service names and snapshot fields locally before any upload. Pin reviewed hostname/user, client/drive/app-root IDs from authenticated evidence. The config check is a guard on the declared settings, not evidence of actual scopes. Create the private state directory and verify ownership/mode before launching. No public sharing or Google Drive fallback.
5. First run as the actual unprivileged service user in local-only mode, after confirming the host/role. Inspect only the safe summary. Example: `python3 status_bridge.py --role A` (substitute the actual role). No upload yet.
6. Only after gates 1–5 and actual OAuth consent are confirmed, run publication with all required args, as the intended service user. The example systemd service below shows the complete arguments; the same args can be used for a single explicitly authorized manual trial before enabling its timer. Success requires exit 0 AND local publication receipt state `upload_readback_ok` with exact bytes/hash. Exit 75 is lock-busy, not an additional success; exits 1/2/3 or missing/unfinished receipt are unverified. Do not log the provider response or entire config. A successful server readback is not independent reader access.
7. Use a distinct publisher timer only after a successful manual trial and actual schedule/resource conflict review. Keep the existing collector schedule/recovery and all send paths unchanged. Current target is one publish per 10 minutes. Keep bounded attempts inside the script, no automatic service restart loop, and retry at the next scheduled time. Existing provider upload rights do not establish that an unattended independent reader is available. Independently read the intended private server file with authorized provider access; pin provider file and parent IDs, use the separate readiness validator, compare exact SHA-256/mtime with the server receipt, and reject stale (20 minutes or older), duplicate, missing or partial observations. Verify three distinct scheduled publications and readbacks per role, plus the next automatic execution following a safe non-disruptive failure test. A web login alone is not a server OAuth grant or proof of unattended reading.
8. Roll back the publisher only: disable/stop its verified timer; if an in-flight publish is ambiguous, first inspect the receipt and avoid duplicate execution. Preserve config, local status, existing cloud files and evidence. Restore only the publisher's previous own configuration if needed. Do not stop, recreate, or modify collectors, NAS, the calendar, or authentication for other apps.

### App-folder compatibility gate (2027-01-01)

The scope setting and root-folder setting alone do not establish backend compatibility. Upstream [issue #5826](https://github.com/rclone/rclone/issues/5826) remains open, and [PR #10729](https://github.com/rclone/rclone/pull/10729) proposing an explicit `app_folder` mode was opened on 2026-12-24 and is awaiting review at the time of this note. The author reports successful ID-based operations confined to an app folder in a personal OneDrive test, but also warns that previously granted broader scopes for a client ID can appear in a subsequent token. Neither observation is evidence for a target account or installed release. Use a dedicated app registration without wider historical grants, confirm actual delegated scope on initial issuance and refresh without exposing credentials, and check the installed supported release and app-root discovery. Do not install an unmerged patch on a production host. If the supported rclone release cannot satisfy those gates, evaluate the official [Graph app-folder pattern](https://learn.microsoft.com/en-us/graph/onedrive-sharepoint-appfolder) without widening authorization. Resolve the authorized special app root first (initial access may create it), then verify the confined writer and independent pinned-ID reader in the actual account; if ID routes fail, evaluate app-root-relative routes instead. Do not enable a timer before the actual scope, publication and independent reading gates pass.

The target files are `BidServerStatus-A/status.json` and `BidServerStatus-B/status.json` inside the verified private app folder. Update only those latest files; do not copy other data or delete cloud versions.

## Staged systemd reference (not an installation script)

These examples are for a system-level timer running under a verified existing local account whose home is actually `/home/<local-user>`. Adapt to the actual host and current systemd version before installation. Prefer the existing supported scheduling pattern if present. Do not enable a second status scheduler; system-level installation is only after the host and required admin authorization are confirmed. No commands below have been run on a target server.

The private directory `~/.config/bid-status-bridge/` contains dedicated `rclone.conf` and `publish.env`. Establish the private state directory `~/.local/state/bid-status-bridge/` before starting. Use owner-only permissions, no symlinks. Place the reviewed script under `~/.local/lib/bid-status-bridge/status_bridge.py`. Only nonsecret verified identifiers belong in `publish.env`; values stay local and must not be copied to the repository. The example is deliberately invalid until filled.

```ini
# Fill locally from verified identity and provider metadata. No tokens.
# This is deliberately invalid until all placeholders are replaced.
BID_STATUS_ROLE=UNSET
BID_STATUS_HOSTNAME=UNSET
BID_STATUS_DRIVE_ID=UNSET
BID_STATUS_APP_ROOT_ID=UNSET
BID_STATUS_CLIENT_ID=UNSET
```

Example `bid-status-bridge@.service`:
```ini
[Unit]
Description=Publish allowlisted server status snapshot (%i)
After=network-online.target

[Service]
Type=oneshot
User=%i
Environment=HOME=/home/%i
EnvironmentFile=/home/%i/.config/bid-status-bridge/publish.env
WorkingDirectory=/home/%i
ExecStart=/usr/bin/python3 /home/%i/.local/lib/bid-status-bridge/status_bridge.py --role ${BID_STATUS_ROLE} --publish --config /home/%i/.config/bid-status-bridge/rclone.conf --expected-hostname ${BID_STATUS_HOSTNAME} --expected-user %i --approved-drive-id ${BID_STATUS_DRIVE_ID} --approved-app-root-id ${BID_STATUS_APP_ROOT_ID} --approved-client-id ${BID_STATUS_CLIENT_ID}
TimeoutStartSec=360s
TimeoutStopSec=15s
KillMode=control-group
Restart=no
UMask=0077
Nice=10
IOSchedulingClass=idle
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ReadWritePaths=/home/%i/.config/bid-status-bridge /home/%i/.local/state/bid-status-bridge
StandardOutput=journal
StandardError=journal
```

Example `bid-status-bridge@.timer`:
```ini
[Unit]
Description=Scheduled server status snapshot (%i)

[Timer]
# Example phase only. Choose a nonconflicting phase on the actual host.
OnCalendar=*-*-* *:02/10:00
AccuracySec=1s
Persistent=true
Unit=bid-status-bridge@%i.service

[Install]
WantedBy=timers.target
```

The timer phase is only an example; choose nonconflicting actual phases per host, e.g. :02 or :07 modulo 10 minutes. Persistent catch-up can run after a missed interval and needs collision review. An active oneshot is not started again by the timer; the script's local lock protects against separate manual executions. The 360-second service timeout exceeds the bounded 120-second collection and two 100-second copy/readback limits plus remote validation, while remaining shorter than 10 minutes. Inspect the original timer list and choose appropriate offsets. Confirm effective unit configuration, timers and local receipt/journal, not just an exit code. Under the read-only filesystem protection, rclone OAuth refresh can only write the dedicated private configuration path; actual token refresh and read/write path behavior must be tested before enabling unattended operation.

## Verification status

- 2026-12-31: OneDrive replaces the previously planned Google Drive target. No Google Drive data migration, deletion, or calendar changes.
- The publisher has 23 isolated tests for explicit OneDrive destination, host/account/config guards, bounded calls and byte readback. Reader schema, freshness and receipt correspondence validation has 64 isolated tests. These are not evidence of real cloud or target-server behavior.
- The reference service/timer snippets above passed `systemd-analyze verify` in an isolated systemd 257 environment; both example calendar expressions passed `systemd-analyze calendar`. All required publisher CLI options were checked against the reviewed source. No target service was installed, enabled, started or rebooted. Actual service-account paths, systemd version, rclone/OAuth, token refresh, network, scheduled execution and independent reader remain unverified.

- 2026-12-31: `onedrive_read_candidate.py` adds a staged, transport-injected Graph metadata/content reader for the existing readiness validator: 48 isolated checks, covering pinned drive/app-root/role-folder/file identity, exact size, pre/post eTag and metadata consistency, stale or wrong-role payloads, deadlines and fail-closed transport errors. Run `python3 onedrive_read_candidate.py` in the status-bridge directory for the isolated tests. It does not implement OAuth, app-root creation, actual HTTP transport, credential storage or scheduled reading. The approved independent transport must enforce the documented GET-only, bounded, no-token-forwarding redirect contract. Verify the actual app-folder scopes, provider ownership and private access before binding IDs. Actual server receipt/hash correlation, private OneDrive read and three scheduled publications are still required.

- 2026-12-31: `onedrive_get_transport.py` provides a staged stdlib HTTPS GET-only transport candidate for the metadata reader. 68 isolated checks including both role payloads, fixed Graph paths, TLS context, separate approved download host, no Authorization on redirect, no retries on error, response sizes, timeout checks and malformed redirects. Run `python3 onedrive_get_transport.py` for the offline tests. Its redirect host set must be individually verified and supplied to the caller (documented personal OneDrive `*.files.1drv.com` form only; no arbitrary or automatic new host). It accepts only an already-authorized in-memory token and never obtains, renews, stores or logs one. No live network, account, credentials, app approval, transport activation or scheduled read has been tested. An external process timeout is required in addition to socket and monotonic checks (DNS/system stalls); the staged worker described below supplies the communication deadline, with separate outer supervision still required. Install/enable nothing until the independent authorized OAuth access, actual consent, pinned identity and privacy gates above have been verified.

- 2026-12-31: `status_readiness.py` adds `match_publication()` and `matched_publication_streak()` without changing the existing reader API. Pair each actual pinned-object read with the corresponding complete protected server receipt (`publication.json` or its matching journal record), including the same role, exact SHA-256, final `upload_readback_ok` state, distinct run ID and mutually consistent observation/mtime/receipt/read times. rclone may preserve the local file mtime; do not require it to equal the upload finish time. Observe each publication separately before overwrite; do not derive a receipt from the remotely read status file, pass the same run/hash repeatedly, or omit failed/missing reads from the ordered history. The 64 checks include 33 new isolated receipt/streak checks, and the existing 48 adapter and 68 transport checks still pass. A matched streak of three is only a necessary correspondence check; separately verify that the three real invocations came from the intended enabled timer, not manual runs, using actual systemd and protected journal evidence. Verify actual cloud identity, scope/privacy, unattended reads, recovery, and absence of effects on production before passing. No live server, cloud or OAuth verification was performed.

Official documentation: https://rclone.org/onedrive/ , https://rclone.org/remote_setup/ , https://learn.microsoft.com/en-us/graph/onedrive-sharepoint-appfolder , https://learn.microsoft.com/onedrive/developer/rest-api/concepts/permissions_reference?view=odsp-graph-online .


## One-session read-only deployment preflight

Before any server OAuth, installation or timer changes, reuse one existing authorized session per host and run the reviewed `deployment_preflight.py` with the already verified identity as the unprivileged intended user. For example, substitute the exact locally verified values in `python3 -B deployment_preflight.py --expected-host HOST --expected-user USER`. Do not run it on an unexpected host. It is a one-shot inventory, not a scheduler, publisher or repair tool; do not install a separate timer for it. It checks the intended identity, disk/load and relevant system **and user** systemd unit snapshots, including timer trigger/next-time properties. It also checks the installed rclone version and local backend help using `--config /dev/null`, and inspects only metadata and safe declaration counts/booleans from owner-private regular default and dedicated rclone config candidates. It does not display remote names, IDs, raw config, token values, arbitrary command lines or logs. Encrypted, non-private or ambiguous config is not treated as verified. Environment-specific config paths/overrides and timers outside the reviewed prefixes need separate local review; an unavailable user manager is not evidence that no user timers exist.

Keep the preflight output in the authorized private operational record, never publish it to GitHub or cloud status files. The 65-second bounded command budget limits local subprocess calls; enforce a separate remote session deadline. Exit 0 and OBSERVED_ONLY mean the expected host/user matched, not that all observations succeeded. Partial/unobserved manager data and absent/unknown rclone help need investigation. Even a declared app-folder scope is not proof of actual personal OneDrive OAuth consent or usable app-root permissions. This does not verify NO_SEND, live NAS synchronization, cron or hidden entry points, all timer conflicts, receipt history or actual cloud access. Reuse the existing SSH recovery probe and protected collector/receipt evidence for those independent gates. No target-server operation has been performed. Fifteen isolated tests cover the config privacy gate, no secret output, broad-scope declarations, identity mismatch, deadline, system/user manager and partial inventory, and the local backend help parser. Run `python3 -m unittest -v test_deployment_preflight.py` from the status-bridge directory. The same local backend-help call now includes the exact `--onedrive-app-folder` flag (`help_app_folder`: true/false with successful help, null if unobserved). A private dedicated config inspection reports `dedicated_app_folder_declared` (true/false for explicit boolean, null for missing/ambiguous/non-OneDrive) and `dedicated_root_folder_override_present` without exposing IDs. Use these observations to choose the next compatibility check within the existing session; they do not certify stable support, app-folder confinement or consent. The local rclone 1.60.1-DEV help displayed `access_scopes` and `root_folder_id` but not `app_folder`; target versions and the actual OAuth grant remain unverified. No publisher behavior, service or timer was changed.

## Bounded independent read worker (staged, 2027-01-01)

`onedrive_bounded_read.py` wraps the reviewed GET-only adapter and transport in one reviewed Linux child process per role/read. After independently verifying actual consent, account/owner/privacy and pinned IDs/hosts, a trusted caller can invoke `read_bounded(binding, approved_download_hosts, access_token)` with an already-authorized in-memory token. Never place it on a command line, in shell history, in environment variables, in a repository or in logs. The child receives the bounded input only through its private stdin pipe, uses a minimal environment and disables its own core dumps. It sends the schema-checked observation through the private stdout pipe; the parent rechecks freshness and schema and returns the original validated bytes in a private in-memory `Observation` for `match_publication()`, without issuing a second content request. Do not log/print the observation or raw pipe data. UNVERIFIED has no accepted observation; STALE and PARTIAL are not a successful publication or a healthy collector.

The adapter still allows at most 30 seconds of checks, each request at most 10 seconds. The parent allows 35 seconds for worker communication, signals only its own worker after timeout, and allows up to two seconds to finish pipe handling and confirm exit. If exit is unconfirmed, the result includes the child PID; do not start another read until that process is reconciled (do not blindly signal a reused PID). OS-level process creation or uninterruptible kernel stalls and caller-side authentication remain outside this deadline, so impose a separate outer orchestration deadline. See the [Python subprocess documentation](https://docs.python.org/3/library/subprocess.html#subprocess.Popen.communicate). No new timer, retry, OAuth acquisition/refresh, provider writes, or SMS path is included. No child is launched on unsupported platforms or invalid inputs.

Run `python3 -B onedrive_bounded_read.py` for 24 isolated checks. They include A/B original-byte and receipt correspondence, stale and changed-item rejection, malformed worker output, actual local sleeping child timeout/exit, and a simulated unconfirmed exit. The prior transport (68), metadata adapter (48) and readiness (64) checks were rerun. No actual DNS/HTTPS/OneDrive/target-server call, grant, receipt, timer or end-to-end independent scheduled verification occurred. The source is staged, not deployed, and cannot establish the publisher's identity or service health.


## Current inventory and OAuth prerequisite (2027-01-01)

The inventory collector now merges the system unit-file inventory with the loaded
unit inventory and discovers the actual configured service target of each
allowlisted timer. Uninstantiated templates are not execution targets and are
excluded; a concrete service instance is retained even when it is not currently
loaded. Failed, missing, unknown or unexpected target observations remain partial.
The producer and readiness validator recognize the exact systemd
`SubState=start` observed during normal activation without treating it as a
successful collector run. The exception applies to that field only, not to other
state fields. The isolated producer suite is now 33 tests and the readiness
suite 66 checks. A local collection validated with synthetic provider object IDs
tests the status schema only, not an authenticated OneDrive read, a publication,
or collector integrity. Keep target-specific observations in the authorized
private operational record.

For the Graph alternative, first establish an existing authorized Entra app
registration environment. Microsoft's
[app registration quickstart](https://learn.microsoft.com/en-us/entra/identity-platform/quickstart-register-app)
lists an active Azure subscription, an appropriate developer role and a tenant
as prerequisites. A successful personal OneDrive web sign-in alone is not
evidence of these prerequisites. Use a dedicated registration supporting
personal Microsoft accounts only; avoid reusing any registration with broader
historical consent. Record the application client ID locally after verifying its
identity and configure just the approved delegated app-folder permission. Do not
create a subscription, change tenant policy or broaden permissions to unblock
this work.

Microsoft's [device authorization flow](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-device-code)
supports the `consumers` authority and requires the registered client ID. Prefer
a supported authentication library (MSAL) when compatible with the actual
server runtime. Start an interactive device authorization request only when the
account owner is ready, with the dedicated app and explicit
`Files.ReadWrite.AppFolder` and `offline_access` requested. Follow the
provider's polling interval and expiry, stop on denial/expiry, and do not
forward codes, tokens or authorization responses to logs or messages. Check the
actual granted Graph scopes in the provider token response on initial issuance
and refresh; do not assume that requested scopes equal granted scopes, or that
the opaque consumer access token can be decoded as a JWT. Reject broader Graph
permissions. `offline_access` must be requested for refresh; require working
refresh capability rather than assuming it from the presence of a scope string.
See [scope documentation](https://learn.microsoft.com/en-us/entra/identity-platform/scopes-oidc).
Server A and B and the independent reader need separately verified authorized
access; do not copy one host's credential cache to another. Only after verifying
actual consent and ownership/privacy of the authorized app root should the
fixed role-folder and file bindings be established, with no upload outside
those bindings. Do not enable a publisher timer before actual confined
publication/readback and independent reading are demonstrated. No registration,
OAuth grant, refresh, or live cloud access is claimed by this note.
