"""Harvest postings from every configured source into data/jobs.db.

Run: python -m jobhunt.harvest [--only greenhouse,ashby]
"""
import sys, pathlib, argparse, traceback, yaml

from . import db
from .sources import REGISTRY

CONFIG = pathlib.Path(__file__).resolve().parent.parent / "config" / "sources.yaml"


def load_config():
    with open(CONFIG, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def run(only=None):
    cfg = load_config()
    con = db.connect()
    total_new = total_seen = 0
    failures = []

    for provider, tokens in cfg.items():
        if only and provider not in only:
            continue
        mod = REGISTRY.get(provider)
        if not mod:
            failures.append((provider, "-", "unknown provider"))
            continue
        for token in (tokens or [""]):
            try:
                rows = mod.fetch(token)
            except Exception as e:                    # noqa: BLE001
                failures.append((provider, token, f"{type(e).__name__}: {e}"))
                continue
            rows = [r for r in rows if r.get("url") and r.get("title")]
            new, again = db.upsert_jobs(con, rows)
            total_new += new
            total_seen += again
            label = f"{provider}/{token}" if token else provider
            print(f"  {label:<34} {len(rows):>5} postings  ({new} new)")

    print(f"\nharvest: {total_new} new, {total_seen} already known")
    if failures:
        print(f"\n{len(failures)} source(s) failed:")
        for p, t, err in failures:
            print(f"  {p}/{t}: {err}")
    con.close()
    return total_new, failures


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma-separated provider names")
    a = ap.parse_args()
    try:
        run(only=set(a.only.split(",")) if a.only else None)
    except Exception:
        traceback.print_exc()
        sys.exit(1)
