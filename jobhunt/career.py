"""Pocket Pal career operations; all methods are request-driven and database-backed."""
from __future__ import annotations
import json
from . import db, candidate, evidence, score, resume
def status():
 c=db.connect(); out={"state":db.get_state(c,'career_status','active'),"jobs":c.execute('select count(*) from jobs').fetchone()[0],"scored":c.execute('select count(*) from scores where stale=0').fetchone()[0],"pending_alerts":c.execute('select count(*) from alerts where acknowledged_at is null').fetchone()[0],"applications":c.execute('select count(*) from applications').fetchone()[0]}; c.close(); return out
def top_jobs(limit=10):
 c=db.connect(); rows=c.execute("select j.id,j.company,j.title,j.direct_url,j.url,j.location,j.salary_min,j.salary_max,j.employment_type,s.fit,s.verdict,s.lane,s.hooks,s.gaps from scores s join jobs j on j.id=s.job_id where s.stale=0 and s.verdict!='PASS' order by s.fit desc limit ?",(limit,)).fetchall(); out=[]
 for r in rows:
  x=dict(r); x['hooks']=json.loads(x['hooks'] or '[]'); x['gaps']=json.loads(x['gaps'] or '[]'); out.append(x)
 c.close(); return out
def job_details(job_id):
 c=db.connect(); r=c.execute('select j.*,s.* from jobs j left join scores s on s.job_id=j.id where j.id=?',(job_id,)).fetchone(); c.close(); return dict(r) if r else None
def tailor_resume(job_id):
 r=job_details(job_id); return resume.generate(r.get('lane') or score.lane_for(r.get('title','')),job_id) if r else None
def mark_status(job_id,status):
 c=db.connect(); t=db.now(); c.execute("insert into applications(job_id,status,created_at,updated_at) values(?,?,?,?) on conflict(job_id) do update set status=excluded.status,updated_at=excluded.updated_at",(job_id,status,t,t)); c.commit(); c.close(); return job_details(job_id)
def pause():
 c=db.connect(); db.set_state(c,'career_status','paused'); c.commit(); c.close(); return status()
def resume_agent():
 c=db.connect(); db.set_state(c,'career_status','active'); c.commit(); c.close(); return status()
def mark_hired():
 c=db.connect(); db.set_state(c,'career_status','hired'); c.commit(); c.close(); return status()
def refresh_now():
 from .worker import run_cycle
 return run_cycle('pocket_pal')
