"""vLLM Semantic Router's hosted System One API, which serves MOBIUS-1."""
from __future__ import annotations

from .config import env_value
from .errors import CallError
from .openai_compat import number

URL = "https://app.vllm-sr.ai/v1/systemone"


def api_key():
    key = env_value("VLLM_SR_API_KEY")
    if not key:
        raise CallError("VLLM_SR_API_KEY is not set; see .env.example", status="auth_missing")
    return key


def completion(model, case, timeout, api_model=None):
    """One row in the shared System One payload, plus options.return_meta: every answer then names the model and
    the Hub revision that gave it, and both are checked against the model entry."""
    from .adapters import systemone

    if api_model is not None and api_model != model["model"]:
        raise CallError("The System One API answers retired names and aliases with its own model; configure a "
                        "separate model entry instead of --api-model", status="config_invalid")
    result = systemone(model, case, timeout, None, URL, api_key(), "vLLM Semantic Router",
                       extra={"options": {"return_meta": True}})
    raw = result["raw"]
    meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
    queue, compute = number(meta.get("queue_ms")), number(meta.get("compute_ms"))
    result["provider_duration_ms"] = queue + compute if queue is not None and compute is not None else None
    if (raw.get("model") != model["model"] or meta.get("model_id") != model["model"]
            or meta.get("revision") != model["request"]["revision"]):
        raise CallError("The System One API did not confirm the configured model and revision", raw=raw,
                        status="model_mismatch",
                        metadata={"usage": result["usage"], "resolved_model": raw.get("model"),
                                  "provider_duration_ms": result["provider_duration_ms"],
                                  "images_sent": result["images_sent"]})
    return result
