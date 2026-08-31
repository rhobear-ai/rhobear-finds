"""Regression tests for worker.py connection discipline.

2026-08-30 incident: the per-job alert loop closed the cycle connection before
tailor_resume; if tailoring raised, the except handler then failed on the
closed connection with sqlite3.ProgrammingError("Cannot operate on a closed
database"), masking the real error and killing the cycle. Every cycle that hit
a tailoring error died this way — the search silently never completed.
"""
import json, tempfile, unittest
from pathlib import Path
from unittest import mock

from jobhunt import db, worker

RANKED = [{
    'id': 'test:1', 'verdict': 'APPLY_NOW', 'title': 'Solutions Engineer',
    'company': 'Acme', 'fit': 95, 'odds': 61,
    'direct_url': 'https://example.com/app', 'url': 'https://example.com/job',
}]


class WorkerCycleTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name)/'jobs.db'
  self._old_db=db.DEFAULT_DB; db.DEFAULT_DB=self.path
  c=db.connect(self.path)
  db.upsert_jobs(c,[{'id':'test:1','provider':'test','company':'Acme','title':'Solutions Engineer','url':'https://example.com/job','direct_url':'https://example.com/app','location':'Remote','remote':True,'salary_min':120000,'salary_max':140000,'description':'full-time'}])
  c.close()

 def tearDown(self):
  db.DEFAULT_DB=self._old_db; self.tmp.cleanup()

 def _patches(self, tailor_side_effect=None):
  ps=[mock.patch('jobhunt.evidence.sync', return_value={'claims':0}),
      mock.patch('jobhunt.harvest.run', return_value=(0, [])),
      mock.patch('jobhunt.sources.firecrawl_jobs.configured', return_value=False),
      mock.patch('jobhunt.score.run', return_value=RANKED),
      mock.patch('jobhunt.notify.push', return_value=None)]
  if tailor_side_effect is not None:
   ps.append(mock.patch('jobhunt.career.tailor_resume', side_effect=tailor_side_effect))
  return ps

 def test_tailoring_failure_does_not_kill_cycle(self):
  """A per-job tailoring error must not abort the cycle or mask as a
  closed-database error. On the old code this test failed with
  sqlite3.ProgrammingError: Cannot operate on a closed database."""
  ps=self._patches(tailor_side_effect=RuntimeError('llm blew up'))
  for p in ps: p.start()
  try:
   out=worker.run_cycle('unit')
  finally:
   for p in ps: p.stop()
  self.assertEqual(out['status'],'complete')
  c=db.connect(self.path)
  row=c.execute('select status,error,stats from run_cycles order by rowid desc limit 1').fetchone()
  alert=c.execute('select subject from alerts where job_id=?',('test:1',)).fetchone()
  c.close()
  self.assertEqual(row['status'],'complete')
  self.assertEqual(json.loads(row['stats'])['ranked'],1)
  self.assertIsNotNone(alert)          # the alert still fired with the direct link

 def test_failure_records_real_error_not_closed_db(self):
  """A mid-cycle crash must record the ORIGINAL error in run_cycles, never a
  connection artifact."""
  for p in self._patches():
   p.start()
  import jobhunt.evidence as ev
  with mock.patch.object(ev,'sync',side_effect=RuntimeError('boom — original error')):
   with self.assertRaises(RuntimeError) as ctx:
    worker.run_cycle('unit')
   for p in self._patches(): p.stop()
  self.assertIn('boom — original error',str(ctx.exception))
  self.assertNotIn('closed database',str(ctx.exception))
  c=db.connect(self.path)
  row=c.execute('select status,error from run_cycles order by rowid desc limit 1').fetchone()
  c.close()
  self.assertEqual(row['status'],'failed')
  self.assertIn('boom — original error',row['error'])


 def test_notify_inside_alert_loop_does_not_deadlock(self):
  """The alert loop must COMMIT its insert before notify.push opens its own
  connection — otherwise notify waits on a lock the cycle itself holds and
  dies with 'database is locked' after the 30s busy timeout (2026-08-31)."""
  import sqlite3
  def fake_push(subject, body, payload=None, job_id=None, priority='normal'):
   con=sqlite3.connect(self.path, timeout=0.2)
   con.execute("PRAGMA busy_timeout=200")
   con.execute("INSERT OR IGNORE INTO alerts(job_id,priority,subject,body,payload,created_at) VALUES(?,?,?,?,?,?)",
               (job_id,priority,subject,body,'{}','2026-08-31T00:00:00+00:00'))
   con.commit(); con.close()
   return {}
  ps=self._patches()
  ps.append(mock.patch('jobhunt.notify.push', side_effect=fake_push))
  for p in ps: p.start()
  try:
   out=worker.run_cycle('unit')
  finally:
   for p in ps: p.stop()
  self.assertEqual(out['status'],'complete')
  c=db.connect(self.path)
  n=c.execute("SELECT COUNT(*) FROM alerts WHERE subject LIKE '%Solutions Engineer%'").fetchone()[0]
  c.close()
  self.assertEqual(n,1)               # worker insert + notify OR-IGNORE deduped

 def test_failed_cycle_hour_is_retryable(self):
  """already_done must mean 'running or complete', not 'a row exists' — a
  failed cycle must be retryable within its hour or a single failure stalls
  the always-on search until the next window."""
  import datetime
  key=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H')+'-unit'
  c=db.connect(self.path)
  c.execute("insert into run_cycles(cycle_key,trigger,status,started_at,error) values(?,'scheduled','failed',?,'database is locked')",(key,db.now()))
  c.commit(); c.close()
  ps=self._patches()
  for p in ps: p.start()
  try:
   out=worker.run_cycle('unit')      # same key, same hour, but status=failed
  finally:
   for p in ps: p.stop()
  self.assertEqual(out['status'],'complete')
  c=db.connect(self.path)
  n=c.execute('select COUNT(*) from run_cycles where cycle_key=?',(key,)).fetchone()[0]
  st=c.execute('select status from run_cycles where cycle_key=?',(key,)).fetchone()[0]
  c.close()
  self.assertEqual(n,1)               # retried in place, not duplicated
  self.assertEqual(st,'complete')

 def test_next_window_and_cold_boot_catchup(self):
  """Scheduler math: next window skips into the future correctly, and a boot
  with zero completed cycles today reads as cold (self-heal), while a boot
  after a completed cycle does not."""
  import datetime
  from jobhunt import server as finds_server
  now=datetime.datetime(2026,8,31,11,20,tzinfo=datetime.timezone.utc)
  nxt=finds_server._next_window(now)
  self.assertEqual((nxt.hour,nxt.minute,nxt.day),(13,0,31))
  late=datetime.datetime(2026,8,31,19,5,tzinfo=datetime.timezone.utc)
  nxt2=finds_server._next_window(late)
  self.assertEqual((nxt2.hour,nxt2.minute),(8,0))
  self.assertEqual(nxt2.date(),(late+datetime.timedelta(days=1)).date())  # Sep 1, after month rollover
  c=db.connect(self.path)
  self.assertFalse(finds_server._completed_today(c,now))
  c.execute("insert into run_cycles(cycle_key,trigger,status,started_at) values('k','scheduled','complete',?)",(now.strftime('%Y-%m-%dT%H:%M:%S+00:00'),))
  c.commit()
  self.assertTrue(finds_server._completed_today(c,now))
  c.close()


if __name__=='__main__': unittest.main()
