"""Frozen-build / one-click entry point.

PyInstaller runs the entry script as top-level ``__main__`` with no package
context, so it must use an ABSOLUTE import — a relative ``from . import`` here
would raise "attempted relative import with no known parent package" and the
EXE would never start. This thin launcher imports the real ``main`` from the
package (which then uses normal intra-package imports).
"""
from jobhunt.desktop import main

if __name__ == "__main__":
    main()
