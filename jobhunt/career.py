"""Pocket Pal career operations; all methods are request-driven and database-backed."""
from __future__ import annotations
import hashlib
import json
import os
import time
import base64
import hmac
from . import db, candidate, evidence, score, resume
def status():
 c=db.connect(); out={"state":db.get_state(c,'career_status','active'),"jobs":c.execute('select count(*) from jobs').fetchone()[0],"scored":c.execute('select count(*) from scores where stale=0').fetchone()[0],"pending_alerts":c.execute('select count(*) from alerts where acknowledged_at is null').fetchone()[0],"applications":c.execute('select count(*) from applications').fetchone()[0]}; c.close(); return out
def top_jobs(limit=10, queue='all'):
 c=db.connect(); clause="and s.verdict='APPLY_NOW'" if queue=='primary' else "and s.verdict='APPLY_BRIDGE'" if queue=='bridge' else "and s.verdict!='PASS'"; rows=c.execute(f"select j.id,j.company,j.title,j.direct_url,j.url,j.location,j.salary_min,j.salary_max,j.employment_type,s.fit,s.verdict,s.lane,s.hooks,s.gaps,s.reasons,s.capability_fit,s.evidence_strength,s.transition_risk,s.compatibility,s.interview_probability from scores s join jobs j on j.id=s.job_id where s.stale=0 {clause} order by case when coalesce(j.salary_max,0)>=120000 then 0 when coalesce(j.salary_max,0)>=50000 then 1 else 2 end,s.fit desc limit ?",(limit,)).fetchall(); out=[]
 for r in rows:
  x=dict(r); x['hooks']=json.loads(x['hooks'] or '[]'); x['gaps']=json.loads(x['gaps'] or '[]'); x['reasons']=json.loads(x['reasons'] or '[]'); x['resume_download']=artifact_download(x['id']) if x.get('id') else None; out.append(x)
 c.close(); return out
def job_details(job_id):
 c=db.connect(); r=c.execute('select j.*,s.* from jobs j left join scores s on s.job_id=j.id where j.id=?',(job_id,)).fetchone(); c.close(); return dict(r) if r else None
def tailor_resume(job_id):
 r=job_details(job_id); return resume.generate(r.get('lane') or score.lane_for(r.get('title','')),job_id) if r else None
def mark_status(job_id,status):
 c=db.connect(); t=db.now(); cols={r[1] for r in c.execute('pragma table_info(applications)')}
 if 'created_at' in cols:
  c.execute("insert into applications(job_id,status,created_at,updated_at) values(?,?,?,?) on conflict(job_id) do update set status=excluded.status,updated_at=excluded.updated_at",(job_id,status,t,t))
 else:
  c.execute("insert into applications(job_id,status,notes,updated_at) values(?,?,?,?) on conflict(job_id) do update set status=excluded.status,notes=excluded.notes,updated_at=excluded.updated_at",(job_id,status,'Updated by career agent',t))
 db.application_event(c, job_id, status, actor='pocket_pal', details={'status': status})
 c.commit(); c.close(); return job_details(job_id)

VALID_STATUSES={'discovered','researched','resume-ready','approved','browser-started','submitted','replied','screen','interview','offer','rejected','closed'}

def application_events(job_id):
 c=db.connect(); rows=c.execute('select * from application_events where job_id=? order by created_at asc,id asc',(job_id,)).fetchall(); c.close()
 return [dict(r) for r in rows]

def approve_job(job_id, actor='pocket_pal'):
 c=db.connect(); r=c.execute('select id from jobs where id=?',(job_id,)).fetchone()
 if not r: c.close(); return None
 t=db.now(); c.execute("insert into applications(job_id,status,created_at,updated_at) values(?,?,?,?) on conflict(job_id) do update set status='approved',updated_at=?",(job_id,'approved',t,t,t))
 db.application_event(c,job_id,'approved',actor=actor,details={'approval_scope':'this_job_only'})
 c.commit(); c.close(); return job_details(job_id)

