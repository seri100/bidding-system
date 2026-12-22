import tempfile
import unittest
from pathlib import Path
from g2b_rate_limit import Gate, RateLimited, retry_seconds
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.now=[1000.0]
  self.path=Path(self.tmp.name)/'state.json'
  self.g=Gate(self.path,clock=lambda:self.now[0],sleeper=lambda d:self.now.__setitem__(0,self.now[0]+d))
 def tearDown(self): self.tmp.cleanup()
 def test_first_cooldown(self):
  self.assertEqual(self.g.limited('https://example.org/op?secret=x',None),900)
  with self.assertRaises(RateLimited):self.g.ready()
  self.assertNotIn('secret',self.path.read_text())
 def test_blocks_other_endpoint(self):
  self.g.limited('https://example.org/op',None)
  with self.assertRaises(RateLimited):self.g.before('https://example.org/other')
 def test_persistence(self):
  self.g.limited('https://example.org/op',None)
  with self.assertRaises(RateLimited):Gate(self.path,clock=lambda:self.now[0]).ready()
 def test_retry_after(self):
  self.assertEqual(self.g.limited('https://example.org/op','7200'),7200)
 def test_exponential(self):
  u='https://example.org/op'
  self.g.limited(u,None); self.now[0]+=901
  self.assertEqual(self.g.limited(u,None),1800)
  self.now[0]+=1801
  self.assertEqual(self.g.limited(u,None),3600)
 def test_other_success_does_not_clear(self):
  self.g.limited('https://example.org/op',None);self.g.success('https://example.org/other')
  with self.assertRaises(RateLimited):self.g.ready()
 def test_recovery(self):
  u='https://example.org/op';self.g.limited(u,None);self.now[0]+=901
  self.g.ready(u);self.g.success(u);self.g.ready()
  self.assertEqual(self.path.read_text(),'{}')
 def test_pacing(self):
  u='https://example.org/op';self.g.before(u);self.g.before(u)
  self.assertEqual(self.now[0],1001)
 def test_invalid_retry(self):
  for value in [None,'bad','nan','inf','-5']:
   self.assertEqual(retry_seconds(value,1000),0)
 def test_http_date(self):
  self.assertEqual(retry_seconds('Thu, 01 Jan 1970 01:00:00 GMT',1000),2600)
if __name__=='__main__':unittest.main()
