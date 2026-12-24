"""vLLM Semantic Router's hosted System One API, which serves MOBIUS-1."""
from __future__ import annotations

import re
import urllib.parse

from .config import env_value
from .errors import CallError
from .openai_compat import number

DEFAULT_BASE_URL = "https://app.vllm-sr.ai/v1"


def base_url():
    """The API's /v1 base: VLLM_SR_BASE_URL (another endpoint of the same API) when set, else the public API."""
    raw = (env_value("VLLM_SR_BASE_URL") or "").strip()
    if not raw:
        return DEFAULT_BASE_URL
    refused = CallError("VLLM_SR_BASE_URL must be an https URL of a host, with no credentials, query or fragment, "
                        "and a path that is empty or /v1", status="config_invalid")
    if any(c.isspace() or not c.isprintable() for c in raw):
        raise refused
    try:
        parsed = urllib.parse.urlsplit(raw)
        _ = parsed.port
    except ValueError:
        raise refused from None
    if (parsed.scheme != "https" or not re.fullmatch(r"[A-Za-z0-9.-]+(:[0-9]{1,5})?", parsed.netloc)
            or parsed.query or parsed.fragment or parsed.path.rstrip("/") not in ("", "/v1")):
        raise refused
    return f"https://{parsed.netloc}/v1"


def endpoint():
    return base_url() + "/systemone"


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
    result = systemone(model, case, timeout, None, endpoint(), api_key(), "vLLM Semantic Router",
                       extra={"options": {"return_meta": True}})
    raw = result["raw"]
    meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
    revision = model.get("request", {}).get("revision")
    if (raw.get("model") != model["model"] or meta.get("model_id") != model["model"]
            or (revision is not None and meta.get("revision") != revision)):
        raise CallError("The System One API did not confirm the configured model and revision", raw=raw,
                        status="model_mismatch",
                        metadata={"usage": result["usage"], "resolved_model": raw.get("model")})
    queue, compute = number(meta.get("queue_ms")), number(meta.get("compute_ms"))
    result["provider_duration_ms"] = queue + compute if queue is not None and compute is not None else None
    return result
