from __future__ import annotations
import json, requests
from . import db
def company(job_id):
 c=db.connect(); j=c.execute('select * from jobs where id=?',(job_id,)).fetchone();
 if not j: c.close(); return None
 name=j['company']; description=' '.join((j['description'] or '').split()); dossier={'company':name,'role':j['title'],'location':j['location'],'role_url':j['url'],'summary':description[:1200] or f'Role listing for {name}.','responsibilities':description[:2000],'evidence_hooks':[]}; sources=[j['url']]
 h=db.stable_hash(dossier); c.execute('insert or replace into company_research(job_id,company,dossier,sources,researched_at,research_hash) values(?,?,?,?,?,?)',(job_id,name,json.dumps(dossier),json.dumps(sources),db.now(),h)); c.commit(); c.close(); return {'dossier':dossier,'sources':sources,'researched_at':db.now()}
