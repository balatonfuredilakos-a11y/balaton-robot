import unittest
from datetime import datetime,timezone
from meteo_adapter import parse_cap
NOW=datetime(2027,1,2,tzinfo=timezone.utc)
BASE='<alert xmlns="urn:oasis:names:tc:emergency:cap:1.2"><identifier>test</identifier><sender>test.invalid</sender><sent>2027-01-01T12:00:00Z</sent><status>Actual</status><msgType>Alert</msgType><scope>Public</scope><info><event>Test</event><expires>2027-01-03T00:00:00Z</expires><area><geocode><valueName>NUTS2</valueName><value>HU21</value></geocode></area></info></alert>'
class MeteoTests(unittest.TestCase):
 def test_region(self):
  r=parse_cap(BASE.encode(),NOW)[0];self.assertEqual(r['regions'],['HU21']);self.assertEqual(r['settlement_matches'],[]);self.assertEqual(r['publication_status'],'HOLD')
 def test_outside(self):self.assertEqual(parse_cap(BASE.replace('HU21','HU11').encode(),NOW),[])
 def test_expired(self):self.assertEqual(parse_cap(BASE.replace('2027-01-03','2027-01-01').encode(),NOW),[])
 def test_exercise(self):self.assertEqual(parse_cap(BASE.replace('Actual','Exercise').encode(),NOW),[])
 def test_update_requires_reference(self):
  with self.assertRaises(ValueError):parse_cap(BASE.replace('>Alert<','>Update<').encode(),NOW)
 def test_cancel_reference(self):
  r=parse_cap(BASE.replace('>Alert<','>Cancel<').replace('<scope>','<references>test.invalid,old,2027-01-01T00:00:00Z</references><scope>').encode(),NOW)[0];self.assertEqual(r['message_type'],'Cancel');self.assertTrue(r['references'])
