"""The key and model checks, error answers and web app shared by the Modal System One servers in scripts/."""
import hmac
import os

MIN_KEY_LENGTH = 24


def require_key(name):
    """The bearer key in environment variable `name`; stops the deploy when it is shorter than MIN_KEY_LENGTH."""
    key = os.environ.get(name, "")
    if len(key) < MIN_KEY_LENGTH:
        raise SystemExit(f"{name} must be at least {MIN_KEY_LENGTH} characters, for example from `openssl rand -hex 24`")
    return key


def refusal(authorization, body, key, model):
    """(status, message) for a request the server must refuse, or None when it may answer."""
    if not hmac.compare_digest(authorization.encode(), f"Bearer {key}".encode()):
        return 401, "invalid bearer key"
    if body.get("model") != model:
        return 422, f"this endpoint serves {model}"
    return None


def place_images(state, urls):
    """(state, assets) for MOBIUS-1: the images in front of the state, as the vendor's runtime places them."""
    if not urls:
        return state, None
    assets = {f"⟦vsr-image-{number}⟧": {"type": "image", "data_base64": url} for number, url in enumerate(urls, 1)}
    return [*assets, state], assets


def reply(answer, authorization, body, key, model, bad_request=ValueError):
    """(status, payload) for one request; a `bad_request` that `answer` raises is a 422, or its own `status`."""
    if refused := refusal(authorization, body, key, model):
        status, message = refused
        return status, {"detail": message}
    questions = body.get("questions")
    if body.get("state") is None or not isinstance(questions, dict) or not questions:
        return 422, {"detail": "state and a non-empty questions object are required"}
    try:
        return 200, answer(body)
    except bad_request as e:
        return getattr(e, "status", 422), {"detail": str(e)}


def systemone_api(answer, key, model, bad_request=ValueError):
    """The FastAPI app of a server: POST /v1/systemone returns `answer(body)`."""
    from fastapi import FastAPI, Header, Response
    api = FastAPI()

    @api.post("/v1/systemone")
    def systemone(body: dict, response: Response, authorization: str = Header("")):
        response.status_code, payload = reply(answer, authorization, body, key, model, bad_request)
        return payload

    return api
