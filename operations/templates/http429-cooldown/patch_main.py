"""Reproducible source transform; caller must back up and lock the collector."""
import ast

def transform(source):
    if 'RATE_LIMIT_GATE_V1' in source:
        raise ValueError('Already patched; review rather than applying twice')
    old = '            response = requests.get(url, params=params, timeout=timeout)\n            response.raise_for_status()'
    new = '''            # RATE_LIMIT_GATE_V1: persistent cooldown; never retry HTTP429 immediately.
            _api_rate_gate.before(url)
            response = requests.get(url, params=params, timeout=timeout)
            if response.status_code == 429:
                wait = _api_rate_gate.limited(url, response.headers.get("Retry-After"))
                log("[API][RATE_LIMIT] cooldown=%ss; pending window retained" % wait)
                response.raise_for_status()
            response.raise_for_status()
            _api_rate_gate.success(url)'''
    anchor = '# AUTO_RECOVERY_20261110\ndef request_items'
    key = '    api_key = load_api_key()\n    #'
    condition = '            if not transient or attempt == 3:'
    for item in (old, anchor, key, condition):
        if source.count(item) != 1:
            raise ValueError('Source precondition mismatch')
    source = source.replace(old, new)
    source = source.replace(condition, '            if status == 429 or not transient or attempt == 3:', 1)
    source = source.replace(anchor, 'from g2b_rate_limit import Gate as _RateGate\n_api_rate_gate = _RateGate(Path(__file__).resolve().parent / "state" / "g2b_http429.json")\n\n' + anchor)
    source = source.replace(key, '    _api_rate_gate.ready()  # Fail closed before refresh/list calls while rate-limited.\n    api_key = load_api_key()\n    #', 1)
    ast.parse(source)
    return source
