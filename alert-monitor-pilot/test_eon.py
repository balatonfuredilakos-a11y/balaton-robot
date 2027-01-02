import unittest
from eon_adapter import adapt
T=[dict(settlement='Veszprém',postal_code='8200',settlement_ref_id='T1')]
class EonTests(unittest.TestCase):
 def test_unexpected(self):
  r=adapt({'outages':[{'id':'1','city':'Veszprém','from':{'date':'2027-01-02','time':'10:00:00'}}]},T,'unexpectedoutage.json','run')
  self.assertEqual(len(r),1);self.assertEqual(r[0]['payload']['candidate']['location_match'],'CITY_ONLY_REVIEW');self.assertEqual(r[0]['status'],'HOLD')
 def test_outside(self):
  self.assertEqual(adapt({'outages':[{'id':'1','city':'Budapest'}]},T,'unexpectedoutage.json','run'),[])
 def test_postcode_conflict(self):
  self.assertEqual(adapt({'outages':[{'id':'1','addressRanges':[{'city':'Veszprém','zipCode':'8411'}]}]},T,'poweroutage.json','run'),[])
