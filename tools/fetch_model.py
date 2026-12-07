"""Download the htdemucs_6s model files into ./model for bundling with the app."""
import os
import sys

import yaml
from huggingface_hub import hf_hub_download

NAME = "htdemucs_6s"
REPO = "adefossez/HTDemucs-6s"
dest = sys.argv[1] if len(sys.argv) > 1 else "model"
os.makedirs(dest, exist_ok=True)
y = hf_hub_download(REPO, f"{NAME}.yaml", local_dir=dest)
with open(y, encoding="utf-8") as f:
    bag = yaml.safe_load(f)
for sig in bag["models"]:
    hf_hub_download(REPO, f"{sig}.safetensors", local_dir=dest)
print("Model files:", sorted(f for f in os.listdir(dest) if not f.startswith(".")))
