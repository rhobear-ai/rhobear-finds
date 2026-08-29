"""SQLite store. One row per posting, one row per application attempt."""
import sqlite3, pathlib, datetime

DB_PATH = pathlib.Path(__file__).resolve().parent.parent / "data" / "jobs.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id            TEXT PRIMARY KEY,      -- provider:token:jobid
    provider      TEXT NOT NULL,
    company       TEXT NOT NULL,
    title         TEXT NOT NULL,
    location      TEXT,
    remote        INTEGER DEFAULT 0,
    url           TEXT NOT NULL,
    description   TEXT,
    posted_at     TEXT,
    first_seen    TEXT NOT NULL,
    last_seen     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scores (
    job_id        TEXT PRIMARY KEY REFERENCES jobs(id),
    fit           INTEGER NOT NULL,      -- 0-100
    verdict       TEXT NOT NULL,         -- STRONG | WORTH_IT | STRETCH | NO
    reasons       TEXT,
    gaps          TEXT,
    hooks         TEXT,                  -- specific evidence from HIS docs to lead with
    model         TEXT,
    scored_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS applications (
    job_id        TEXT PRIMARY KEY REFERENCES jobs(id),
    status        TEXT NOT NULL,         -- queued|sent|replied|screen|onsite|offer|rejected|dead
    cv_path       TEXT,
    letter_path   TEXT,
    contact_name  TEXT,
    contact_email TEXT,
    sent_at       TEXT,
    followup_1    TEXT,
    followup_2    TEXT,
    notes         TEXT,
    updated_at    TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs(company);
CREATE INDEX IF NOT EXISTS idx_scores_fit   ON scores(fit DESC);
"""


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")   # concurrent readers + one writer
    con.execute("PRAGMA busy_timeout=30000")
    con.executescript(SCHEMA)
    return con


def upsert_jobs(con, rows):
    """rows: list of dicts. Returns (new, seen_again)."""
    new = again = 0
    ts = now()
    for r in rows:
        cur = con.execute("SELECT 1 FROM jobs WHERE id=?", (r["id"],))
        if cur.fetchone():
            con.execute("UPDATE jobs SET last_seen=? WHERE id=?", (ts, r["id"]))
            again += 1
        else:
            con.execute(
                """INSERT INTO jobs (id,provider,company,title,location,remote,url,
                   description,posted_at,first_seen,last_seen)
                   VALUES (:id,:provider,:company,:title,:location,:remote,:url,
                           :description,:posted_at,:ts,:ts)""",
                {**{"description": None, "posted_at": None, "location": None, "remote": 0},
                 **r, "ts": ts},
            )
            new += 1
    con.commit()
    return new, again
