"""Firecrawl search fallback for broad bridge-work discovery.

Uses the official search endpoint only when FIRECRAWL_API_KEY is present. Search
results remain discovery candidates until their linked posting is researched.
"""
from __future__ import annotations
import hashlib, os, re, requests
from ._util import is_remote

NAME="firecrawl"
API="https://api.firecrawl.dev/v2/search"

QUERIES=[
 "operations manager jobs Anaheim CA $50000",
 "general manager jobs Anaheim CA $50000",
 "office manager jobs Anaheim CA $50000",
 "movie theater manager jobs Orange County CA",
 "remote operations manager jobs United States $50000",
 "remote web production manager jobs United States",
]

def configured(): return bool(os.environ.get("FIRECRAWL_API_KEY"))

def fetch(limit=10):
 key=os.environ.get("FIRECRAWL_API_KEY")
 if not key: return []
 out=[]
 for query in QUERIES:
  r=requests.post(API,headers={"Authorization":f"Bearer {key}","Content-Type":"application/json"},json={"query":query,"limit":limit,"sources":["web"]},timeout=60); r.raise_for_status()
  data=r.json().get("data",{}).get("web",[])
  for item in data:
   url=item.get("url") or ""; title=item.get("title") or ""; desc=item.get("description") or ""
   if not url or not title: continue
   company=re.split(r"\s[-|]\s",title)[-1][:120]
   stable_id=hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
   out.append({"id":f"firecrawl:{stable_id}","provider":NAME,"company":company,"title":title[:240],"location":"Remote" if "remote" in (title+desc).lower() else "Anaheim / Orange County","remote":is_remote(title,desc),"url":url,"description":desc,"posted_at":None})
 return out
