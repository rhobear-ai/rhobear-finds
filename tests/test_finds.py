import json, tempfile, unittest
from pathlib import Path
from jobhunt import db, career, server

class FindsTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name)/'jobs.db'; self.c=db.connect(self.path)
  db.upsert_jobs(self.c,[{'id':'test:1','provider':'test','company':'Acme','title':'Solutions Engineer','url':'https://example.com/job','direct_url':'https://example.com/app','location':'Remote','remote':True,'salary_min':120000,'salary_max':140000,'description':'full-time'}]); self.c.close()
 def tearDown(self): self.tmp.cleanup()
 def test_approval_gate(self):
  old=db.DEFAULT_DB; db.DEFAULT_DB=self.path
  try:
   with self.assertRaises(PermissionError): career.start_application('test:1')
   career.approve_job('test:1'); career.start_application('test:1')
   self.assertEqual(career.application_status('test:1')['events'][-1]['event_type'],'browser-started')
  finally: db.DEFAULT_DB=old
 def test_signed_artifact_rejects_bad_token(self): self.assertIsNone(career.verify_artifact_token('1.1.bad'))
 def test_display_text_repairs_utf8_mojibake(self):
  self.assertEqual(server._display_text('Oracle Fusion Cloud Lead \u00e2\u20ac\u201d Logistics'),
                   'Oracle Fusion Cloud Lead \u2014 Logistics')
  self.assertEqual(server._display_text('Oracle Fusion Cloud Lead \u00e2\u0080\u0094 Logistics'),
                   'Oracle Fusion Cloud Lead \u2014 Logistics')
  self.assertEqual(server._display_text('Partners &amp; Logistics'),
                   'Partners & Logistics')

if __name__=='__main__': unittest.main()
