# Persistent HTTP 429 protection

Python 3.7-compatible cooldown helper and reproducible collector source transform.

- Honor Retry-After seconds or HTTP date without shortening the server's requested delay.
- Otherwise back off for 15, 30, then 60 minutes on repeated 429s.
- Store cooldown state atomically under a file lock, without URL queries or credentials.
- Check cooldown before the collection run and each request; do not transmit immediate retries after a 429.
- Pace requests at one second per process. Existing production process locking remains required.
- Preserve pending collection windows, failure propagation and existing send deduplication. A skipped or incomplete collection must never advance its success watermark.
- One endpoint succeeding must not clear another endpoint's cooldown.

## Apply and rollback
Review the source preconditions in patch_main.py. Under the existing collector run lock, back up the collector and place g2b_rate_limit.py beside it. Call transform(original_source), compile the result, and replace the collector atomically only after the tests pass. The collector must already import pathlib.Path and use the matching request_items/main implementation. No credentials, network or scheduler settings are changed.

Run python3 -m unittest -v test_g2b_rate_limit. Ten tests cover persisted state, Retry-After, date parsing, escalation, recovery, cross-endpoint suppression, secret exclusion and request pacing. An additional isolated integration check against the actual request function and synthetic HTTP transport verified that a 429 produces exactly one transport request and a subsequent call produces zero.

Observed application: source and syntax validation passed; live 429 opened the persistent cooldown; a subsequent live collector invocation stopped before refresh/list network calls and retained its pending window. Recovery and complete backfill were not yet verified at publication. Operational records remain private.

Rollback under the same run lock: restore the reviewed source backup. Keep the pending window and success watermark intact. Do not delete active cooldown state just to force extra requests.

## Recovery acceptance
Wait for cooldown expiry and use the normal locked collector. Check complete list/detail retrieval for the retained period, pending-window clearance only after success, success watermark advancement, output and calendar/send processing with existing deduplication. A network timeout or persistent 429 means recovery remains pending. Do not bypass API limits with other credentials, IP addresses or parallel retries.
