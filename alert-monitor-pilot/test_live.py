import unittest
from datetime import datetime,timezone
from live_pilot import fresh,fetch,process,URLS
class LiveTests(unittest.TestCase):
 def test_unknown_url(self):
  with self.assertRaisesRegex(ValueError,'NOT_ALLOWLISTED'):fetch('https://example.invalid',None,set())
 def test_dates(self):
  now=datetime(2027,1,2,tzinfo=timezone.utc)
  self.assertTrue(fresh({'published_at':'2027-01-01T23:00:00Z'},now))
  self.assertFalse(fresh({'published_at':'2026-12-01T23:00:00Z'},now))
  self.assertFalse(fresh({},now))
 def test_rss(self):
  url=next(u for u in URLS if 'police.hu' in u)
  b='<rss><channel><item><title>Útlezárás Balatonfüreden</title><link>https://www.police.hu/test</link><pubDate>Fri, 01 Jan 2027 23:00:00 GMT</pubDate></item></channel></rss>'.encode()
  n,r=process(url,b,[{'settlement':'Balatonfüred','settlement_ref_id':'TEL-019'}],'test',datetime(2027,1,2,tzinfo=timezone.utc))
  self.assertEqual(n,1);self.assertEqual(len(r),1);self.assertEqual(r[0]['status'],'HOLD')
