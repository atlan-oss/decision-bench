"""MOBIUS-1 from its open weights on Modal, behind a System One endpoint for the `laya` provider; see docs/running.md."""
import os
import time

import modal
from systemone_gate import refusal, require_key

RELEASES = {
    "bf16": ("vllm-sr/mobius-1", "2085611f7658f3e6d1dc174b914cf7a76d32eb36"),
    "fp8": ("vllm-sr/mobius-1-FP8", "0e5daa35d5634babd22c0a4c4d8f99ba35e34b52"),
    "int4": ("vllm-sr/mobius-1-INT4", "58564c29334e98ad70214802632c2fd5f36fb444"),
}
FORMAT = os.environ.get("MOBIUS_FORMAT", "bf16")
if FORMAT not in RELEASES:
    raise SystemExit(f"MOBIUS_FORMAT must be one of {', '.join(RELEASES)}")
REPO, REVISION = RELEASES[FORMAT]
APP = f"decision-bench-mobius-1-{FORMAT}"

app = modal.App(APP)
cache = modal.Volume.from_name(f"{APP}-cache", create_if_missing=True)
image = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_pip_install("torch==2.14.0", "torchvision==0.29.0", index_url="https://download.pytorch.org/whl/cu130")
    .uv_pip_install("transformers==5.17.0", "huggingface-hub==1.33.0", "tokenizers==0.23.2", "safetensors==0.8.0",
                    "accelerate==1.16.0", "pillow==12.3.0", "fastapi==0.116.1")
    .env({"HF_HOME": "/hf", "HF_HUB_DISABLE_PROGRESS_BARS": "1", "TOKENIZERS_PARALLELISM": "false",
          "PYTHONUNBUFFERED": "1", "MOBIUS_FORMAT": FORMAT})
    .add_local_python_source("systemone_gate")
)
KEY = require_key("MOBIUS_API_KEY")
secret = modal.Secret.from_dict({"MOBIUS_API_KEY": KEY})


def snapshot():
    from huggingface_hub import snapshot_download
    return snapshot_download(REPO, revision=REVISION, ignore_patterns=["assets/*", "extensions/*", "jev/*"])


def place_images(state, urls):
    """(state, assets) with the images in front of the state, as the vendor's runtime places the `images` field."""
    assets = {}
    for number, url in enumerate(urls, 1):
        header, _, data = str(url).partition(",")
        if header not in ("data:image/png;base64", "data:image/jpeg;base64"):
            raise ValueError("images must be base64 PNG or JPEG data URIs")
        media_format = header.removeprefix("data:image/").removesuffix(";base64")
        assets[f"⟦vsr-image-{number}⟧"] = {"type": "image", "format": media_format, "data_base64": data}
    return ([*assets, state], assets) if assets else (state, None)


@app.function(image=image, volumes={"/hf": cache}, secrets=[secret], cpu=8, memory=16384, timeout=7200)
def download():
    print(snapshot())
    cache.commit()


@app.cls(image=image, gpu="H100", cpu=8, memory=(65536, 196608), volumes={"/hf": cache}, secrets=[secret],
         max_containers=1, scaledown_window=300, startup_timeout=1800, timeout=600)
class Mobius:
    @modal.enter()
    def load(self):
        import torch
        from transformers import AutoModel
        started = time.time()
        self.model = AutoModel.from_pretrained(snapshot(), trust_remote_code=True, device_map="cuda", extensions=False)
        print(f"serving {REPO}@{REVISION[:12]} on {torch.cuda.get_device_name(0)}, torch {torch.__version__}, "
              f"ready in {time.time() - started:.0f}s")

    @modal.asgi_app(label=f"mobius-1-{FORMAT}-api")
    def web(self):
        from fastapi import FastAPI, Header, HTTPException
        api = FastAPI()

        @api.post("/v1/systemone")
        def systemone(body: dict, authorization: str = Header("")):
            if refused := refusal(authorization, body, KEY, REPO):
                raise HTTPException(*refused)
            try:
                state, assets = place_images(body["state"], body.get("images") or [])
                return {"model": REPO, **self.model.decide(state, body["questions"], assets)}
            except (KeyError, ValueError) as e:
                raise HTTPException(422, str(e)) from e

        return api
