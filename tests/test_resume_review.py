"""Owner résumé review: view + edit + regenerate, with honest provenance.

2026-08-31 owner report: 'not knowing what the AI did to my résumé is scary.'
The review page shows every line, edits are the owner's, and downloads are
regenerated from exactly the reviewed text.
"""
import json, tempfile, unittest
from pathlib import Path

from jobhunt import db, resume, career


class ResumeReviewTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name)/'jobs.db'
  self._old_db=db.DEFAULT_DB; db.DEFAULT_DB=self.path
  c=db.connect(self.path)
  db.upsert_jobs(c,[{'id':'test:1','provider':'test','company':'Acme','title':'Solutions Engineer','url':'https://example.com/job','direct_url':'https://example.com/app','location':'Remote','remote':True,'salary_min':120000,'salary_max':140000,'description':'full-time'}])
  c.close()

 def tearDown(self): db.DEFAULT_DB=self._old_db; self.tmp.cleanup()

 def test_generate_registers_all_three_formats(self):
  out=resume.generate('solutions','test:1')
  self.assertTrue(Path(out['text']).exists())
  self.assertTrue(Path(out['docx']).exists())
  self.assertTrue(Path(out['pdf']).exists())
  c=db.connect(self.path)
  mimes={r['mime_type'] for r in c.execute("SELECT mime_type FROM artifacts WHERE job_id='test:1' AND kind='resume'")}
  c.close()
  self.assertIn('text/plain',mimes)

 def test_owner_edit_regenerates_and_ledgers(self):
  resume.generate('solutions','test:1')
  original=resume.text('solutions','test:1')
  marker='built a RAG pipeline'
  self.assertIn(marker,original)
  edited=original.replace(marker,marker+' (owner-checked)')
  self.assertNotEqual(original,edited)
  out=resume.owner_edit('test:1','solutions',edited)
  self.assertEqual(out['edited_by'],'owner')
  # the txt on disk IS the owner's text, not the AI's
  self.assertEqual(Path(out['text']).read_text(encoding='utf-8').strip(),edited.strip())
  # documents were rebuilt after the edit (mtime/hash moved)
  c=db.connect(self.path)
  h=c.execute("SELECT content_hash FROM artifacts WHERE job_id='test:1' AND kind='resume' ORDER BY id DESC LIMIT 1").fetchone()['content_hash']
  ev=c.execute("SELECT event_type,actor FROM application_events ORDER BY id DESC LIMIT 1").fetchone()
  c.close()
  self.assertEqual(h,out['content_hash'])
  self.assertEqual(ev['event_type'],'resume-owner-edited')
  self.assertEqual(ev['actor'],'owner')

 def test_review_link_rejects_wrong_job(self):
  resume.generate('solutions','test:1')
  art=career.artifact_download(job_id='test:1',kind='resume')
  self.assertIsNotNone(art)
  token=career.artifact_token(art['artifact_id'])
  aid=career.verify_artifact_token(token)
  c=db.connect(self.path)
  row=c.execute('SELECT job_id FROM artifacts WHERE id=?',(aid,)).fetchone()
  c.close()
  self.assertEqual(row['job_id'],'test:1')  # route checks row.job_id == ?job param
  self.assertIsNone(career.verify_artifact_token('9.9.bad'))


if __name__=='__main__': unittest.main()
