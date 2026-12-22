"""Bounded, short-lived successful-result reuse; never stores failures or logs keys."""
import json
import time
from collections import OrderedDict

def cached_request(request, log, clock=time.monotonic, ttl=60, max_entries=256, max_bytes=8388608):
    cache = OrderedDict()
    size = [0]
    counts = dict(hit=0, miss=0)
    def wrapped(url, params, *args, **kwargs):
        now = clock()
        for key in list(cache):
            if now-cache[key][0] >= ttl:
                size[0] -= cache.pop(key)[2]
        # Full parameters, including credentials, isolate identities only in memory.
        key = (url, json.dumps(params, sort_keys=True, ensure_ascii=True))
        if key in cache:
            counts['hit'] += 1
            cache.move_to_end(key)
            log('[API][CACHE_HIT] hit=%d miss=%d' % (counts['hit'], counts['miss']))
            return json.loads(cache[key][1])
        counts['miss'] += 1
        result = request(url, params, *args, **kwargs)
        encoded = json.dumps(result, ensure_ascii=True)
        length = len(encoded)
        if length <= max_bytes and max_entries > 0:
            while cache and (len(cache) >= max_entries or size[0]+length > max_bytes):
                size[0] -= cache.popitem(last=False)[1][2]
            cache[key] = (clock(), encoded, length)
            size[0] += length
        return result
    return wrapped
