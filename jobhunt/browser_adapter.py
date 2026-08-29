"""Approval-gated AutoMaticQ browser boundary for RHOBEAR Finds.

The adapter deliberately owns no browser implementation. AutoMaticQ supplies a
runner command or library; Finds supplies a verified job, résumé, and approval.
This keeps upstream upgrades isolated and makes accidental submission impossible.
"""
from __future__ import annotations
import json, os, subprocess, uuid
from . import career, db

class ApplicationRunner:
 def __init__(self, command=None):
  self.command=command or os.environ.get('AUTOMATICQ_RUNNER')

 def run(self, job_id: str, *, submit: bool = True, actor='automaticq'):
  if not submit: raise PermissionError('browser runner requires explicit submit approval')
  job=career.application_status(job_id)
  if not job: raise KeyError(job_id)
  app=job.get('status')
  if app!='approved': raise PermissionError('job must be approved before browser run')
  run_id=str(uuid.uuid4()); c=db.connect(); db.application_event(c,job_id,'browser-started',actor=actor,browser_run_id=run_id,details={'runner':'AutoMaticQ'}); c.close()
  payload={'job_id':job_id,'url':job.get('direct_url') or job.get('url'),'run_id':run_id,'submit':True}
  if not self.command:
   c=db.connect(); db.application_event(c,job_id,'closed',actor=actor,browser_run_id=run_id,error='AUTOMATICQ_RUNNER is not configured',details={'payload':payload}); c.close(); return {'status':'adapter_not_configured','run_id':run_id,'job_id':job_id}
  proc=subprocess.run([self.command],input=json.dumps(payload),text=True,capture_output=True,timeout=int(os.environ.get('AUTOMATICQ_TIMEOUT','180')))
  if proc.returncode:
   c=db.connect(); db.application_event(c,job_id,'closed',actor=actor,browser_run_id=run_id,error=proc.stderr[-2000:],details={'returncode':proc.returncode}); c.close(); return {'status':'failed','run_id':run_id,'error':proc.stderr[-2000:]}
  c=db.connect(); db.application_event(c,job_id,'submitted',actor=actor,browser_run_id=run_id,result=proc.stdout[-4000:],details={'runner':'AutoMaticQ'}); c.close(); return {'status':'submitted','run_id':run_id,'result':proc.stdout[-4000:]}
