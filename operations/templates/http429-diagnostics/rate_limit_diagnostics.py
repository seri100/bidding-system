"""Allow-listed diagnostic hints. Never return response text or header values."""
def rate_limit_hint(response):
    try:
        body = str(response.text)[:8192].upper()
    except Exception:
        body = ''
    if 'LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR' in body:
        return 'service_quota_hint'
    if 'DAILY' in body and ('QUOTA' in body or 'LIMIT' in body):
        return 'daily_quota_hint'
    if 'TOO MANY REQUESTS' in body or 'RATE LIMIT' in body:
        return 'request_rate_hint'
    return 'unspecified_429'

def retry_after_kind(response):
    value = response.headers.get('Retry-After')
    if value is None:
        return 'absent'
    from g2b_rate_limit import retry_seconds
    return 'valid' if retry_seconds(value, 0) > 0 else 'zero_or_invalid'
