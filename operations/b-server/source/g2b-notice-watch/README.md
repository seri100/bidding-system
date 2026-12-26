# G2B operator notice watcher (read-only)
2026-12-26: B server Chrome sandboxed headless browser verified. The watcher is independent of the bid collectors and never calls bid APIs or sends alerts. Official source: https://www.g2b.go.kr/ehelpdesk/R23AB00000134L_01/
 
Requirements: stable Google Chrome installed from the official package, Python with Selenium, working ChromeDriver/Selenium Manager and browser sandbox. Do not disable the sandbox. Deploy watch.py to ~/g2b-notice-watch/ (private directory); run with the existing collector virtual environment:
 
```sh
~/bid-collectors-staging/.venv/bin/python -u ~/g2b-notice-watch/watch.py --force
```
 
User crontab entry (normal hourly run; checks twice per hour, skips if the prior recent-coverage run started within 45 minutes, retries failures):
 
```cron
13,43 * * * * /usr/bin/timeout 600s /home/bidadmin/bid-collectors-staging/.venv/bin/python -u /home/bidadmin/g2b-notice-watch/watch.py > /home/bidadmin/g2b-notice-watch/scheduled.log 2>&1 # G2B_NOTICE_WATCH_V1
```
 
Use status.json for health and freshness, state.json for verified details and events.json for observed ID/fingerprint changes. A file lock prevents overlapping runs. Inspect recent_7d_covered and status; partial/incomplete/stale status is not proof of no change. The older 45-day keyword sweep is bounded to ten pages and daily detail refresh for already verified older notices. Attachment listing metadata is not verification of the actual attachment bytes or contents. On a site UI change, repair selectors and verify notice identity before using data. The separate hourly ChatGPT procurement monitor reads stored evidence and reviews material impact; existing API/data portal and agency web checks remain in place. No changes to bid send, calendar, or collector configuration.
 
Rollback: delete only the crontab entry containing G2B_NOTICE_WATCH_V1, retaining existing entries and evidence. Revert the added B-server read-only supplement in the existing monitoring task if needed. Do not publish runtime state, logs, or credentials.
