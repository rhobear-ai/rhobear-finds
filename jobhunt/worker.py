"""Idempotent scheduled career cycle.

Connection discipline (regression: 2026-08-30 "Cannot operate on a closed
database"): the cycle holds ONE connection for its own bookkeeping and never
closes it inside the try body. Helper subsystems that write their own
transactions (tailoring, document generation) use their own connections; WAL
mode plus busy_timeout makes that safe. The failure path must always be able
to record the run_cycles row — it reopens the connection if needed and never
lets that write mask the original error.
"""
from __future__ import annotations
import datetime, json
from . import db, evidence, score, career

def _alive(c):
    try:
        c.execute('select 1'); return True
    except Exception:
        return False

def run_cycle(trigger='scheduled'):
    c=db.connect(); state=db.get_state(c,'career_status','active')
    if state in ('paused','hired'): c.close(); return {'status':'skipped','state':state}
    key=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H')+'-'+trigger
    prior=c.execute('select status from run_cycles where cycle_key=?',(key,)).fetchone()
    if prior and prior['status'] in ('running','complete'): c.close(); return {'status':'already_done','cycle_key':key}
    if prior:
        # Failed/interrupted earlier this hour — retry in place (cycle_key is UNIQUE).
        c.execute('update run_cycles set trigger=?,status=?,started_at=?,error=NULL,completed_at=NULL where cycle_key=?',(trigger,'running',db.now(),key)); c.commit()
    else:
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
        for job in ranked:
            if job['verdict'] not in ('APPLY_NOW','APPLY_BRIDGE','EARN_NOW'):
                continue
            jid=job.get('id')
            if not jid:
                continue
            # Tailoring runs on its own connection (document generation owns its
            # transaction). A per-job tailoring failure must not kill the whole
            # cycle: the alert still fires with the direct application link.
            try:
                art=career.tailor_resume(jid)
            except Exception:
                art=None
            label=job['verdict']; priority='high' if label in ('APPLY_NOW','EARN_NOW') else 'normal'
            subject=f"{label}: {job['title']} at {job['company']}"
            c.execute("insert or ignore into alerts(job_id,priority,subject,body,payload,created_at) values(?,?,?,?,?,?)",(jid,priority,subject,f"Fit {job['fit']}, odds {job.get('odds')}. Direct application: {job['direct_url'] or job['url']}",json.dumps({'job':job,'artifact':art}),db.now()))
            inserted=c.execute("select changes()").fetchone()[0]
            # Commit BEFORE notify: push() opens its own connection and inserts
            # the same alert (UNIQUE(job_id,subject) makes it a no-op). Calling
            # it inside this connection's uncommitted transaction deadlocked
            # both — notify waited 30s on a lock the cycle itself held
            # (regression: 2026-08-31 "database is locked").
            c.commit()
            if inserted:
                from . import notify
                notify.push(subject, f"Fit {job['fit']}, odds {job.get('odds')}. Open the dashboard to apply.", payload={'job_id': jid, 'verdict': label}, job_id=jid, priority=priority)
        c.execute('update run_cycles set status=?,completed_at=?,stats=? where cycle_key=?',('complete',db.now(),json.dumps(stats),key)); c.commit()
        return {'status':'complete',**stats}
    except Exception as exc:
        # Record the failure without letting a broken/missing connection mask
        # the original error, then re-raise it.
        try:
            if not _alive(c):
                try: c.close()
                except Exception: pass
                c=db.connect()
            c.execute('update run_cycles set status=?,completed_at=?,error=? where cycle_key=?',('failed',db.now(),str(exc),key)); c.commit()
        except Exception:
            pass
        raise
    finally:
        try: c.close()
        except Exception: pass
if __name__=='__main__': print(json.dumps(run_cycle(),indent=2))
