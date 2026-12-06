# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

root = Path(SPECPATH).resolve().parent
datas = []
binaries = []
hiddenimports = [
    "utils", "interactive_engine", "interaction_3d",
    "scientific_records", "rcsb_pdb", "panligra_version", "pdbqt_preparation",
]

for package in ("streamlit", "plip", "openbabel", "rdkit", "cairo", "gemmi", "webview"):
    pkg_datas, pkg_bins, pkg_hidden = collect_all(package)
    datas += pkg_datas
    binaries += pkg_bins
    hiddenimports += pkg_hidden

for path in root.glob("*.py"):
    datas.append((str(path), "."))
datas.extend([
    (str(root / "assets"), "assets"),
    (str(root / ".streamlit"), ".streamlit"),
    (str(root / "VERSION.txt"), "."),
    (str(root / "editor.html"), "."),
])

a = Analysis(
    [str(root / "desktop" / "panligra_desktop.py")],
    pathex=[str(root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports + collect_submodules("streamlit"),
    hookspath=[],
    hooksconfig={"matplotlib": {"backends": ["Agg"]}},
    runtime_hooks=[],
    excludes=["pytest", "tkinter", "PySide6", "PyQt6", "PyQt5", "PySide2", "shiboken6"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="PanLigra",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="PanLigra")
