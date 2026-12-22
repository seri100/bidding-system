import ast
def transform(source):
    if 'API_PHYSICAL_CALL_V1' in source: raise ValueError('Already patched')
    old='            response = requests.get(url, params=params, timeout=timeout)'
    new='''            # API_PHYSICAL_CALL_V1: after cooldown/pacing, immediately before transport.
            from urllib.parse import urlsplit as _metric_urlsplit
            log("[API][PHYSICAL_CALL] op=%s page=%s attempt=%s request_id=%s" %
                (_metric_urlsplit(url).path.rsplit("/", 1)[-1], page, attempt, request_id))
            response = requests.get(url, params=params, timeout=timeout)'''
    if source.count(old)!=1: raise ValueError('Source precondition mismatch')
    source=source.replace(old,new)
    ast.parse(source)
    return source
