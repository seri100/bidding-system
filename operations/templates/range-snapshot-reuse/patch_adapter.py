import ast
def transform(source):
    if 'RANGE_SNAPSHOTS_V1' in source: raise ValueError('Already patched')
    edits=[
      (' cache = {}\n notice_cache = {}',' from g2b_range_snapshots import RangeSnapshots\n range_snapshots = RangeSnapshots()  # RANGE_SNAPSHOTS_V1\n cache = {}\n notice_cache = {}'),
      ('  if token in cache: return cache[token]\n  groups = []',
       '  if token in cache: return cache[token]\n  snapshot = range_snapshots.get(query)\n  if snapshot is not None:\n   log("[API02][RANGE_CACHE_HIT] complete supplemental snapshot reused")\n   return snapshot\n  groups = []'),
      ('  cache[token] = groups\n  return groups','  range_snapshots.put(query, groups, notice_fallback=prefer_notice[0])\n  cache[token] = groups\n  return groups')]
    for old,new in edits:
        if source.count(old)!=1: raise ValueError('Source precondition mismatch')
        source=source.replace(old,new)
    ast.parse(source)
    return source
