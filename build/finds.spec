# PyInstaller spec for RHOBEAR Finds — a one-file desktop EXE.
#   build:  pyinstaller build/finds.spec --noconfirm --clean
# Produces dist/RHOBEAR-Finds(.exe). It starts the local board and opens the
# browser. Writable state (DB, your config, résumés) lives under a per-user
# data dir (%LOCALAPPDATA%\RHOBEAR Finds on Windows), NOT inside the bundle.
import pathlib
from PyInstaller.utils.hooks import collect_submodules

ROOT = pathlib.Path(SPECPATH).resolve().parent

datas = [
    (str(ROOT / "jobhunt" / "ui"), "jobhunt/ui"),   # dashboard.html + assets
    (str(ROOT / "config"), "config"),               # framework config defaults
]

a = Analysis(
    [str(ROOT / "jobhunt" / "desktop.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=collect_submodules("jobhunt"),
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "pytest", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)

_icon = ROOT / "jobhunt" / "ui" / "assets" / "finds.ico"

exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],   # onefile: everything inside EXE()
    name="RHOBEAR-Finds",
    console=True,          # keep a console so "close window to stop" is honest
    disable_windowed_traceback=False,
    icon=str(_icon) if _icon.exists() else None,
)
