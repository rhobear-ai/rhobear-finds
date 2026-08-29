"""Standards-compliant MCP stdio server for the existing Hermes/Pocket Pal agent."""
from __future__ import annotations
import json, sys
from . import career

def dispatch(name, args=None):
 a=args or {}; funcs={
  'career_status':lambda:career.status(), 'career_top_jobs':lambda:career.top_jobs(a.get('limit',10),a.get('queue','all')),
  'career_refresh_now':lambda:career.refresh_now(), 'career_search':lambda:career.search(a.get('query',''),a.get('limit',10)),
  'career_research_company':lambda:career.research_company(a['job_id']), 'career_job_details':lambda:career.job_details(a['job_id']),
  'career_tailor_resume':lambda:career.tailor_resume(a['job_id']), 'career_get_artifact':lambda:career.get_artifact(a.get('job_id'),a.get('kind','resume')),
  'career_mark_status':lambda:career.mark_status(a['job_id'],a['status']), 'career_prepare_interview':lambda:career.prepare_interview(a['job_id']),
  'career_approve_job':lambda:career.approve_job(a['job_id']), 'career_reject_job':lambda:career.reject_job(a['job_id'],reason=a.get('reason','Rejected by owner')),
  'career_start_application':lambda:__import__('jobhunt.browser_adapter',fromlist=['ApplicationRunner']).ApplicationRunner().run(a['job_id']), 'career_application_status':lambda:career.application_status(a['job_id']),
  'career_pause':lambda:career.pause(), 'career_resume':lambda:career.resume_agent(), 'career_mark_hired':lambda:career.mark_hired()}
 return funcs[name]()

try:
 from mcp.server.fastmcp import FastMCP
 mcp=FastMCP('rhobear-finds')
 @mcp.tool()
 def career_status(): return career.status()
 @mcp.tool()
 def career_top_jobs(limit: int = 10, queue: str = 'all'): return career.top_jobs(limit,queue)
 @mcp.tool()
 def career_refresh_now(): return career.refresh_now()
 @mcp.tool()
 def career_search(query: str, limit: int = 10): return career.search(query,limit)
 @mcp.tool()
 def career_research_company(job_id: str): return career.research_company(job_id)
 @mcp.tool()
 def career_job_details(job_id: str): return career.job_details(job_id)
 @mcp.tool()
 def career_tailor_resume(job_id: str): return career.tailor_resume(job_id)
 @mcp.tool()
 def career_get_artifact(job_id: str | None = None, kind: str = 'resume'): return career.get_artifact(job_id,kind)
 @mcp.tool()
 def career_mark_status(job_id: str, status: str): return career.mark_status(job_id,status)
 @mcp.tool()
 def career_approve_job(job_id: str): return career.approve_job(job_id)
 @mcp.tool()
 def career_reject_job(job_id: str, reason: str = 'Rejected by owner'): return career.reject_job(job_id,reason=reason)
 @mcp.tool()
 def career_start_application(job_id: str):
  from .browser_adapter import ApplicationRunner
  return ApplicationRunner().run(job_id)
 @mcp.tool()
 def career_application_status(job_id: str): return career.application_status(job_id)
 @mcp.tool()
 def career_prepare_interview(job_id: str): return career.prepare_interview(job_id)
 @mcp.tool()
 def career_pause(): return career.pause()
 @mcp.tool()
 def career_resume(): return career.resume_agent()
 @mcp.tool()
 def career_mark_hired(): return career.mark_hired()
 @mcp.tool()
 def finds_status(): return career.status()
 @mcp.tool()
 def finds_top_jobs(limit: int = 10, queue: str = 'all'): return career.top_jobs(limit,queue)
 @mcp.tool()
 def finds_refresh_now(): return career.refresh_now()
 @mcp.tool()
 def finds_job_details(job_id: str): return career.job_details(job_id)
 @mcp.tool()
 def finds_research_company(job_id: str): return career.research_company(job_id)
 @mcp.tool()
 def finds_tailor_resume(job_id: str): return career.tailor_resume(job_id)
 @mcp.tool()
 def finds_get_artifact(job_id: str | None = None, kind: str = 'resume'): return career.get_artifact(job_id,kind)
 @mcp.tool()
 def finds_approve_job(job_id: str): return career.approve_job(job_id)
 @mcp.tool()
 def finds_reject_job(job_id: str, reason: str = 'Rejected by owner'): return career.reject_job(job_id,reason=reason)
 @mcp.tool()
 def finds_start_application(job_id: str):
  from .browser_adapter import ApplicationRunner
  return ApplicationRunner().run(job_id)
 @mcp.tool()
 def finds_application_status(job_id: str): return career.application_status(job_id)
 @mcp.tool()
 def finds_mark_status(job_id: str, status: str): return career.mark_status(job_id,status)
 @mcp.tool()
 def finds_prepare_interview(job_id: str): return career.prepare_interview(job_id)
 @mcp.tool()
 def finds_pause(): return career.pause()
 @mcp.tool()
 def finds_resume(): return career.resume_agent()
 @mcp.tool()
 def finds_mark_hired(): return career.mark_hired()
except ImportError:
 mcp=None

if __name__=='__main__':
 if mcp: mcp.run(transport='stdio')
 else:
  for line in sys.stdin:
   try:
    req=json.loads(line); print(json.dumps({'jsonrpc':'2.0','id':req.get('id'),'result':dispatch(req['method'],req.get('params'))}),flush=True)
   except Exception as e: print(json.dumps({'jsonrpc':'2.0','error':{'code':-32000,'message':str(e)}}),flush=True)
