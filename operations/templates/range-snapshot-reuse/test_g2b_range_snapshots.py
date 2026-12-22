import unittest
from g2b_range_snapshots import RangeSnapshots
class Tests(unittest.TestCase):
 def setUp(self):
  self.q=dict(inqryDiv=1,inqryBgnDt='202601010000',inqryEndDt='202601010100',serviceKey='synthetic')
  self.g=[{('SYNTHETIC','000'):[{'x':1}]}]
 def test_roundtrip(self):
  c=RangeSnapshots();c.put(self.q,self.g);self.assertEqual(c.get(self.q),self.g)
 def test_copy(self):
  c=RangeSnapshots();c.put(self.q,self.g);c.get(self.q)[0][('SYNTHETIC','000')][0]['x']=2
  self.assertEqual(c.get(self.q),self.g)
 def test_fallback(self):
  c=RangeSnapshots();c.put(self.q,self.g,True);self.assertIsNone(c.get(self.q))
 def test_notice(self):
  c=RangeSnapshots();q=dict(self.q,inqryDiv=2,bidNtceNo='SYNTHETIC');c.put(q,self.g);self.assertIsNone(c.get(q))
 def test_keys(self):
  c=RangeSnapshots();c.put(self.q,self.g)
  for field in ['serviceKey','inqryEndDt','inqryBgnDt','type']:
   self.assertIsNone(c.get(dict(self.q,**{field:'different'})))
 def test_bounds(self):
  c=RangeSnapshots(max_entries=1);c.put(self.q,self.g);c.put(dict(self.q,type='json'),self.g);self.assertIsNone(c.get(self.q))
  c=RangeSnapshots(max_bytes=1);c.put(self.q,self.g);self.assertIsNone(c.get(self.q))
 def test_empty(self):
  c=RangeSnapshots();c.put(self.q,[{}, {}, {}, {}]);self.assertEqual(c.get(self.q),[{}, {}, {}, {}])
