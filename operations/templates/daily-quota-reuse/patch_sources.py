"""Reproducible transforms for the reviewed HTTP429 collector version."""
import ast

def replace_one(source, old, new):
    if source.count(old)!=1: raise ValueError("Source precondition mismatch")
    result=source.replace(old,new)
    ast.parse(result)
    return result

def api02(source):
    return replace_one(source,
        ' request = _n_data_contextual_request(request)',
        ' from g2b_request_cache import cached_request\n request = cached_request(request, log)  # QUOTA_REUSE_V1: TTL60, bounded, process-local\n request = _n_data_contextual_request(request)')

def rate_gate(source):
    source=replace_one(source,'def limited(self, url, retry_after):','def limited(self, url, retry_after, minimum_delay=0):')
    return replace_one(source,
        'delay = max(min(3600, 900*2**(strikes-1)), retry_seconds(retry_after, now))',
        'delay = max(min(3600, 900*2**(strikes-1)), retry_seconds(retry_after, now), minimum_delay)')

def collector(source):
    return replace_one(source,
        '                wait = _api_rate_gate.limited(url, response.headers.get("Retry-After"))',
        '''                # DAILY_QUOTA_V1: official code22 blocks further attempts for this local day.
                from rate_limit_diagnostics import rate_limit_hint
                from datetime import timezone as _quota_tz
                _qnow = datetime.now(_quota_tz(timedelta(hours=9)))
                _qreset = (_qnow + timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0)
                _qminimum = (_qreset-_qnow).total_seconds() if rate_limit_hint(response) == "service_quota_hint" else 0
                wait = _api_rate_gate.limited(url, response.headers.get("Retry-After"), minimum_delay=_qminimum)''')
