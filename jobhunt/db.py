"""SQLite persistence for the career operating system.

The migration is deliberately additive: the original harvested jobs and 185 scores stay
available, while every derived decision gains provenance hashes and stale-state tracking.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "jobs.db"


SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  provider TEXT NOT NULL,
  external_id TEXT,
  company TEXT NOT NULL,
  title TEXT NOT NULL,
  location TEXT,
  remote INTEGER DEFAULT 0,
  url TEXT NOT NULL,
  description TEXT,
  first_seen TEXT NOT NULL,
  last_seen TEXT NOT NULL,
  direct_url TEXT,
  salary_min INTEGER,
  salary_max INTEGER,
  salary_currency TEXT,
  compensation_text TEXT,
  employment_type TEXT,
  travel_percent INTEGER,
  management_scope TEXT,
  lane TEXT,
  posting_hash TEXT,
  UNIQUE(provider, external_id),
  UNIQUE(provider, url)
);

CREATE TABLE IF NOT EXISTS scores (
  job_id INTEGER PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
  fit INTEGER NOT NULL DEFAULT 0,
  verdict TEXT NOT NULL DEFAULT 'PASS',
  reasons TEXT NOT NULL DEFAULT '[]',
  gaps TEXT NOT NULL DEFAULT '[]',
  hooks TEXT NOT NULL DEFAULT '[]',
  model TEXT,
  scored_at TEXT,
  capability_fit INTEGER,
  evidence_strength INTEGER,
  transition_risk INTEGER,
  compatibility INTEGER,
  interview_probability INTEGER,
  lane TEXT,
  blocker TEXT,
  study_plan TEXT NOT NULL DEFAULT '[]',
  profile_hash TEXT,
  evidence_hash TEXT,
  filter_hash TEXT,
  posting_hash TEXT,
  stale INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS applications (
  id INTEGER PRIMARY KEY,
  job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  status TEXT NOT NULL DEFAULT 'discovered',
  notes TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(job_id)
);

CREATE TABLE IF NOT EXISTS job_snapshots (
  id INTEGER PRIMARY KEY,
  job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  posting_hash TEXT NOT NULL,
  payload TEXT NOT NULL,
  captured_at TEXT NOT NULL,
  UNIQUE(job_id, posting_hash)
);

CREATE TABLE IF NOT EXISTS evidence_claims (
  claim_id TEXT PRIMARY KEY,
  competency TEXT NOT NULL,
  claim TEXT NOT NULL,
  ownership_role TEXT NOT NULL,
  production_status TEXT NOT NULL,
  evidence_date TEXT,
  confidence TEXT NOT NULL,
  public_safety TEXT NOT NULL,
  transferable_skills TEXT NOT NULL DEFAULT '[]',
  sources TEXT NOT NULL DEFAULT '[]',
  source_status TEXT NOT NULL DEFAULT 'unverified',
  claim_hash TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS skill_grades (
  competency TEXT PRIMARY KEY,
  grade TEXT NOT NULL,
  evidence_confidence INTEGER NOT NULL,
  market_readiness INTEGER NOT NULL,
  rationale TEXT NOT NULL,
  evidence_claim_ids TEXT NOT NULL DEFAULT '[]',
  evidence_hash TEXT NOT NULL,
  graded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS company_research (
  id INTEGER PRIMARY KEY,
  job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  company TEXT NOT NULL,
  dossier TEXT NOT NULL,
  sources TEXT NOT NULL DEFAULT '[]',
  researched_at TEXT NOT NULL,
  expires_at TEXT,
  research_hash TEXT NOT NULL,
  UNIQUE(job_id, research_hash)
);

CREATE TABLE IF NOT EXISTS artifacts (
  id INTEGER PRIMARY KEY,
  job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
  kind TEXT NOT NULL,
  lane TEXT,
  path TEXT NOT NULL,
  mime_type TEXT,
  content_hash TEXT NOT NULL,
  profile_hash TEXT,
  evidence_hash TEXT,
  posting_hash TEXT,
  public_safety TEXT NOT NULL DEFAULT 'private',
  created_at TEXT NOT NULL,
  UNIQUE(kind, path, content_hash)
);

CREATE TABLE IF NOT EXISTS alerts (
  id INTEGER PRIMARY KEY,
  job_id INTEGER REFERENCES jobs(id) ON DELETE CASCADE,
  priority TEXT NOT NULL DEFAULT 'normal',
  subject TEXT NOT NULL,
  body TEXT NOT NULL,
  payload TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  surfaced_at TEXT,
  acknowledged_at TEXT,
  UNIQUE(job_id, subject)
);

CREATE TABLE IF NOT EXISTS agent_events (
  id INTEGER PRIMARY KEY,
  event_type TEXT NOT NULL,
  job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
  details TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS application_events (
  id INTEGER PRIMARY KEY,
  job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  event_type TEXT NOT NULL,
  actor TEXT NOT NULL DEFAULT 'system',
  details TEXT NOT NULL DEFAULT '{}',
  job_hash TEXT,
  profile_hash TEXT,
  evidence_hash TEXT,
  resume_hash TEXT,
  browser_run_id TEXT,
  result TEXT,
  error TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS run_cycles (
  id INTEGER PRIMARY KEY,
  cycle_key TEXT NOT NULL UNIQUE,
  trigger TEXT NOT NULL,
  status TEXT NOT NULL,
  started_at TEXT NOT NULL,
  completed_at TEXT,
  stats TEXT NOT NULL DEFAULT '{}',
  error TEXT
);

CREATE TABLE IF NOT EXISTS system_state (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_last_seen ON jobs(last_seen);
CREATE INDEX IF NOT EXISTS idx_jobs_lane ON jobs(lane);
CREATE INDEX IF NOT EXISTS idx_scores_rank ON scores(stale, verdict, fit DESC);
CREATE INDEX IF NOT EXISTS idx_applications_status ON applications(status);
CREATE INDEX IF NOT EXISTS idx_alerts_pending ON alerts(surfaced_at, acknowledged_at, priority);
CREATE INDEX IF NOT EXISTS idx_snapshots_job ON job_snapshots(job_id, captured_at DESC);
CREATE INDEX IF NOT EXISTS idx_application_events_job ON application_events(job_id, created_at DESC);
"""


