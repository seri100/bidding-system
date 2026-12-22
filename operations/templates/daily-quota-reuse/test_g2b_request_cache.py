import unittest
from g2b_request_cache import cached_request
class Tests(unittest.TestCase):
 def setUp(self):
  self.calls=[];self.now=[0]
  def request(u,p,**kw):self.calls.append((u,p.copy()));return [{'value':1}]
  self.request=request
 def make(self,**kw):return cached_request(self.request,lambda s:None,clock=lambda:self.now[0],**kw)
 def test_repeat(self):
  c=self.make();c('u',{'page':1});c('u',{'page':1});self.assertEqual(len(self.calls),1)
 def test_copy(self):
  c=self.make();a=c('u',{});a[0]['value']=9;self.assertEqual(c('u',{})[0]['value'],1)
 def test_expire(self):
  c=self.make();c('u',{});self.now[0]=60;c('u',{});self.assertEqual(len(self.calls),2)
 def test_isolate(self):
  c=self.make()
  for p in [{'serviceKey':'a'},{'serviceKey':'b'},{'page':2}]:c('u',p)
  self.assertEqual(len(self.calls),3)
 def test_fail(self):
  calls=[]
  def fail(*a):calls.append(1);raise ValueError()
  c=cached_request(fail,lambda s:None)
  for _ in range(2):
   with self.assertRaises(ValueError):c('u',{})
  self.assertEqual(len(calls),2)
 def test_evict(self):
  c=self.make(max_entries=1);c('u',{});c('v',{});c('u',{});self.assertEqual(len(self.calls),3)
 def test_size(self):
  c=self.make(max_bytes=1);c('u',{});c('u',{});self.assertEqual(len(self.calls),2)
