"""Where state lives.

One rule: writable state (the SQLite DB, your private config, generated
résumés, portfolios, sessions) lives under a single HOME root. Read-only
assets that ship with the app (the dashboard HTML, config *defaults*) live in
the package/bundle.

Default HOME is the repo folder — so a `pip install -e .` / `run.sh` checkout
behaves exactly as it always has, and the tests are unaffected. HOME redirects
only when it must:
  * FINDS_HOME is set explicitly, or
  * the app is running as a frozen PyInstaller build (writing into the
    read-only extraction dir would be wrong), where it defaults to a per-user
    data directory.

When HOME is redirected away from the repo, the framework config defaults
(credits.yaml, thresholds.yaml, filters.json, sources.yaml, and the *.example
templates) are seeded into HOME/config on first run from the bundled copies.
"""
from __future__ import annotations

import os
import pathlib
import sys

_PKG = pathlib.Path(__file__).resolve().parent          # .../jobhunt
_REPO = _PKG.parent                                     # repo root (dev checkout)

# Read-only defaults that ship with the app. In a frozen build PyInstaller
# unpacks bundled data under sys._MEIPASS; otherwise they're in the repo.
if getattr(sys, "frozen", False):
    _BUNDLE = pathlib.Path(getattr(sys, "_MEIPASS", _REPO))
    BUNDLE_CONFIG = _BUNDLE / "config"
else:
    BUNDLE_CONFIG = _REPO / "config"

_SEED_FILES = ("credits.yaml", "thresholds.yaml", "filters.json", "sources.yaml",
               "candidate.example.yaml", "evidence_claims.example.yaml")


def _default_home() -> pathlib.Path:
    override = os.environ.get("FINDS_HOME")
    if override:
        return pathlib.Path(override).expanduser()
    if getattr(sys, "frozen", False):
        base = (os.environ.get("LOCALAPPDATA")
                or os.environ.get("XDG_DATA_HOME")
                or os.path.expanduser("~/.local/share"))
        return pathlib.Path(base) / "RHOBEAR Finds"
    return _REPO


ROOT = _default_home()

_ready = False


def ensure() -> pathlib.Path:
    """Make HOME usable: create dirs and, if HOME isn't the repo, seed the
    framework config defaults. Cheap and idempotent; safe to call repeatedly."""
    global _ready
    if _ready:
        return ROOT
    try:
        (ROOT / "config").mkdir(parents=True, exist_ok=True)
        (ROOT / "data" / "sessions").mkdir(parents=True, exist_ok=True)
        (ROOT / "out" / "generated").mkdir(parents=True, exist_ok=True)
        (ROOT / "documents").mkdir(parents=True, exist_ok=True)
        if ROOT.resolve() != _REPO.resolve():
            for name in _SEED_FILES:
                dst = ROOT / "config" / name
                src = BUNDLE_CONFIG / name
                if not dst.exists() and src.exists():
                    dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    except OSError:
        pass
    _ready = True
    return ROOT


# Seed on import so every module that computes paths from ROOT sees a ready home.
ensure()