JOB_ADDITIONS = {
    "external_id": "TEXT",
    "direct_url": "TEXT",
    "salary_min": "INTEGER",
    "salary_max": "INTEGER",
    "salary_currency": "TEXT",
    "compensation_text": "TEXT",
    "employment_type": "TEXT",
    "travel_percent": "INTEGER",
    "management_scope": "TEXT",
    "lane": "TEXT",
    "posting_hash": "TEXT",
}

SCORE_ADDITIONS = {
    "capability_fit": "INTEGER",
    "evidence_strength": "INTEGER",
    "transition_risk": "INTEGER",
    "compatibility": "INTEGER",
    "interview_probability": "INTEGER",
    "lane": "TEXT",
    "blocker": "TEXT",
    "study_plan": "TEXT NOT NULL DEFAULT '[]'",
    "profile_hash": "TEXT",
    "evidence_hash": "TEXT",
    "filter_hash": "TEXT",
    "posting_hash": "TEXT",
    "stale": "INTEGER NOT NULL DEFAULT 1",
    # v3 grading. `fit` (does he want it) and `odds` (would they hire him) are
    # kept apart on purpose; `grade_value`/`grade` are the ranked blend of the two.
    # Added additively so existing scored rows survive the upgrade.
    "odds": "INTEGER",
    "grade_value": "INTEGER",
    "grade": "TEXT",
    "location_score": "INTEGER",
    "comp_score": "INTEGER",
    "seniority_reach": "INTEGER",
    "eligible": "INTEGER NOT NULL DEFAULT 1",
    "geo_scope": "TEXT",
    "geo_country": "TEXT",
    "geo_reason": "TEXT",
    "pay_low": "INTEGER",
    "pay_high": "INTEGER",
    "pay_kind": "TEXT",
    "pay_confidence": "TEXT",
    "pay_text": "TEXT",
    "matched_evidence": "TEXT NOT NULL DEFAULT '[]'",
    # "career" (tech, the destination) vs "bridge" (honest employment that funds
    # getting there). Graded on different scales; see grade.py.
    "track": "TEXT NOT NULL DEFAULT 'career'",
    "exit_cost": "INTEGER",
    "days_to_ready": "INTEGER",
    "readiness": "TEXT",
    "background_flags": "TEXT NOT NULL DEFAULT '[]'",
    "fair_chance": "INTEGER NOT NULL DEFAULT 0",
}


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def stable_hash(value: Any) -> str:
    if isinstance(value, bytes):
        raw = value
    elif isinstance(value, str):
        raw = value.encode("utf-8")
    else:
        raw = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _columns(con: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}


def _ensure_columns(con: sqlite3.Connection, table: str, additions: Mapping[str, str]) -> None:
    have = _columns(con, table)
    for name, declaration in additions.items():
        if name not in have:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {name} {declaration}")


