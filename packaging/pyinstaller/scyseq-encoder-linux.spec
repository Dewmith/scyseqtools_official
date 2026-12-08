# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata


repo_root = Path(SPECPATH).parents[1]
src_dir = repo_root / "src"

pymediainfo_datas = collect_data_files("pymediainfo")
pymediainfo_binaries = collect_dynamic_libs("pymediainfo")
# Standalone Python distributions can keep Tcl/Tk outside the system linker paths.
python_lib = Path(sys.base_prefix) / "lib"
tk_binaries = [(str(path), ".") for pattern in ("libtcl[0-9]*.so", "libtk[0-9]*.so")
               for path in python_lib.glob(pattern)]


a = Analysis(
    [str(src_dir / "scyseqtools" / "encoder" / "main.py")],
    pathex=[str(src_dir)],
    binaries=pymediainfo_binaries + tk_binaries,
    datas=[
        (str(src_dir / "scyseqtools" / "encoder" / "config.ini"), "scyseqtools/encoder"),
        *pymediainfo_datas,
        *copy_metadata("mpv"),
    ],
    hiddenimports=["platformdirs", "pymediainfo", "vlc", "mpv", "PIL._tkinter_finder"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
# Use the system playback libraries and VLC's matching system plugins.
playback_libraries = ("libmpv.so", "libvlc.so", "libvlccore.so")
a.binaries = [entry for entry in a.binaries if not Path(entry[0]).name.startswith(playback_libraries)]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="scyseq-encoder",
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
