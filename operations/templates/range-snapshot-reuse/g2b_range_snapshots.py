"""Bounded process-local snapshots of complete range-based supplemental groups."""
import json
from collections import OrderedDict

class RangeSnapshots:
    def __init__(self, max_entries=16, max_bytes=8388608):
        self.cache = OrderedDict()
        self.size = 0
        self.max_entries = max_entries
        self.max_bytes = max_bytes

    def key(self, query):
        if (str(query.get('inqryDiv')) != '1' or query.get('bidNtceNo')
                or not query.get('inqryBgnDt') or not query.get('inqryEndDt')):
            return None
        return json.dumps(query, sort_keys=True, ensure_ascii=True)

    def get(self, query):
        key = self.key(query)
        if key not in self.cache:
            return None
        self.cache.move_to_end(key)
        return [{tuple(pair[0]): pair[1] for pair in group}
                for group in json.loads(self.cache[key])]

    def put(self, query, groups, notice_fallback=False):
        key = self.key(query)
        if key is None or notice_fallback:
            return
        encoded = json.dumps([[[list(k), v] for k,v in g.items()] for g in groups], ensure_ascii=True)
        length = len(encoded)
        if length > self.max_bytes or self.max_entries < 1:
            return
        if key in self.cache:
            self.size -= len(self.cache.pop(key))
        while self.cache and (len(self.cache)>=self.max_entries or self.size+length>self.max_bytes):
            self.size -= len(self.cache.popitem(last=False)[1])
        self.cache[key] = encoded
        self.size += length