def migrate(con: sqlite3.Connection) -> None:
    # Existing installations predate the extended columns, so add those before
    # executing indexes that reference them.
    con.executescript("""
    CREATE TABLE IF NOT EXISTS jobs (
      id TEXT PRIMARY KEY, provider TEXT NOT NULL, external_id TEXT,
      company TEXT NOT NULL, title TEXT NOT NULL, location TEXT, remote INTEGER DEFAULT 0,
      url TEXT NOT NULL, description TEXT, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
      UNIQUE(provider, external_id), UNIQUE(provider, url)
    );
    CREATE TABLE IF NOT EXISTS scores (
      job_id INTEGER PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
      fit INTEGER NOT NULL DEFAULT 0, verdict TEXT NOT NULL DEFAULT 'PASS',
      reasons TEXT NOT NULL DEFAULT '[]', gaps TEXT NOT NULL DEFAULT '[]',
      hooks TEXT NOT NULL DEFAULT '[]', model TEXT, scored_at TEXT
    );
    CREATE TABLE IF NOT EXISTS applications (
      id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
      status TEXT NOT NULL DEFAULT 'discovered', notes TEXT,
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(job_id)
    );
    """)
    _ensure_columns(con, "jobs", JOB_ADDITIONS)
    _ensure_columns(con, "scores", SCORE_ADDITIONS)
    # Local checkouts predate the approval-ledger columns; the VPS got them at
    # deploy time. Additive, so both shapes converge.
    _ensure_columns(con, "applications", {
        "created_at": "TEXT",
        "updated_at": "TEXT",
    })
    con.executescript(SCHEMA)
    if get_state(con, "legacy_scores_invalidated") is None:
        con.execute("UPDATE scores SET stale=1 WHERE profile_hash IS NULL OR evidence_hash IS NULL OR filter_hash IS NULL OR posting_hash IS NULL")
        set_state(con, "legacy_scores_invalidated", True)
    if get_state(con, "career_status") is None:
        set_state(con, "career_status", "active")
    con.commit()


def connect(path: str | pathlib.Path | None = None) -> sqlite3.Connection:
    db_path = pathlib.Path(path) if path else DEFAULT_DB
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=30000")
    con.execute("PRAGMA foreign_keys=ON")
    migrate(con)
    return con


def posting_hash(row: Mapping[str, Any]) -> str:
    return stable_hash({
        "provider": row.get("provider"),
        "external_id": row.get("external_id"),
        "company": row.get("company"),
        "title": row.get("title"),
        "location": row.get("location"),
        "remote": bool(row.get("remote")),
        "url": row.get("url"),
        "description": row.get("description"),
        "salary_min": row.get("salary_min"),
        "salary_max": row.get("salary_max"),
        "employment_type": row.get("employment_type"),
        "travel_percent": row.get("travel_percent"),
    })

def infer_fields(row: dict[str, Any]) -> dict[str, Any]:
    """Extract conservative salary/employment/travel fields from public posting text."""
    text = " ".join(str(row.get(k) or "") for k in ("description", "title", "location"))
    money = [int(x.replace(',', '')) for x in re.findall(r"\$\s*([0-9]{2,3}(?:,[0-9]{3})?)\s*(?:k)?", text, re.I)]
    if money and max(money) < 1000: money = [x * 1000 for x in money]
    if money:
        if not row.get("salary_min"): row["salary_min"] = min(money)
        if not row.get("salary_max"): row["salary_max"] = max(money)
        row.setdefault("salary_currency", "USD")
    low=text.lower()
    if not row.get("employment_type"):
        row["employment_type"] = "contract_to_hire" if "contract to hire" in low or "contract-to-hire" in low else "full_time" if "full-time" in low or "full time" in low else None
    if row.get("travel_percent") is None:
        m=re.search(r"(?:up to|approximately|about)\s+(\d{1,2})%\s+travel", low)
        if m: row["travel_percent"] = int(m.group(1))
    return row


def _row_id(con: sqlite3.Connection, provider: str, external_id: str | None, url: str) -> str:
    if external_id:
        row = con.execute("SELECT id FROM jobs WHERE id=? OR (provider=? AND external_id=?)", (external_id, provider, external_id)).fetchone()
        if row:
            return str(row[0])
    row = con.execute("SELECT id FROM jobs WHERE provider=? AND url=?", (provider, url)).fetchone()
    if not row:
        raise RuntimeError("upserted job could not be reloaded")
    return str(row[0])


