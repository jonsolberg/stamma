# PyInstaller build spec for Stämma (Windows). Run: pyinstaller stamma.spec
import glob
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = [("assets", "assets"), ("LICENSE", ".")]
datas += [(f, "model") for f in glob.glob("model/*.yaml") + glob.glob("model/*.safetensors")]
datas += collect_data_files("demucs")

hiddenimports = [
    "demucs.apply", "demucs.hf", "demucs.htdemucs", "demucs.hdemucs", "demucs.demucs",
    "demucs.transformer", "demucs.spec", "demucs.states", "demucs.utils",
    "safetensors", "safetensors.torch", "yaml", "soundfile", "lameenc", "ableton", "tempo", "export", "media", "songfile", "mutagen",
]

try:  # song names from Windows' media controls (optional)
    hiddenimports += collect_submodules("winrt")
    hiddenimports += collect_submodules("mutagen")
except Exception:
    pass

a = Analysis(
    ["stamma.py"],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pandas", "notebook", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Stamma",
    icon="assets/stamma.ico",
    console=False,
    upx=False,
    version="installer/version_info.txt",
)
coll = COLLECT(exe, a.binaries, a.datas, name="Stamma", upx=False)
