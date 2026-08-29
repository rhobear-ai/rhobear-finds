"""Bright Data Dataset API - licensed LinkedIn / Indeed / Glassdoor job listings.

This is how the pipeline gets LinkedIn coverage WITHOUT putting the candidate's own
LinkedIn account anywhere near an automation flag. Bright Data collects and licenses the
data; we buy the records. Nothing logs in as the user, nothing is disguised, and the
account that matters - his - is never touched.

Key: D:\\rhobear-agent-vault\\brightdata\\api-key.txt  (customer hl_3a993085)

Flow: trigger -> snapshot_id -> poll progress -> download rows.
Triggers are ASYNC and cost credits, so this module is invoked explicitly
(`python -m jobhunt.harvest_brightdata`), never from the free ATS sweep.
"""
import os, time, pathlib, requests

from ._util import is_remote

NAME = "brightdata"
API = "https://api.brightdata.com"
KEY_FILE = pathlib.Path(r"D:\rhobear-agent-vault\brightdata\api-key.txt")

DATASETS = {
    "linkedin":  "gd_lpfll7v5hcqtkxl6l",   # Linkedin job listings information
    "indeed":    "gd_l4dx9j9sscpvs7no2",   # Indeed job listings information
    "glassdoor": "gd_lpfbbndm1xnopbrcr0",  # Glassdoor job listings information
}


def _key():
    k = os.environ.get("BRIGHTDATA_API_KEY")
    if not k and KEY_FILE.exists():
        k = KEY_FILE.read_text(encoding="utf-8").strip()
    if not k:
        raise RuntimeError(f"no Bright Data key in env or {KEY_FILE}")
    return k


def _h():
    return {"Authorization": f"Bearer {_key()}", "Content-Type": "application/json"}


def trigger(board, queries):
    """queries: [{"keyword": "...", "location": "...", "country": "US"}, ...]"""
    ds = DATASETS[board]
    r = requests.post(f"{API}/datasets/v3/trigger", headers=_h(), json=queries,
                      params={"dataset_id": ds, "include_errors": "true",
                              "type": "discover_new", "discover_by": "keyword"},
                      timeout=60)
    r.raise_for_status()
    return r.json()["snapshot_id"]


def wait(snapshot_id, timeout=1800, every=20):
    """Poll until the snapshot is ready. Returns the final status dict."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = requests.get(f"{API}/datasets/v3/progress/{snapshot_id}",
                         headers=_h(), timeout=30)
        r.raise_for_status()
        st = r.json()
        if st.get("status") == "ready":
            return st
        if st.get("status") in ("failed", "cancelled"):
            raise RuntimeError(f"snapshot {snapshot_id}: {st}")
        print(f"  {snapshot_id}: {st.get('status')} "
              f"({st.get('records', '?')} records)", flush=True)
        time.sleep(every)
    raise TimeoutError(f"snapshot {snapshot_id} not ready after {timeout}s")


def download(snapshot_id):
    r = requests.get(f"{API}/datasets/v3/snapshot/{snapshot_id}",
                     headers=_h(), params={"format": "json"}, timeout=300)
    r.raise_for_status()
    return r.json()


def normalise(rows, board):
    """Bright Data field names vary by dataset; map defensively."""
    out = []
    for j in rows:
        if not isinstance(j, dict):
            continue
        jid = (j.get("job_posting_id") or j.get("jobid") or j.get("id")
               or j.get("url") or "")
        if not jid:
            continue
        loc = j.get("job_location") or j.get("location") or ""
        title = j.get("job_title") or j.get("title") or ""
        out.append({
            "id": f"brightdata:{board}:{jid}",
            "provider": NAME,
            "company": (j.get("company_name") or j.get("company") or ""),
            "title": title,
            "location": loc,
            "remote": is_remote(loc, title, j.get("job_work_type")),
            "url": j.get("url") or j.get("job_url") or "",
            "description": (j.get("job_summary") or j.get("description")
                            or j.get("job_description") or ""),
            "posted_at": j.get("job_posted_date") or j.get("date_posted"),
        })
    return out


def fetch(board="linkedin", queries=None, snapshot_id=None):
    """Blocking end-to-end pull. Pass snapshot_id to resume an earlier trigger."""
    if snapshot_id is None:
        if not queries:
            raise ValueError("need queries or a snapshot_id")
        snapshot_id = trigger(board, queries)
        print(f"  triggered {board}: snapshot {snapshot_id}")
    wait(snapshot_id)
    return normalise(download(snapshot_id), board)