def upsert_jobs(con: sqlite3.Connection, rows: Iterable[Mapping[str, Any]]) -> tuple[int, int]:
    created = seen = 0
    timestamp = now()
    for source in rows:
        row = dict(source)
        row = infer_fields(row)
        provider = str(row.get("provider") or "unknown")
        external_id = str(row.get("external_id") or row.get("id") or row.get("url"))
        url = str(row.get("url") or "")
        if not url:
            continue
        job_key = str(row.get("id") or external_id)
        before = con.execute("SELECT id,posting_hash FROM jobs WHERE id=? OR (provider=? AND url=?) LIMIT 1", (job_key, provider, url)).fetchone()
        phash = posting_hash({**row, "provider": provider, "external_id": external_id})
        values = (
            job_key, provider, external_id, str(row.get("company") or "Unknown"), str(row.get("title") or "Untitled"),
            str(row.get("location") or ""), int(bool(row.get("remote"))), url,
            str(row.get("description") or ""), timestamp, timestamp,
            str(row.get("direct_url") or url), row.get("salary_min"), row.get("salary_max"),
            row.get("salary_currency") or "USD", row.get("compensation_text"), row.get("employment_type"),
            row.get("travel_percent"), row.get("management_scope"), row.get("lane"), phash,
        )
        con.execute(
            """INSERT INTO jobs
               (id,provider,external_id,company,title,location,remote,url,description,first_seen,last_seen,
                direct_url,salary_min,salary_max,salary_currency,compensation_text,employment_type,
                travel_percent,management_scope,lane,posting_hash)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET
                 company=excluded.company,title=excluded.title,location=excluded.location,
                 remote=excluded.remote,url=excluded.url,description=excluded.description,last_seen=excluded.last_seen,
                 direct_url=excluded.direct_url,salary_min=COALESCE(excluded.salary_min,jobs.salary_min),
                 salary_max=COALESCE(excluded.salary_max,jobs.salary_max),
                 salary_currency=COALESCE(excluded.salary_currency,jobs.salary_currency),
                 compensation_text=COALESCE(excluded.compensation_text,jobs.compensation_text),
                 employment_type=COALESCE(excluded.employment_type,jobs.employment_type),
                 travel_percent=COALESCE(excluded.travel_percent,jobs.travel_percent),
                 management_scope=COALESCE(excluded.management_scope,jobs.management_scope),
                 lane=COALESCE(excluded.lane,jobs.lane),posting_hash=excluded.posting_hash""",
            values,
        )
        job_id = _row_id(con, provider, external_id, url)
        payload = {k: row.get(k) for k in sorted(row)}
        payload.update({"provider": provider, "external_id": external_id, "posting_hash": phash})
        con.execute(
            "INSERT OR IGNORE INTO job_snapshots(job_id,posting_hash,payload,captured_at) VALUES (?,?,?,?)",
            (job_id, phash, json.dumps(payload, ensure_ascii=False, default=str), timestamp),
        )
        if before:
            seen += 1
            if before["posting_hash"] != phash:
                con.execute("UPDATE scores SET stale=1 WHERE job_id=?", (job_id,))
        else:
            created += 1
    con.commit()
    return created, seen


def get_state(con: sqlite3.Connection, key: str, default: Any = None) -> Any:
    row = con.execute("SELECT value FROM system_state WHERE key=?", (key,)).fetchone()
    if not row:
        return default
    try:
        return json.loads(row[0])
    except (json.JSONDecodeError, TypeError):
        return row[0]


def set_state(con: sqlite3.Connection, key: str, value: Any) -> None:
    encoded = json.dumps(value, ensure_ascii=False, default=str)
    con.execute(
        """INSERT INTO system_state(key,value,updated_at) VALUES (?,?,?)
           ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at""",
        (key, encoded, now()),
    )


def event(con: sqlite3.Connection, event_type: str, details: Any = None, job_id: int | None = None) -> int:
    cur = con.execute(
        "INSERT INTO agent_events(event_type,job_id,details,created_at) VALUES (?,?,?,?)",
        (event_type, job_id, json.dumps(details or {}, ensure_ascii=False, default=str), now()),
    )
    con.commit()
    return int(cur.lastrowid)


def application_event(con: sqlite3.Connection, job_id: str, event_type: str, *, actor: str = "system",
                      details: Any = None, result: str | None = None, error: str | None = None,
                      browser_run_id: str | None = None, resume_hash: str | None = None) -> int:
    """Append a tamper-evident application event with current provenance hashes."""
    job = con.execute("SELECT posting_hash FROM jobs WHERE id=?", (job_id,)).fetchone()
    score = con.execute("SELECT profile_hash,evidence_hash FROM scores WHERE job_id=?", (job_id,)).fetchone()
    cur = con.execute(
        """INSERT INTO application_events
           (job_id,event_type,actor,details,job_hash,profile_hash,evidence_hash,resume_hash,browser_run_id,result,error,created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (job_id, event_type, actor, json.dumps(details or {}, ensure_ascii=False, default=str),
         job[0] if job else None, score[0] if score else None, score[1] if score else None,
         resume_hash, browser_run_id, result, error, now()),
    )
    con.commit()
    return int(cur.lastrowid)
