"""Generate honest, ATS-readable DOCX/PDF résumé variants from the canonical profile."""
from __future__ import annotations
import pathlib, re, json
from . import db, candidate
ROOT=pathlib.Path(__file__).resolve().parent.parent; OUT=ROOT/"out"/"generated"; DOC=ROOT/"documents"
LANE_FOCUS={"solutions":["AI systems delivery","Solutions engineering","Technical discovery and customer implementation","MCP/API integrations","Production operations and troubleshooting"],"platform":["Agent orchestration and RAG","Model routing and cost/reliability","Fine-tuning and GPU serving","Secure integrations and authentication","Product systems and technical program delivery"],"operations":["Revenue systems and enablement","Sales leadership and coaching","Web production and digital operations","Business systems and process design","Technical translation for revenue teams"]}
def text(lane="solutions", job=None):
 p=candidate.load(); ident=p["identity"]; pos=p["positioning"]; lines=[ident["name"],f'{ident["location"]} | {ident["phone"]} | {ident["email"]}',f'{ident["linkedin"]} | {ident["github"]}','',pos["headline"],pos["thesis"],'','CORE CAPABILITIES']+['• '+x for x in LANE_FOCUS.get(lane,LANE_FOCUS["solutions"])] + ['','SELECTED VERIFIED EVIDENCE']
 claims=candidate.claims().get("claims",[])
 for c in claims[:8]: lines.append('• '+c["claim"])
 lines += ['','EXPERIENCE']
 for h in p["history"]: lines += [f'{h["title"]} — {h["company"]} | {h["start"]}–{h["end"]}',*['• '+x for x in h.get("verified_points",[])]]
 lines += ['','CONTEXT','Founder/owner-operated technical product work, frequently using AI-assisted development workflows; represented honestly and not as salaried engineering employment or unaided hand-coding. Self-taught; no college degree. English and Spanish.']
 return '\n'.join(lines)
def generate(lane="solutions", job_id=None):
 OUT.mkdir(parents=True,exist_ok=True); DOC.mkdir(parents=True,exist_ok=True); content=text(lane,job_id); safe_job=re.sub(r"[^A-Za-z0-9._-]+","-",str(job_id)).strip("-") if job_id else "master"; stem=f"resume-{lane}"+(f"-job-{safe_job}" if job_id else "-master"); txt=DOC/(stem+".txt"); txt.write_text(content,encoding="utf-8")
 from docx import Document
 d=Document(); sec=d.sections[0]; sec.top_margin=sec.bottom_margin=__import__('docx').shared.Inches(.55)
 for i,line in enumerate(content.splitlines()):
  p=d.add_paragraph(); p.paragraph_format.space_after=__import__('docx').shared.Pt(2)
  r=p.add_run(line); r.bold=(i==0 or line in {"CORE CAPABILITIES","SELECTED VERIFIED EVIDENCE","EXPERIENCE","CONTEXT"}); r.font.name="Arial"; r.font.size=__import__('docx').shared.Pt(11 if i==0 else 9.5)
 docx=DOC/(stem+".docx"); d.save(docx)
 from reportlab.lib.pagesizes import letter; from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer; from reportlab.lib.styles import getSampleStyleSheet
 pdf=DOC/(stem+".pdf"); styles=getSampleStyleSheet(); story=[]
 for line in content.splitlines(): story.append(Paragraph(line.replace('&','&amp;') or '&nbsp;',styles['Heading2' if line in {"CORE CAPABILITIES","SELECTED VERIFIED EVIDENCE","EXPERIENCE","CONTEXT"} else 'BodyText'])); story.append(Spacer(1,3))
 SimpleDocTemplate(str(pdf),pagesize=letter,rightMargin=42,leftMargin=42,topMargin=36,bottomMargin=36).build(story)
 con=db.connect(); h=db.stable_hash(content)
 for path,mime in [(docx,'application/vnd.openxmlformats-officedocument.wordprocessingml.document'),(pdf,'application/pdf')]: con.execute("INSERT OR IGNORE INTO artifacts(job_id,kind,lane,path,mime_type,content_hash,profile_hash,evidence_hash,posting_hash,public_safety,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",(job_id,'resume',lane,str(path),mime,h,candidate.profile_hash(),candidate.evidence_hash(),None,'private',db.now()))
 con.commit(); con.close(); return {"lane":lane,"docx":str(docx),"pdf":str(pdf),"text":str(txt)}
if __name__=='__main__': print(json.dumps(generate(),indent=2))
