# Recipe that turns the portal into a stand-alone app (no Python needed to run it).
# Build:  pyinstaller --noconfirm --clean cbt_portal.spec      (or double-click build_windows_app.bat)
import os
from PyInstaller.utils.hooks import collect_submodules, collect_data_files

hidden = ["openpyxl.cell._writer"]
try:
    mpl_datas = collect_data_files("matplotlib")
except Exception:
    mpl_datas = []
try:
    hidden += collect_submodules("matplotlib")
except Exception:
    pass
for package in ("waitress", "openpyxl"):
    try:
        hidden += collect_submodules(package)
    except Exception:
        pass

a = Analysis(
    ["app.py"],
    pathex=["."],
    binaries=[],
    datas=[("templates", "templates"), ("static", "static")] + mpl_datas,
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "scipy", "IPython", "pytest", "notebook"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ASO_AS_CBT_EXAM_PREP",
    debug=False,
    strip=False,
    upx=False,
    console=True,                       # the window shows the address and stays open while the portal runs
    icon="asoas.ico" if os.path.exists("asoas.ico") else None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="ASO_AS_CBT_EXAM_PREP")
