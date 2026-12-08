# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata


repo_root = Path(SPECPATH).parents[1]
src_dir = repo_root / "src"

pymediainfo_datas = [
    item for item in collect_data_files("pymediainfo")
    if not item[0].lower().endswith(".dll")
]
pymediainfo_binaries = collect_dynamic_libs("pymediainfo")


a = Analysis(
    [str(src_dir / "scyseqtools" / "encoder" / "main.py")],
    pathex=[str(src_dir)],
    binaries=pymediainfo_binaries,
    datas=[
        (str(src_dir / "scyseqtools" / "encoder" / "config.ini"), "scyseqtools/encoder"),
        *pymediainfo_datas,
        *copy_metadata("mpv"),
    ],
    hiddenimports=["platformdirs", "pymediainfo", "vlc", "mpv"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
# The bundled binding loads a separately installed native library.
a.binaries = [entry for entry in a.binaries if Path(entry[0]).name.lower() not in {
    "mpv-1.dll", "mpv-2.dll", "libmpv-2.dll",
}]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="ScySeq Encoder",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
)
