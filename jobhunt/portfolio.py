"""Generate sanitized smart-link portfolio from the evidence ledger."""
from pathlib import Path
from . import candidate, evidence
ROOT=Path(__file__).resolve().parent.parent
def build():
 evidence.sync(); p=candidate.public_view(); claims=candidate.claims().get('claims',[])
 cards=''.join(f'<article data-domain="{c["competency"]}"><h2>{c["competency"].replace("_"," ").title()}</h2><p>{c["claim"]}</p></article>' for c in claims if c.get('public_safe') is True)
 html=f'''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{p['identity']['name']} — technical operator</title><style>:root{{color-scheme:dark;--bg:#11162b;--ink:#eef0ff;--amber:#f2ae52;--muted:#a9aecb}}*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:16px Georgia,serif}}main{{max-width:1100px;margin:auto;padding:48px 24px}}nav{{position:sticky;top:0;padding:16px 0;background:var(--bg);font:12px monospace}}a{{color:var(--amber);margin-right:18px}}h1,h2{{font-family:Arial,sans-serif}}h1{{font-size:clamp(38px,7vw,76px);max-width:800px}}.eyebrow{{font:12px monospace;color:var(--amber);text-transform:uppercase}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px}}article{{border:1px solid #303759;padding:20px;background:#171d38}}article p{{line-height:1.5;color:var(--muted)}}section{{padding:48px 0}}</style><main><nav><a href="#solutions">solutions</a><a href="#platform">platform</a><a href="#operations">operations</a><a href="#revenue">revenue</a></nav><p class="eyebrow">sodium & indigo / evidence dispatch</p><h1>{p['positioning']['headline']}</h1><p>{p['positioning']['thesis']}</p><section id="solutions"><p class="eyebrow">solutions</p><div class="grid">{cards}</div></section></main>'''
 out=ROOT/'out'/'portfolio.html'; out.parent.mkdir(exist_ok=True); out.write_text(html,encoding='utf-8'); return str(out)
if __name__=='__main__': print(build())
