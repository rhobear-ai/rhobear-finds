"""Idempotent scheduled career cycle."""
from __future__ import annotations
import datetime, json
from . import db, evidence, score, career
def run_cycle(trigger='scheduled'):
 c=db.connect(); state=db.get_state(c,'career_status','active')
 if state in ('paused','hired'): c.close(); return {'status':'skipped','state':state}
 key=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H')+'-'+trigger
 if c.execute('select 1 from run_cycles where cycle_key=?',(key,)).fetchone(): c.close(); return {'status':'already_done','cycle_key':key}
 c.execute('insert into run_cycles(cycle_key,trigger,status,started_at) values(?,?,?,?)',(key,trigger,'running',db.now())); c.commit()
 try:
  ev=evidence.sync(c)
  from .harvest import run as harvest_run
  new_jobs, source_failures = harvest_run()
  from .sources.firecrawl_jobs import fetch as firecrawl_fetch, configured as firecrawl_configured
  firecrawl_new=0
  if firecrawl_configured():
   firecrawl_new,_=db.upsert_jobs(c,firecrawl_fetch())
  ranked=score.run(limit=400,rescore_stale=True); stats={'evidence':ev,'new_jobs':new_jobs,'source_failures':len(source_failures),'ranked':len(ranked)}
  stats['firecrawl_new_jobs']=firecrawl_new; stats['firecrawl_configured']=firecrawl_configured()
  # Release the cycle connection while document generation writes its own
  # artifact transaction; reopen it for the small alert inserts.
  c.commit(); c.close(); c=None
  c=db.connect()
  for job in ranked:
   if job['verdict'] in ('APPLY_NOW','APPLY_BRIDGE'):
    jid=job.get('id')
    if jid:
     c.commit(); c.close()
     art=career.tailor_resume(jid)
     c=db.connect()
     label=job['verdict']; priority='high' if label=='APPLY_NOW' else 'normal'
     c.execute("insert or ignore into alerts(job_id,priority,subject,body,payload,created_at) values(?,?,?,?,?,?)",(jid,priority,f"{label}: {job['title']} at {job['company']}",f"Fit {job['fit']}. Direct application: {job['direct_url'] or job['url']}",json.dumps({'job':job,'artifact':art}),db.now()))
  c.execute('update run_cycles set status=?,completed_at=?,stats=? where cycle_key=?',('complete',db.now(),json.dumps(stats),key)); c.commit(); c.close(); return {'status':'complete',**stats}
 except Exception as exc:
  c.execute('update run_cycles set status=?,completed_at=?,error=? where cycle_key=?',('failed',db.now(),str(exc),key)); c.commit(); c.close(); raise
if __name__=='__main__': print(json.dumps(run_cycle(),indent=2))
