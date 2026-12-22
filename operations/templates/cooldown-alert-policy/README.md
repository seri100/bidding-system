# Cooldown alert classification

Recognize only an isolated HTTP429 cooldown exit with return code 1, healthy NAS, a single matching fatal record and the known RateLimited traceback. Other errors, actual failed HTTP requests, timeout exits and multiple failures retain their alerts.

Integration in error_alert_monitor.main, immediately before the existing "if not args.test: notify_g2b_recovery(...)" block:

```python
from cooldown_alert_policy import cooldown_only
if not args.test and cooldown_only(locals().get("text", ""), args.return_code, bool(args.nas_ok)):
    print("[ALERT][RATE_LIMIT_WAIT] known cooldown; outage state retained")
    return 0
```

Place the helper beside the monitor. Back up the monitor first, verify the insertion point appears exactly once, syntax-check and replace atomically. Rollback restores the original monitor; no outage or collection state should be cleared.

Validation: nine synthetic tests passed; a previous real cooldown-only run was replayed in dry-run mode and produced only RATE_LIMIT_WAIT. No message was sent by the verification. The early return bypasses both failure and recovery messages, preserving the outstanding outage until a genuinely complete collection succeeds. Actual 429 failures and other errors remain reportable. Full collection recovery is still pending; this change does not claim recovery.

Run: python3 -m unittest -v test_cooldown_alert_policy
