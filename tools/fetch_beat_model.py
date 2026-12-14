"""Download the Beat This! checkpoints (final0 and small0; MIT License, Institute of Computational
Perception, JKU Linz) and save just the networks as safetensors, with their settings as json,
in ./model/beats for bundling with the app. Already there: nothing is downloaded."""
import inspect
import json
import os
import sys
import tempfile
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import torch  # noqa: E402
from safetensors.torch import save_file  # noqa: E402
from beatthis.model import BeatThis  # noqa: E402

URL = "https://cloud.cp.jku.at/public.php/dav/files/7ik4RrBKTS273gp/{}.ckpt"
dest = os.path.join(sys.argv[1] if len(sys.argv) > 1 else "model", "beats")
os.makedirs(dest, exist_ok=True)


def convert(ckpt, name):
    """A Lightning checkpoint -> name.safetensors (the network) and name.json (its settings)."""
    allowed = set(inspect.signature(BeatThis).parameters)
    hp = {k: v for k, v in ckpt["hyper_parameters"].items() if k in allowed}
    state = {}
    for k, v in ckpt["state_dict"].items():
        if k.startswith("model."):
            state[k[len("model."):].replace("_orig_mod.", "")] = v.clone().contiguous()
    model = BeatThis(**hp)
    model.load_state_dict(state)  # checks that every weight fits
    save_file(state, os.path.join(dest, name + ".safetensors"))
    with open(os.path.join(dest, name + ".json"), "w", encoding="utf-8") as f:
        json.dump(hp, f)


for name in ("final0", "small0"):
    if os.path.exists(os.path.join(dest, name + ".safetensors")):
        continue
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, name + ".ckpt")
        req = urllib.request.Request(URL.format(name), headers={"User-Agent": "Stamma-build"})
        with urllib.request.urlopen(req, timeout=300) as r, open(path, "wb") as f:
            f.write(r.read())
        convert(torch.load(path, map_location="cpu", weights_only=True), name)
print("Beat model files:", sorted(os.listdir(dest)))
