#!/usr/bin/env python3
"""Patch zendriver's add_argument substring guard (automatiq venv).

Zendriver 0.15.5 blocks raw CLI flags by SUBSTRING: any argument containing
"lang" is rejected because --lang is reserved for a Config attribute. On this
machine the owner's username is `slang`, so automatiq's extension path
(C:\\Users\\slang\\AppData\\...) contained "lang" and every recording died at
browser launch with:
    '"--load-extension=...slang..." not allowed. please use one of the
     attributes of the Config object to set it'

Fix: match whole flag names (before any '=') instead of substrings. The same
flags stay blocked (--headless, --user-data-dir, --data-dir, --no-sandbox,
--lang); innocent paths containing those letters pass.

Idempotent. Run:  python packaging/patch-zendriver-slang.py
"""
import pathlib
import sys

VENV = pathlib.Path(__file__).resolve().parent.parent / ".venv-automatiq"
TARGET = VENV / "Lib" / "site-packages" / "zendriver" / "core" / "config.py"

OLD = '''    def add_argument(self, arg: str) -> None:
        if any(
            x in arg.lower()
            for x in [
                "headless",
                "data-dir",
                "data_dir",
                "no-sandbox",
                "no_sandbox",
                "lang",
            ]
        ):'''
NEW = '''    def add_argument(self, arg: str) -> None:
        # RHOBEAR patch (2026-08-31): exact-flag matching, not substring.
        # The substring guard rejected ANY argument containing "lang" —
        # including extension paths under C:\\Users\\sl\\ang\\..., which made
        # recording impossible on machines whose username contains those
        # letters. Whole-flag comparison keeps the same flags reserved.
        flag = arg.lower().split("=", 1)[0].replace("_", "-")
        if flag in (
            "--headless",
            "--user-data-dir",
            "--data-dir",
            "--no-sandbox",
            "--lang",
        ):'''

def main() -> int:
    if not TARGET.exists():
        print(f"zendriver config not found: {TARGET}")
        return 1
    src = TARGET.read_text(encoding="utf-8")
    if "RHOBEAR patch" in src:
        print("already patched — nothing to do")
        return 0
    if OLD not in src:
        print("expected block not found; zendriver version changed — patch manually")
        return 1
    TARGET.write_text(src.replace(OLD, NEW), encoding="utf-8")
    print(f"patched: {TARGET}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
