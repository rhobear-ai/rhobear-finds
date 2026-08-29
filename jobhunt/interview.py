from __future__ import annotations
import json
from . import db
def prepare(job_id):
 c=db.connect(); j=c.execute('select j.*,s.* from jobs j left join scores s on s.job_id=j.id where j.id=?',(job_id,)).fetchone(); r=c.execute('select dossier,sources from company_research where job_id=? order by researched_at desc limit 1',(job_id,)).fetchone(); c.close()
 if not j: return None
 gaps=json.loads(j['gaps'] or '[]'); hooks=json.loads(j['hooks'] or '[]'); title=j['title']; company=j['company']
 return {'job_id':job_id,'mode':'interview_coach','company':company,'title':title,'recruiter_screen':[f'Give me your two-minute story for {title}.', 'Why this company and why now?', 'How do you work with customers and technical teams?'], 'hiring_manager':[f'Walk through a system you built that resembles {title}.','How do you diagnose a failed integration or model workflow?','What tradeoff did you make between cost, latency, and quality?'], 'behavioral':['Describe a launch you owned end to end.','Tell me about a production failure and the recovery.','How did you coach or enable another person?'], 'objections':['No degree: explain the verified work and customer outcomes without apologizing.','No salaried engineering title: explain founder-owned technical delivery honestly.'], 'evidence_hooks':hooks,'gaps':gaps,'company_dossier':json.loads(r['dossier']) if r else None,'study_plan':[f'Rehearse one concrete {h}' for h in hooks[:3]]}
