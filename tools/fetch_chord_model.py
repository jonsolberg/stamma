"""Download the ChordNet weights (lv-chordia 1.1.0, MIT License) from PyPI and save just the
networks as safetensors in ./model/chords for bundling with the app."""
import glob
import hashlib
import os
import subprocess
import sys
import tempfile
import zipfile

import torch
from safetensors.torch import save_file

WHEEL = "lv_chordia-1.1.0-py3-none-any.whl"
SHA256 = "292241f03e1029e6739ee7a2a91fbe348c25c97b8b3641db76cbef9f9dee0cb0"
dest = os.path.join(sys.argv[1] if len(sys.argv) > 1 else "model", "chords")
os.makedirs(dest, exist_ok=True)
with tempfile.TemporaryDirectory() as tmp:
    subprocess.check_call([sys.executable, "-m", "pip", "download", "lv-chordia==1.1.0",
                           "--no-deps", "--only-binary=:all:", "-q", "-d", tmp])
    whl = os.path.join(tmp, WHEEL)
    with open(whl, "rb") as f:
        if hashlib.sha256(f.read()).hexdigest() != SHA256:
            sys.exit("lv-chordia wheel does not match the expected checksum")
    with zipfile.ZipFile(whl) as z:
        names = sorted(n for n in z.namelist() if n.endswith(".best.sdict"))
        z.extractall(tmp, names)
    for i, n in enumerate(names):
        # checksum verified above, so the pickled checkpoint is the known file
        state = torch.load(os.path.join(tmp, n), map_location="cpu", weights_only=False)["net"]
        save_file({k: v.contiguous() for k, v in state.items()}, os.path.join(dest, f"chordnet{i}.safetensors"))
print("Chord model files:", sorted(os.listdir(dest)))
