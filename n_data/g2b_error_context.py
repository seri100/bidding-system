"""Preserve the actual failed G2B endpoint without logging request secrets.

Python 3.7 compatible. Exceptions are re-raised unchanged, so retry and backfill
classification keep working. Query strings, credentials and raw exception text
are never included in the collection failure detail.
"""
from functools import wraps
from urllib.parse import urlsplit, urlunsplit


def endpoint_url(url):
    try:
        parsed = urlsplit(str(url))
        if parsed.scheme not in ('http', 'https') or not parsed.hostname:
            return '-'
        host = parsed.hostname
        if ':' in host:
            host = '[' + host + ']'
        if parsed.port is not None:
            host += ':' + str(parsed.port)
        return urlunsplit((parsed.scheme, host, parsed.path, '', ''))
    except (TypeError, ValueError):
        return '-'


def _page(value):
    value = str(value)
    return value if value.isdigit() and len(value) <= 10 else '-'


def contextual_request(request):
    if getattr(request, '_n_data_failure_context', False):
        return request

    @wraps(request)
    def wrapped(url, params, *args, **kwargs):
        try:
            return request(url, params, *args, **kwargs)
        except Exception as exc:
            # An inner adapter's endpoint takes precedence over an outer caller.
            if not getattr(exc, '_n_data_failed_url', None):
                exc._n_data_failed_url = endpoint_url(url)
                exc._n_data_failed_page = _page(params.get('pageNo', '-') if isinstance(params, dict) else '-')
            raise

    wrapped._n_data_failure_context = True
    return wrapped


def collection_failure_detail(error, caller_url, caller_page):
    actual_url = endpoint_url(getattr(error, '_n_data_failed_url', None) or caller_url)
    actual_page = _page(getattr(error, '_n_data_failed_page', caller_page))
    status = getattr(getattr(error, 'response', None), 'status_code', None)
    if not isinstance(status, int) or isinstance(status, bool) or not 100 <= status <= 599:
        status = '-'
    detail = 'page=%s url=%s error=%s status=%s' % (
        actual_page, actual_url, type(error).__name__, status)
    caller_url = endpoint_url(caller_url)
    caller_page = _page(caller_page)
    if (actual_url, actual_page) != (caller_url, caller_page):
        detail += ' caller_url=%s caller_page=%s' % (caller_url, caller_page)
    return detail
