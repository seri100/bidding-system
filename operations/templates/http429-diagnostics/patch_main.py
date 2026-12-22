"""Apply only to the reviewed persistent-cooldown version of request_items."""
import ast
def transform(source):
    if 'RATE_LIMIT_DIAGNOSTICS_V1' in source:
        raise ValueError('Already patched')
    old = '                log("[API][RATE_LIMIT] cooldown=%ss; pending window retained" % wait)'
    new = '''                # RATE_LIMIT_DIAGNOSTICS_V1: hints only; never log raw body/headers.
                from rate_limit_diagnostics import rate_limit_hint, retry_after_kind
                log("[API][RATE_LIMIT] cooldown=%ss hint=%s retry_after=%s; pending window retained" %
                    (wait, rate_limit_hint(response), retry_after_kind(response)))'''
    early = '            _api_rate_gate.success(url)\n            payload = response.json()'
    late = '            items = _items_from_json(payload)\n        except requests.exceptions.RequestException'
    for fragment in (old,early,late):
        if source.count(fragment) != 1: raise ValueError('Source precondition mismatch')
    source = source.replace(old,new).replace(early,'            payload = response.json()')
    source = source.replace(late,'            items = _items_from_json(payload)\n            _api_rate_gate.success(url)  # clear only after a valid API result\n        except requests.exceptions.RequestException')
    ast.parse(source)
    return source
