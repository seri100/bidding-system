# Safe HTTP429 diagnostic hints

An allow-listed hint extractor emits only fixed categories: service_quota_hint, daily_quota_hint, request_rate_hint or unspecified_429. These are text-based hints, not authoritative quota diagnoses. Retry-After is logged only as absent, valid or zero_or_invalid. No response text, header contents, URL queries or credentials are emitted.

The reproducible source transform adds these hints to the next ordinary 429 response and moves cooldown reset until after valid JSON, successful API resultCode and item parsing. An HTTP 200 containing an API error must not reset repeated-limit history.

Deploy under the existing collector lock: back up the collector, install the helper beside it, call transform(original_source), syntax-check and atomically replace. Preconditions must match exactly. Rollback restores that backup; leave collection pending/success state intact.

Five helper tests passed; the combined cooldown and alert suite passed 24 tests. An isolated actual-request-function check with a synthetic transport confirmed that HTTP200/API-error preserves cooldown history and a valid API success clears it. No live API request was made by this verification. Recovery remains pending until full backfill and downstream processing are verified. Operational state and records remain private.
