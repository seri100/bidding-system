import unittest
from cooldown_alert_policy import cooldown_only
class Tests(unittest.TestCase):
 def setUp(self):
  self.text='[FATAL] RateLimited: HTTP429 cooldown remaining=837s\ng2b_rate_limit.RateLimited: HTTP429 cooldown remaining=837s\nEND (RET=1 NAS_OK=1)'
 def test_expected(self): self.assertTrue(cooldown_only(self.text,1,True))
 def test_actual_failure(self): self.assertFalse(cooldown_only(self.text+'\n[API][REQUEST_FAILED] status=429',1,True))
 def test_unrelated(self): self.assertFalse(cooldown_only(self.text+'\nValueError: broken',1,True))
 def test_nas(self): self.assertFalse(cooldown_only(self.text,1,False))
 def test_no_success(self): self.assertFalse(cooldown_only(self.text,0,True))
 def test_timeout(self): self.assertFalse(cooldown_only(self.text,124,True))
 def test_multiple(self): self.assertFalse(cooldown_only(self.text+'\n[FATAL] other',1,True))
 def test_no_trace(self): self.assertFalse(cooldown_only('[FATAL] RateLimited: HTTP429 cooldown remaining=837s',1,True))
 def test_completed(self): self.assertFalse(cooldown_only(self.text+'\n[COLLECTION][COMPLETE]',1,True))
