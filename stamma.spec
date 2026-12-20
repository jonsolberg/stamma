# PyInstaller build spec for Stämma (Windows and Linux). Run: pyinstaller stamma.spec
import glob
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = [("assets", "assets"), ("LICENSE", ".")]
datas += [(f, "model") for f in glob.glob("model/*.yaml") + glob.glob("model/*.safetensors")]
datas += [(f, "model/chords") for f in glob.glob("model/chords/*.safetensors")]
datas += [("chordnet/submission_chord_list.txt", "chordnet"), ("chordnet/LICENSE-lv-chordia", "chordnet")]
datas += [(f, "model/beats") for f in glob.glob("model/beats/*.safetensors") + glob.glob("model/beats/*.json")]
datas += [("beatthis/LICENSE-beat-this", "beatthis")]
datas += collect_data_files("demucs")
datas += collect_data_files("librosa")  # its lazy-loaded modules are described in .pyi files

hiddenimports = [
    "demucs.apply", "demucs.hf", "demucs.htdemucs", "demucs.hdemucs", "demucs.demucs",
    "demucs.transformer", "demucs.spec", "demucs.states", "demucs.utils",
    "safetensors", "safetensors.torch", "yaml", "soundfile", "lameenc", "ableton", "tempo", "export", "media", "songfile", "mutagen",
    "linux_audio", "harmony", "chordnet", "chordnet.complex_chord",
    "beats", "beatthis", "beatthis.model", "beatthis.roformer", "einops", "rotary_embedding_torch",
    "librosa", "librosa.core", "librosa.core.constantq", "soxr",
]
hiddenimports += collect_submodules("librosa")
WINDOWS = sys.platform == "win32"

import importlib.util  # noqa: E402
if importlib.util.find_spec("muq") is not None:
    # the graphics-card build: SongFormer finds the song's parts. Its model code is downloaded
    # with the model and imports these when it runs, so PyInstaller can't see them by itself.
    from PyInstaller.utils.hooks import copy_metadata
    hiddenimports += ["songform", "transformers.dynamic_module_utils", "transformers.models.auto",
                      "transformers.models.wav2vec2_conformer.modeling_wav2vec2_conformer",
                      "transformers.models.wav2vec2_conformer.configuration_wav2vec2_conformer",
                      "transformers.modeling_outputs", "transformers.activations", "scipy.signal",
                      "scipy.interpolate", "torchaudio", "torchaudio.transforms"]
    for pkg in ("muq", "x_transformers", "assoc_scan", "torch_einops_utils", "omegaconf", "antlr4", "einx", "easydict", "nnAudio",
                "huggingface_hub", "ema_pytorch", "loguru", "beartype"):
        if importlib.util.find_spec(pkg) is not None:
            hiddenimports += collect_submodules(pkg)
            datas += collect_data_files(pkg)
    for pkg in ("transformers", "tokenizers", "huggingface-hub", "safetensors", "tqdm", "regex", "requests",
                "packaging", "filelock", "numpy", "pyyaml", "torch", "accelerate"):
        try:
            datas += copy_metadata(pkg)
        except Exception:
            pass

try:  # song names: Windows' media controls, or MPRIS over D-Bus on Linux (optional)
    hiddenimports += collect_submodules("winrt" if WINDOWS else "jeepney")
    hiddenimports += collect_submodules("mutagen")
except Exception:
    pass

a = Analysis(
    ["stamma.py"],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pandas", "notebook", "pytest",
              "hf_xet", "torchvision"],  # torchvision: pulled in by muq's packages, never used
    noarchive=False,
    # as source files: TorchScript and Triton read the code of the functions they compile
    # (assoc_scan compiles one as x_transformers loads)
    module_collection_mode={m: "py" for m in ("x_transformers", "assoc_scan", "torch_einops_utils",
                                              "einx", "muq", "nnAudio")},
)


def _unused(dest):
    """Parts of the libraries Stämma never uses: PyTorch's own tests, programs and C++ headers,
    and Qt's GTK theme plugin with the GTK copy it brings (Stämma draws its own look)."""
    p = dest.replace("\\", "/")
    name = p.split("/")[-1]
    return (p.startswith(("torch/test/", "torch/include/", "torch/share/", "hf_xet/"))
            or (p.startswith("torch/bin/") and "torch_shm_manager" not in p)  # PyTorch looks for that one
            or (p.startswith("torch/lib/") and name.endswith(".lib"))  # Windows: for building C++ only
            or "platformthemes/libqgtk3" in p
            or name.startswith(("libgtk-3.so", "libgdk-3.so")))


a.datas = [d for d in a.datas if not _unused(d[0])]
a.binaries = [b for b in a.binaries if not _unused(b[0])]
if not WINDOWS:
    # Linux: PortAudio and ALSA come from the system (the .deb depends on them), so ALSA's
    # PulseAudio plugin always matches the library that loads it
    a.binaries = [b for b in a.binaries
                  if not b[0].split("/")[-1].startswith(("libasound.so", "libportaudio.so"))]
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Stamma",
    icon="assets/stamma.ico" if WINDOWS else None,
    console=False,
    upx=False,
    version="installer/version_info.txt" if WINDOWS else None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Stamma", upx=False)
