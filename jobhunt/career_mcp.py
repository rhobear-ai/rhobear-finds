"""Small stdio JSON-RPC facade for Hermes MCP registration.

The functions are intentionally thin wrappers so Pocket Pal and tests share one core.
"""
from __future__ import annotations
import json, sys
from . import career
TOOLS={"career_status":lambda a:career.status(),"career_top_jobs":lambda a:career.top_jobs(a.get('limit',10)),"career_refresh_now":lambda a:career.refresh_now(),"career_job_details":lambda a:career.job_details(a['job_id']),"career_tailor_resume":lambda a:career.tailor_resume(a['job_id']),"career_mark_status":lambda a:career.mark_status(a['job_id'],a['status']),"career_pause":lambda a:career.pause(),"career_resume":lambda a:career.resume_agent(),"career_mark_hired":lambda a:career.mark_hired()}
def dispatch(name,args=None): return TOOLS[name](args or {})
if __name__=='__main__':
 for line in sys.stdin:
  try:
   req=json.loads(line); print(json.dumps({'id':req.get('id'),'result':dispatch(req['method'],req.get('params'))}),flush=True)
  except Exception as e: print(json.dumps({'error':str(e)}),flush=True)
