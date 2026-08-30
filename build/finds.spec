# PyInstaller spec for RHOBEAR Finds — a one-file desktop EXE.
#   build:  pyinstaller build/finds.spec --noconfirm --clean
# Produces dist/RHOBEAR-Finds(.exe). It opens as a real native app window
# (pywebview/WebView2), not a console + browser tab. Writable state (DB, your
# config, résumés) lives under a per-user data dir (%LOCALAPPDATA%\RHOBEAR
# Finds on Windows), NOT inside the bundle. pywebview's PyInstaller hook
# (bundled in pyinstaller-hooks-contrib) picks up its WebView2/pythonnet
# backend automatically — no manual hiddenimports needed for it.
import pathlib
from PyInstaller.utils.hooks import collect_submodules

ROOT = pathlib.Path(SPECPATH).resolve().parent

datas = [
    (str(ROOT / "jobhunt" / "ui"), "jobhunt/ui"),   # dashboard.html + assets
    (str(ROOT / "config"), "config"),               # framework config defaults
]

# career_mcp.py is an OPTIONAL MCP-server surface the desktop board never runs;
# collecting it would drag the whole mcp/uvicorn/starlette/pydantic tree into
# the EXE. Skip it so the desktop build stays lean.
_submods = [m for m in collect_submodules("jobhunt") if m != "jobhunt.career_mcp"]

# The app provably imports none of the scientific / browser-automation stack
# (grep of jobhunt/ confirms: only docx, reportlab, requests, yaml, mcp). These
# packages are present in this dev environment but are pure dead weight in the
# shipped EXE — excluding them takes the onefile from ~240 MB to a sane size.
_EXCLUDE = [
    "tkinter", "pytest", "IPython", "notebook", "mcp",
    "numpy", "pandas", "scipy", "torch", "torchvision", "torchaudio",
    "matplotlib", "playwright", "selenium", "sklearn", "scikit-learn",
    "cv2", "sympy", "numba", "tensorflow", "jax", "transformers",
]

a = Analysis(
    [str(ROOT / "finds_launch.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=_submods,
    hookspath=[],
    runtime_hooks=[],
    excludes=_EXCLUDE,
    noarchive=False,
)
pyz = PYZ(a.pure)

_icon = ROOT / "jobhunt" / "ui" / "assets" / "finds.ico"

exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],   # onefile: everything inside EXE()
    name="RHOBEAR-Finds",
    console=False,         # a real app window (pywebview), no console box
    disable_windowed_traceback=False,
    icon=str(_icon) if _icon.exists() else None,
)
