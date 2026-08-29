"""RHOBEAR Finds authenticated dashboard/API.

Small dependency-free WSGI server for the VPS. Put it behind the existing RHOBEAR
auth proxy in production; FINDs never exposes the database or artifact paths.
"""
from __future__ import annotations
import json, mimetypes, os, pathlib, secrets
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from . import career, db

BRAND="RHOBEAR Finds"
HOST=os.environ.get("FINDS_HOST","127.0.0.1")
PORT=int(os.environ.get("FINDS_PORT","8787"))

def _json_bytes(value): return json.dumps(value,ensure_ascii=False,default=str).encode()

def dashboard():
 return '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>RHOBEAR Finds</title><style>
:root{--ink:#11162b;--indigo:#202758;--amber:#f2a43b;--paper:#f4f1e9;--muted:#69708d;--card:#fffdf8}*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.45 system-ui,sans-serif}header{background:var(--indigo);color:#fff;padding:28px clamp(20px,5vw,72px);display:flex;justify-content:space-between;align-items:end}h1{font-size:clamp(30px,5vw,54px);line-height:1;margin:0;letter-spacing:-.05em}header p{margin:.5rem 0 0;color:#cfd4ed}.mono{font:12px ui-monospace,monospace;text-transform:uppercase;letter-spacing:.12em;color:var(--amber)}main{max-width:1300px;margin:0 auto;padding:24px clamp(16px,5vw,72px)}.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:22px}.stat,.card{background:var(--card);border:1px solid #dfded6;border-radius:14px;padding:18px;box-shadow:0 5px 18px #17204d10}.stat strong{display:block;font-size:30px}.stat span{color:var(--muted);font-size:13px}.tabs{display:flex;gap:8px;margin:16px 0}.tabs button,.action{border:1px solid #b5b7c5;border-radius:999px;padding:9px 15px;background:transparent;color:var(--ink);cursor:pointer}.tabs button.active,.action.primary{background:var(--indigo);border-color:var(--indigo);color:#fff}.jobs{display:grid;gap:12px}.job{display:grid;grid-template-columns:1fr auto;gap:16px;align-items:center}.job h2{font-size:20px;margin:0}.job p{margin:4px 0;color:var(--muted)}.fit{font-weight:800;font-size:28px;color:var(--indigo)}.tags{display:flex;gap:6px;flex-wrap:wrap}.tag{background:#e7e8f4;border-radius:5px;padding:3px 7px;font:11px ui-monospace,monospace}.actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}a{color:var(--indigo)}@media(max-width:720px){.stats{grid-template-columns:repeat(2,1fr)}.job{grid-template-columns:1fr}.fit{font-size:24px}}
</style></head><body><header><div><div class="mono">CAREER OPERATING SYSTEM</div><h1>RHOBEAR Finds</h1><p>Evidence-backed work, in motion.</p></div><div class="mono" id="state">LOADING</div></header><main><section class="stats" id="stats"></section><nav class="tabs"><button class="active" data-q="primary">Primary · $120k+</button><button data-q="bridge">Bridge · $50k+</button><button data-q="all">All qualified</button></nav><section class="jobs" id="jobs"></section></main><script>
let queue='primary';const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function load(){const s=await fetch('/api/status').then(r=>r.json());document.querySelector('#state').textContent=s.state.toUpperCase();document.querySelector('#stats').innerHTML=[['JOBS',s.jobs],['SCORED',s.scored],['ALERTS',s.pending_alerts],['APPLICATIONS',s.applications]].map(x=>`<div class="stat"><span>${x[0]}</span><strong>${x[1]}</strong></div>`).join('');const jobs=await fetch('/api/jobs?queue='+queue+'&limit=25').then(r=>r.json());document.querySelector('#jobs').innerHTML=jobs.map(j=>`<article class="card job"><div><div class="mono">${esc(j.verdict)} · ${esc(j.lane)}</div><h2>${esc(j.title)}</h2><p>${esc(j.company)} · ${esc(j.location)} · ${j.salary_min?'$'+j.salary_min.toLocaleString()+'–$'+(j.salary_max||j.salary_min).toLocaleString():'salary undisclosed'}</p><div class="tags"><span class="tag">FIT ${j.fit}</span><span class="tag">CAPABILITY ${j.capability_fit??'—'}</span><span class="tag">EVIDENCE ${j.evidence_strength??'—'}</span><span class="tag">INTERVIEW ${j.interview_probability??'—'}</span></div><div class="actions"><a class="action primary" target="_blank" href="${esc(j.direct_url||j.url)}">Open application</a>${j.resume_download?`<a class="action" href="${esc(j.resume_download.download_path)}">Get résumé</a>`:''}${j.verdict==='APPLY_NOW'||j.verdict==='APPLY_BRIDGE'?`<button class="action" onclick="approve('${esc(j.id)}')">Approve this job</button>`:''}</div></div><div class="fit">${j.fit}</div></article>`).join('')||'<div class="card">No jobs in this queue yet. Worker keeps searching.</div>'}async function approve(id){const r=await fetch('/api/jobs/'+encodeURIComponent(id)+'/approve',{method:'POST'});alert(r.ok?'Approved. Pocket Pal can start the browser run.':'Approval failed: '+await r.text());load()}document.querySelectorAll('.tabs button').forEach(b=>b.onclick=()=>{document.querySelectorAll('.tabs button').forEach(x=>x.classList.remove('active'));b.classList.add('active');queue=b.dataset.q;load()});load();setInterval(load,60000);
</script></body></html>'''

class Handler(BaseHTTPRequestHandler):
 def _send(self,status,body,ctype='application/json'):
  self.send_response(status); self.send_header('Content-Type',ctype); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(body if isinstance(body,bytes) else body.encode())
 def _body(self):
  n=int(self.headers.get('Content-Length','0')); return json.loads(self.rfile.read(n) or b'{}')
 def do_GET(self):
  u=urlparse(self.path); path=u.path; q=parse_qs(u.query)
  try:
   if path=='/': return self._send(200,dashboard(),'text/html; charset=utf-8')
   if path=='/healthz': return self._send(200,_json_bytes({'ok':True,'service':BRAND}))
   if path=='/api/status': return self._send(200,_json_bytes(career.status()))
   if path=='/api/jobs': return self._send(200,_json_bytes(career.top_jobs(int(q.get('limit',['25'])[0]),q.get('queue',['all'])[0])))
   if path.startswith('/api/jobs/'):
    jid=path.split('/')[3]
    if path.endswith('/events'): return self._send(200,_json_bytes(career.application_events(jid)))
    return self._send(200,_json_bytes(career.application_status(jid) or {}))
   if path.startswith('/api/artifacts/'):
    aid=career.verify_artifact_token(q.get('token',[''])[0]) if q.get('token') else None
    if not aid:
     # Dashboard receives a signed redirect instead of raw file access.
     try: aid=int(path.rsplit('/',1)[1])
     except ValueError: return self._send(404,b'not found','text/plain')
     return self._send(302,b'', 'text/plain')
    c=db.connect(); row=c.execute('select * from artifacts where id=?',(aid,)).fetchone(); c.close()
    if not row or not pathlib.Path(row['path']).is_file(): return self._send(404,b'not found','text/plain')
    self.send_response(200); self.send_header('Content-Type',row['mime_type'] or mimetypes.guess_type(row['path'])[0] or 'application/octet-stream'); self.send_header('Content-Disposition',f'attachment; filename="{pathlib.Path(row["path"]).name}"'); self.end_headers(); self.wfile.write(pathlib.Path(row['path']).read_bytes()); return
   return self._send(404,b'not found','text/plain')
  except Exception as exc: return self._send(500,_json_bytes({'error':str(exc)}))
 def do_POST(self):
  path=urlparse(self.path).path
  try:
   if path.startswith('/api/jobs/') and path.endswith('/approve'): return self._send(200,_json_bytes(career.approve_job(path.split('/')[3])))
   if path.startswith('/api/jobs/') and path.endswith('/reject'): return self._send(200,_json_bytes(career.reject_job(path.split('/')[3],reason=self._body().get('reason','Rejected by owner'))))
   if path.startswith('/api/jobs/') and path.endswith('/start'): return self._send(200,_json_bytes(career.start_application(path.split('/')[3])))
   return self._send(404,b'not found','text/plain')
  except PermissionError as exc: return self._send(403,_json_bytes({'error':str(exc)}))
  except Exception as exc: return self._send(500,_json_bytes({'error':str(exc)}))

def serve(): ThreadingHTTPServer((HOST,PORT),Handler).serve_forever()
if __name__=='__main__': serve()
