# PyInstaller 빌드 설정. 맥은 repo-sync.app, 윈도우는 repo-sync.exe 한 파일을 만든다.
#   pyinstaller --noconfirm repo-sync.spec
import re
import sys
from pathlib import Path

version = re.search(r'__version__ = "(.+?)"', Path("repo_sync/__init__.py").read_text()).group(1)

a = Analysis(["run.py"], pathex=["."], excludes=["tkinter", "pytest"])
pyz = PYZ(a.pure)

if sys.platform == "darwin":
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="repo-sync", console=False)
    coll = COLLECT(exe, a.binaries, a.datas, name="repo-sync")
    app = BUNDLE(
        coll,
        name="repo-sync.app",
        bundle_identifier="io.github.leekh4232.repo-sync",
        version=version,
        info_plist={"NSHighResolutionCapable": True, "CFBundleDisplayName": "repo-sync"},
    )
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="repo-sync", console=False)
