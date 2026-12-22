"""Persistent HTTP 429 cooldown. Python 3.7 compatible; no query strings stored."""
import fcntl
import json
import math
import os
import time
from pathlib import Path
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

class RateLimited(Exception):
    pass

def endpoint(url):
    p = urlsplit(url)
    return p.hostname + p.path

def retry_seconds(value, now):
    try:
        delay = float(value)
        return max(0.0, delay) if math.isfinite(delay) else 0.0
    except (TypeError, ValueError):
        try:
            return max(0.0, parsedate_to_datetime(value).timestamp() - now)
        except (TypeError, ValueError, OverflowError):
            return 0.0

class Gate:
    def __init__(self, path, clock=time.time, sleeper=time.sleep):
        self.path = Path(path)
        self.clock = clock
        self.sleep = sleeper
        self.last = None

    def update(self, callback):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(str(self.path)+'.lock', 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            data = json.loads(self.path.read_text()) if self.path.exists() else {}
            result = callback(data)
            tmp = str(self.path)+'.tmp'
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w') as out:
                json.dump(data, out)
            os.replace(tmp, str(self.path))
            return result

    def ready(self, url=None):
        now = self.clock()
        def check(data):
            entries = [data.get(endpoint(url), {})] if url else list(data.values())
            until = max([float(e.get('until', 0)) for e in entries] or [0])
            if until > now:
                raise RateLimited('HTTP429 cooldown remaining=%ds' % math.ceil(until-now))
        self.update(check)

    def before(self, url):
        self.ready()
        now = self.clock()
        if self.last is not None:
            self.sleep(max(0.0, 1.0-(now-self.last)))
        self.last = self.clock()

    def limited(self, url, retry_after):
        now = self.clock()
        def record(data):
            key = endpoint(url)
            old = data.get(key, {})
            strikes = min(10, int(old.get('strikes', 0))+1)
            delay = max(min(3600, 900*2**(strikes-1)), retry_seconds(retry_after, now))
            data[key] = dict(strikes=strikes, until=max(float(old.get('until',0)),now+delay))
            return math.ceil(data[key]['until']-now)
        return self.update(record)

    def success(self, url):
        self.update(lambda data: data.pop(endpoint(url), None))
