import os,sys,tempfile,unittest
sys.path.insert(0,os.path.join(os.path.dirname(__file__),'..'))
from app import Store
class T(unittest.TestCase):
 def test_waitlist_and_key(self):
  s=Store(tempfile.mktemp())
  self.assertTrue(s.join_waitlist('A@B.com','Claude')['joined'])
  self.assertTrue(s.join_waitlist('a@b.com','Claude')['already'])
  self.assertEqual(s.waitlist_count(),1)
  with self.assertRaises(ValueError): s.join_waitlist('bad')
  k=s.create_api_key('user-1')['api_key']
  self.assertEqual(s.namespace_for_key(k),'user-1')
  self.assertTrue(s.revoke_api_key(k)); self.assertIsNone(s.namespace_for_key(k))
if __name__=='__main__': unittest.main()
