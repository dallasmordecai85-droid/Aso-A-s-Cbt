# PyInstaller build for native desktop shell (WebView2 on Windows)
import os
from PyInstaller.utils.hooks import collect_submodules, collect_data_files
hidden=["openpyxl.cell._writer"]
for pkg in ("waitress","openpyxl","webview"):
    try: hidden += collect_submodules(pkg)
    except Exception: pass
try: mpl_datas=collect_data_files("matplotlib")
except Exception: mpl_datas=[]
try: hidden += collect_submodules("matplotlib")
except Exception: pass
try: webview_datas=collect_data_files("webview")
except Exception: webview_datas=[]
a=Analysis(["desktop_launcher.py"], pathex=["."], binaries=[], datas=[("templates","templates"),("static","static")]+mpl_datas+webview_datas, hiddenimports=hidden, hookspath=[], runtime_hooks=[], excludes=["tkinter","scipy","IPython","pytest","notebook"], noarchive=False)
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name="ASO_AS_CBT_EXAM_PREP",debug=False,strip=False,upx=False,console=False,icon="asoas.ico" if os.path.exists("asoas.ico") else None)
coll=COLLECT(exe,a.binaries,a.datas,strip=False,upx=False,name="ASO_AS_CBT_EXAM_PREP")
