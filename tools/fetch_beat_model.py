"""Download the Beat This! checkpoints (final0 and small0; MIT License, Institute of Computational
Perception, JKU Linz) and save just the networks as safetensors, with their settings as json,
in ./model/beats for bundling with the app. Already there: nothing is downloaded.

The weights are stored at half precision (16-bit), which halves the files; the app turns them
back into 32-bit when it loads them, and the beats it finds are the same."""
import inspect
import json
import os
import sys
import tempfile
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import torch  # noqa: E402
from safetensors.torch import load_file, save_file  # noqa: E402
from beatthis.model import BeatThis  # noqa: E402

URL = "https://cloud.cp.jku.at/public.php/dav/files/7ik4RrBKTS273gp/{}.ckpt"
dest = os.path.join(sys.argv[1] if len(sys.argv) > 1 else "model", "beats")
os.makedirs(dest, exist_ok=True)


def halve(state):
    """Large float weights to 16-bit; small tensors (positions, scales) stay as they are."""
    return {k: (v.half().contiguous() if v.dtype == torch.float32 and v.numel() >= 4096 else v)
            for k, v in state.items()}


def check_same(hp, state, half_state, name):
    """The network with 16-bit weights must find the same beats as with 32-bit ones."""
    torch.manual_seed(0)
    full = BeatThis(**hp).eval()
    full.load_state_dict(state)
    small = BeatThis(**hp).eval()
    small.load_state_dict(half_state)  # copied into the 32-bit network
    x = torch.randn(1, 1500, hp.get("spect_dim", 128))
    with torch.no_grad():
        a, b = full(x), small(x)
    diff = max(float((a[k] - b[k]).abs().max()) for k in a)
    print(f"{name}: largest difference with 16-bit weights {diff:.4f}")
    assert diff < 0.05, "16-bit weights change the result"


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
    half_state = halve(state)
    check_same(hp, state, half_state, name)
    save_file(half_state, os.path.join(dest, name + ".safetensors"))
    with open(os.path.join(dest, name + ".json"), "w", encoding="utf-8") as f:
        json.dump(hp, f)


for name in ("final0", "small0"):
    path = os.path.join(dest, name + ".safetensors")
    if os.path.exists(path):
        state = load_file(path)
        if any(v.dtype == torch.float32 and v.numel() >= 4096 for v in state.values()):
            # from before the weights were stored at half precision: halve them now
            with open(os.path.join(dest, name + ".json"), encoding="utf-8") as f:
                hp = json.load(f)
            half_state = halve(state)
            check_same(hp, state, half_state, name)
            save_file(half_state, path)
        continue
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, name + ".ckpt")
        req = urllib.request.Request(URL.format(name), headers={"User-Agent": "Stamma-build"})
        with urllib.request.urlopen(req, timeout=300) as r, open(path, "wb") as f:
            f.write(r.read())
        convert(torch.load(path, map_location="cpu", weights_only=True), name)
print("Beat model files:", sorted(os.listdir(dest)))
