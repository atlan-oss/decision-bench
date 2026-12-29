"""Self-hosted multimodal System One server for Zils Zeppelin v1 on 1x NVIDIA RTX PRO 6000 (96 GB).

Combines three pinned open-weight decision models in one pass per part, all with full native vision:
  - 0.50 x zils-ai/z3-weekly (2026-w52, Qwen3.8-27B d3 chassis, BF16 + native vision tower, T=1.359356390878526)
  - 0.25 x decisionmodels/REAX-1.5-Pro/part-k78 (Gemma-4 31B NVFP4 text + BF16 vision tower via karpo-decision)
  - 0.25 x decisionmodels/REAX-1.5-Pro/part-soup (Gemma-4 31B NVFP4 text + BF16 vision tower via karpo-decision)

Serves POST /v1/systemone and GET /healthz for the `laya` System One provider (LAYA_BASE_URL=http://127.0.0.1:8000/v1).
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import torch
from safetensors.torch import load_file

MODEL_NAME = "zils-ai/zeppelin-v1"
Z3_WEIGHT = 0.50
K78_WEIGHT = 0.25
SOUP_WEIGHT = 0.25
KARPO_NVFP4_PROJS = ("q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj")


def load_z3_multimodal(z3_dir: Path, device: str) -> Any:
    """Load zils-ai/z3-weekly in full BF16 with native Qwen3.8-VL vision and calibrated temperature."""
    t0 = time.perf_counter()
    if str(z3_dir) not in sys.path:
        sys.path.insert(0, str(z3_dir))
    from d3_runtime import D3  # type: ignore

    model = D3.from_pretrained(z3_dir, device=device, verify="none", batch_size=1)
    model_json = z3_dir / "model.json"
    if model_json.exists():
        meta = json.loads(model_json.read_text(encoding="utf-8"))
        if "temperature" in meta and meta["temperature"] is not None:
            model.temperature = float(meta["temperature"])
    alloc = torch.cuda.memory_allocated(device) / (1024 ** 3)
    print(
        f"[zeppelin] loaded z3-weekly (BF16 + vision, T={model.temperature:.6f}) "
        f"in {time.perf_counter() - t0:.1f}s | gpu_alloc={alloc:.2f} GiB",
        flush=True,
    )
    return model


def load_karpo_multimodal_nvfp4(part_dir: Path, device: str, reax_engine_root: Path) -> Any:
    """Load a compressed-tensors NVFP4 Gemma-4 31B checkpoint WITH its BF16 vision tower into karpo_decision.Decider."""
    t0 = time.perf_counter()
    if str(reax_engine_root) not in sys.path:
        sys.path.insert(0, str(reax_engine_root))

    from engine.nv4_ct import CtCheckpoint  # type: ignore
    from karpo_decision.checkpoint import Checkpoint  # type: ignore
    from karpo_decision.config import DecisionConfig  # type: ignore
    from karpo_decision.decider import Decider  # type: ignore
    from karpo_decision.families import gemma as gemma_family  # type: ignore
    from karpo_decision.model.readout import Readout  # type: ignore
    from transformers import AutoConfig  # type: ignore
    from transformers.models.gemma4.modeling_gemma4 import Gemma4Model  # type: ignore

    cfg = AutoConfig.from_pretrained(str(part_dir))
    if hasattr(cfg, "quantization_config"):
        delattr(cfg, "quantization_config")
    text_cfg = cfg.get_text_config()
    if hasattr(text_cfg, "quantization_config"):
        delattr(text_cfg, "quantization_config")

    keymap = {r"^model\.language_model\.": "language_model."}
    backbone, info = Gemma4Model.from_pretrained(
        str(part_dir),
        config=cfg,
        dtype=torch.bfloat16,
        attn_implementation="sdpa",
        key_mapping=keymap,
        device_map={"": "cpu"},
        output_loading_info=True,
    )
    missing = {
        k
        for k in (info.get("missing_keys") or ())
        if not (
            k.startswith("language_model.layers.")
            and k.split(".")[-2] in KARPO_NVFP4_PROJS
            and k.endswith(".weight")
        )
    }
    if missing:
        raise RuntimeError(f"{part_dir.name}: unexpected missing keys: {sorted(missing)[:10]}")
    backbone.eval().requires_grad_(False)

    layers = backbone.language_model.layers
    backbone.language_model.layers = torch.nn.ModuleList()
    backbone.to(device)
    backbone.language_model.layers = layers

    nv = CtCheckpoint(part_dir)
    swapped = 0
    for i, layer in enumerate(layers):
        layer.to(device)
        for pname, parent in list(layer.named_modules()):
            for name, child in list(parent.named_children()):
                if name in KARPO_NVFP4_PROJS and isinstance(child, torch.nn.Linear):
                    path = f"{pname}.{name}" if pname else name
                    setattr(parent, name, nv.linear(i, path, device))
                    swapped += 1
        torch.cuda.empty_cache()

    dcfg = DecisionConfig.load(part_dir)
    processor = gemma_family.load_processor(part_dir, dcfg.max_pixels)
    if processor.vision is None:
        raise RuntimeError(f"{part_dir.name}: Gemma-4 vision processor failed to initialize")
    rd_dtype = torch.float32 if dcfg.readout_dtype == "float32" else torch.bfloat16
    readout = Readout.from_rows(
        load_file(str(part_dir / "readout.safetensors"))["weight"],
        rd_dtype,
        gemma_family.logit_cap(backbone),
    ).to(device)

    ckpt = Checkpoint(dcfg, processor, backbone, readout, part_dir, gemma_family)
    decider = Decider(ckpt, max_length=32768)
    gc.collect()
    torch.cuda.empty_cache()
    alloc = torch.cuda.memory_allocated(device) / (1024 ** 3)
    print(
        f"[zeppelin] loaded {part_dir.name} (NVFP4 {swapped} linears + BF16 vision, T={dcfg.temperatures}) "
        f"in {time.perf_counter() - t0:.1f}s | gpu_alloc={alloc:.2f} GiB",
        flush=True,
    )
    return decider


class ZeppelinMultimodalEnsemble:
    def __init__(self, model_root: Path, reax_engine_root: Path, device: str = "cuda:0", log_parts: Path | None = None):
        self.device = device
        self.lock = threading.Lock()
        self.log_parts = log_parts
        self.req_count = 0
        # Load z3-weekly (BF16, ~48.6 GiB) first, then stream the two NVFP4+vision Gemma-4 parts (~19.1 GiB each).
        self.z3 = load_z3_multimodal(model_root / "z3-weekly", device)
        self.k78 = load_karpo_multimodal_nvfp4(model_root / "part-k78", device, reax_engine_root)
        self.soup = load_karpo_multimodal_nvfp4(model_root / "part-soup", device, reax_engine_root)
        torch.cuda.empty_cache()
        alloc = torch.cuda.memory_allocated(device) / (1024 ** 3)
        resv = torch.cuda.memory_reserved(device) / (1024 ** 3)
        print(f"[zeppelin] ALL 3 MULTIMODAL PARTS READY | alloc={alloc:.2f} GiB | reserved={resv:.2f} GiB", flush=True)

    def system_one(self, body: dict[str, Any]) -> dict[str, Any]:
        state = body["state"]
        questions = body["questions"]
        images = body.get("images") or []
        req_karpo: dict[str, Any] = {"state": state, "questions": questions}
        if images:
            req_karpo["images"] = images

        with self.lock, torch.inference_mode():
            r_z3 = self.z3.system_one(state=state, questions=questions, images=images if images else None)
            r_k78 = self.k78.decide(req_karpo)
            r_soup = self.soup.decide(req_karpo)
            self.req_count += 1

        answers: dict[str, Any] = {}
        part_record: dict[str, Any] = {"seq": self.req_count, "has_images": bool(images), "questions": {}}
        for qid, q in questions.items():
            qtype = q["type"]
            if qtype != "choice":
                raise ValueError(f"Unsupported question type for this server: {qtype}")
            opts = list(q["criteria"].keys())
            p_z3 = r_z3["answers"][qid]["probabilities"]
            p_k78 = r_k78["answers"][qid]["probabilities"]
            p_soup = r_soup["answers"][qid]["probabilities"]

            mixed = {}
            total = 0.0
            for opt in opts:
                v = Z3_WEIGHT * float(p_z3[opt]) + K78_WEIGHT * float(p_k78[opt]) + SOUP_WEIGHT * float(p_soup[opt])
                mixed[opt] = v
                total += v
            if total > 0.0:
                mixed = {opt: v / total for opt, v in mixed.items()}
            winner = max(opts, key=lambda o: mixed[o])
            answers[qid] = {
                "type": "choice",
                "choice": winner,
                "probabilities": mixed,
                "confidence": mixed[winner],
            }
            part_record["questions"][qid] = {
                "choice": winner,
                "z3_choice": r_z3["answers"][qid].get("choice"),
                "k78_choice": r_k78["answers"][qid].get("choice"),
                "soup_choice": r_soup["answers"][qid].get("choice"),
                "z3_p": p_z3,
                "k78_p": p_k78,
                "soup_p": p_soup,
            }

        if self.log_parts is not None:
            with self.log_parts.open("a", encoding="utf-8") as f:
                f.write(json.dumps(part_record, ensure_ascii=False) + "\n")

        in_tokens = (
            int((r_z3.get("usage") or {}).get("input_tokens") or 0)
            + int((r_k78.get("usage") or {}).get("input_tokens") or 0)
            + int((r_soup.get("usage") or {}).get("input_tokens") or 0)
        )
        return {
            "model": MODEL_NAME,
            "answers": answers,
            "usage": {"input_tokens": in_tokens, "output_tokens": 0},
        }


def serve(ensemble: ZeppelinMultimodalEnsemble, host: str, port: int, expected_key: str | None) -> None:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send(self, code: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.path == "/healthz":
                self._send(
                    200,
                    {
                        "ok": True,
                        "model": MODEL_NAME,
                        "requests": ensemble.req_count,
                        "vram_allocated_gib": round(torch.cuda.memory_allocated(ensemble.device) / (1024 ** 3), 2),
                        "vram_reserved_gib": round(torch.cuda.memory_reserved(ensemble.device) / (1024 ** 3), 2),
                    },
                )
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self) -> None:
            if self.path not in ("/v1/systemone", "/systemone"):
                self._send(404, {"error": "not found"})
                return
            if expected_key:
                auth = self.headers.get("Authorization", "")
                if auth != f"Bearer {expected_key}":
                    self._send(401, {"error": "unauthorized"})
                    return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                out = ensemble.system_one(body)
                self._send(200, out)
            except Exception as exc:  # noqa: BLE001
                import traceback

                traceback.print_exc()
                self._send(500, {"error": f"{type(exc).__name__}: {exc}"})

    server = ThreadingHTTPServer((host, port), Handler)
    print(f"[zeppelin] listening on http://{host}:{port}/v1/systemone", flush=True)
    server.serve_forever()


def main() -> None:
    p = argparse.ArgumentParser(description="Multimodal System One server for Zils Zeppelin v1")
    p.add_argument("--model-root", type=Path, required=True, help="Directory holding z3-weekly, part-k78, part-soup")
    p.add_argument("--reax-engine-root", type=Path, required=True, help="Directory holding engine/nv4_ct.py")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--device", default="cuda:0")
    p.add_argument("--log-parts", type=Path, default=None)
    args = p.parse_args()

    ensemble = ZeppelinMultimodalEnsemble(
        model_root=args.model_root,
        reax_engine_root=args.reax_engine_root,
        device=args.device,
        log_parts=args.log_parts,
    )
    serve(ensemble, args.host, args.port, os.environ.get("ZEPPELIN_API_KEY") or None)


if __name__ == "__main__":
    main()
