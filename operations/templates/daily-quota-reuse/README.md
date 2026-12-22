# Daily quota handling and repeated-query suppression

The official portal defines LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR (22) as exceeding the daily service allowance, distinct from per-second limit code23:
https://www.data.go.kr/tcs/dss/selectErrCodePopupView.do

The existing allow-listed response detector matched that exact daily-quota error. Account-specific allowance and total usage require authenticated portal access and were not inspected.

Changes:
- Successful identical requests are reused in process memory for at most 60 seconds, bounded to 256 entries and 8 MiB.
- Full URL and parameters isolate requests, including page, time range, notice order and credential identity. No cache keys or payloads are logged or persisted.
- Responses are copied on cache hits. Exceptions are never cached.
- Each scheduled process starts fresh. Existing supplemental completeness and failure propagation remain enforced.
- Confirmed daily-quota responses postpone further requests until at least 00:05 Asia/Seoul on the following calendar day, honoring any longer Retry-After. This is a conservative retry policy, not a guarantee that the provider resets then.
- Pending collection windows and send deduplication are retained.

Under the collector lock, back up the three reviewed source files, install g2b_request_cache.py, apply the matching functions in patch_sources.py, syntax-check and replace atomically. api02 transforms the adapter, rate_gate the cooldown helper, collector the entry point. Roll back source backups under the same lock; do not reset pending/success state or delete active cooldown records.

Validation: 31 combined unit tests passed, plus isolated checks for daily minimum delay versus longer Retry-After and actual adapter integration. With two synthetic industry lists sharing a date range, detail transport requests fell from eight to four; this is a fixture result, not a production reduction estimate. No live API call was made during this verification. Real backfill and downstream recovery remain pending API quota availability.
