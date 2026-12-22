import unittest
from rate_limit_diagnostics import rate_limit_hint, retry_after_kind
class Response:
 def __init__(self,text='',headers=None):self.text=text;self.headers=headers or {}
class Tests(unittest.TestCase):
 def test_service(self):
  self.assertEqual(rate_limit_hint(Response('LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR token=secret')),'service_quota_hint')
 def test_daily(self):
  self.assertEqual(rate_limit_hint(Response('daily quota exceeded')),'daily_quota_hint')
 def test_rate(self):
  self.assertEqual(rate_limit_hint(Response('Too Many Requests')),'request_rate_hint')
 def test_unknown(self):
  self.assertEqual(rate_limit_hint(Response('private identity token=secret')),'unspecified_429')
 def test_header(self):
  for value,expected in [(None,'absent'),('120','valid'),('nonsense secret','zero_or_invalid'),('0','zero_or_invalid')]:
   self.assertEqual(retry_after_kind(Response(headers={} if value is None else {'Retry-After':value})),expected)