def reject_job(job_id, actor='pocket_pal', reason='Rejected by owner'):
 c=db.connect(); t=db.now(); c.execute("insert into applications(job_id,status,notes,created_at,updated_at) values(?,?,?,?,?) on conflict(job_id) do update set status='rejected',notes=excluded.notes,updated_at=excluded.updated_at",(job_id,'rejected',reason,t,t)); db.application_event(c,job_id,'rejected',actor=actor,details={'reason':reason}); c.commit(); c.close(); return job_details(job_id)

def start_application(job_id, actor='finds'):
 c=db.connect(); app=c.execute('select status from applications where job_id=?',(job_id,)).fetchone()
 if not app or app['status']!='approved':
  c.close(); raise PermissionError('job must be approved before browser start')
 db.application_event(c,job_id,'browser-started',actor=actor,details={'approval_required':True}); c.commit(); c.close(); return job_details(job_id)

def application_status(job_id):
 d=job_details(job_id)
 if not d: return None
 d['events']=application_events(job_id)
 return d

def _signing_secret():
 return os.environ.get('RHOBEAR_FINDS_SIGNING_SECRET','rhobear-finds-development-secret').encode()

def artifact_token(artifact_id, ttl=900):
 exp=int(time.time())+max(60,min(int(ttl),3600)); raw=f'{artifact_id}.{exp}'.encode(); sig=hmac.new(_signing_secret(),raw,hashlib.sha256).hexdigest(); return f'{artifact_id}.{exp}.{sig}'

def verify_artifact_token(token):
 try:
  aid, exp, sig=token.split('.',2); raw=f'{aid}.{exp}'.encode()
  if int(exp)<int(time.time()) or not hmac.compare_digest(sig,hmac.new(_signing_secret(),raw,hashlib.sha256).hexdigest()): return None
  return int(aid)
 except (ValueError,TypeError): return None

def artifact_download(job_id=None, kind='resume', ttl=900):
 a=_get_artifact_row(job_id,kind)
 if not a: return None
 return {'artifact_id':a['id'],'download_path':f'/api/artifacts/{a["id"]}?token={artifact_token(a["id"],ttl)}','expires_in':min(int(ttl),3600),'mime_type':a['mime_type'],'filename':os.path.basename(a['path'])}
def pause():
 c=db.connect(); db.set_state(c,'career_status','paused'); c.commit(); c.close(); return status()
def resume_agent():
 c=db.connect(); db.set_state(c,'career_status','active'); c.commit(); c.close(); return status()
def mark_hired():
 c=db.connect(); db.set_state(c,'career_status','hired'); c.commit(); c.close(); return status()
def refresh_now():
 from .worker import run_cycle
 return run_cycle('pocket_pal')
def search(query, limit=10):
 c=db.connect(); q=f"%{query.lower()}%"; rows=c.execute("select j.id,j.company,j.title,j.direct_url,j.url,j.location,s.fit,s.verdict,s.lane from jobs j left join scores s on s.job_id=j.id where lower(j.title||' '||j.company||' '||coalesce(j.description,'')) like ? and (s.stale=0 or s.stale is null) order by coalesce(s.fit,0) desc limit ?",(q,limit)).fetchall(); c.close(); return [dict(x) for x in rows]
def research_company(job_id):
 from .research import company
 return company(job_id)
def _get_artifact_row(job_id=None, kind='resume'):
 c=db.connect(); q="select * from artifacts where kind=?"; args=[kind]
 if job_id is not None: q+=" and job_id=?"; args.append(job_id)
 r=c.execute(q+" order by created_at desc limit 1",args).fetchone(); c.close(); return dict(r) if r else None

def get_artifact(job_id=None, kind='resume'):
 a=_get_artifact_row(job_id,kind)
 if not a: return None
 safe={k:v for k,v in a.items() if k!='path'}
 safe.update(artifact_download(job_id,kind) or {})
 return safe
def prepare_interview(job_id):
 from .interview import prepare
 return prepare(job_id)
