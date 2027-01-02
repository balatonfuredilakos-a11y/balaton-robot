import unittest,json
from monitor import parse,candidates,due,ROOT
U='https://example.invalid/'; T=json.loads((ROOT/'settlements.json').read_text()); S={'id':'test','kind':'JSON'}
class Tests(unittest.TestCase):
 def test_formats(self):
  for k,b in [('RSS','<rss><channel><item><title>Balatonfüred áramszünet</title></item></channel></rss>'),('ATOM','<feed><entry><title>Balatonfüred áramszünet</title></entry></feed>'),('CAP','<alert><identifier>1</identifier><info><headline>Balatonfüred riasztás</headline></info></alert>'),('HTML','<html><body><main>Balatonfüred áramszünet</main></body></html>'),('JSON','[{"id":"1","title":"Balatonfüred áramszünet"}]'),('CSV','id,title\n1,Balatonfüred áramszünet')]:
   with self.subTest(k=k):self.assertEqual(len(candidates(parse(k,b.encode(),U),dict(S,kind=k),T,'run')),1)
 def test_revision(self):
  r=dict(id='1',title='Balatonfüred áramszünet',url=U);a=candidates([r,r],S,T,'r');b=candidates([dict(r,description='változás')],S,T,'r');self.assertEqual(len(a),1);self.assertNotEqual(a[0]['candidate_id'],b[0]['candidate_id']);self.assertEqual(a[0]['status'],'HOLD')
 def test_geography(self):self.assertEqual(candidates([dict(title='Budapest áramszünet',url=U)],S,T,'r'),[])
 def test_schedule(self):self.assertFalse(due({},0,999999));self.assertTrue(due(dict(automated_access_status='AUTOMATED_READY',robots_status='ALLOWED',terms_status='ALLOWED'),0,10800))
 def test_unknown_json(self):
  with self.assertRaises(ValueError):parse('JSON',b'{"unknown":1}',U)
 def test_xml_security(self):
  with self.assertRaises(Exception):parse('RSS',b'<!DOCTYPE x [<!ENTITY a "x">]><rss>&a;</rss>',U)
if __name__=='__main__':unittest.main()
