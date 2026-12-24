"""Offline tests for the vLLM Semantic Router System One adapter (MOBIUS-1). No test calls the API."""
import argparse
import base64
import copy
import io
import json
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

from decision_bench import adapters, config, openai_compat, results, runner, vllm_sr
from decision_bench.corpus import JUDGMENT_POLICY, public_input
from decision_bench.errors import CallError
import fixtures

REVISION = "e17c4ecd996d9f798a9ac6d5f3c2544ee79ea729"
ENV = {"VLLM_SR_API_KEY": fixtures.FAKE_KEY}
PUBLIC = "https://app.vllm-sr.ai/v1/systemone"
OTHER = "https://bench.example.com/v1/systemone"


def model(**overrides):
    base = {"id": "fake-mobius-1", "label": "MOBIUS-1 (30B)", "vendor": "vLLM Semantic Router",
            "provider": "vllm-sr", "model": "vllm-sr/mobius-1", "vision": True, "request": {"revision": REVISION}}
    base.update(overrides)
    return base


def meta(**overrides):
    base = {"model_id": "vllm-sr/mobius-1", "revision": REVISION, "model_sha256": "f" * 64, "dtype": "bfloat16",
            "numerics": "approximate", "engine": "native", "accelerator": "rocm", "device": "rocm:0",
            "queue_ms": 16.5, "compute_ms": 103.25}
    base.update(overrides)
    return base


def reply(label="a", **overrides):
    probabilities = {"a": 0.9, "b": 0.1} if label == "a" else {"a": 0.1, "b": 0.9}
    base = {"answers": {"decision": {"type": "choice", "choice": label, "confidence": 0.8,
                                     "probabilities": probabilities}},
            "meta": meta(), "model": "vllm-sr/mobius-1", "usage": {"input_tokens": 851, "output_tokens": 0}}
    base.update(overrides)
    return base


def opened(body, status=200):
    response = MagicMock()
    response.read.return_value = body if isinstance(body, bytes) else json.dumps(body).encode()
    response.status = status
    context = MagicMock()
    context.__enter__.return_value = response
    return context


def answering(transport, body):
    transport.return_value.open.return_value = opened(body)


def sent(transport):
    return json.loads(transport.return_value.open.call_args.args[0].data)


class VllmSrAdapter(unittest.TestCase):
    def test_default_endpoint_is_the_public_api_and_the_key_is_required(self):
        for unset in ({}, {"VLLM_SR_BASE_URL": ""}, {"VLLM_SR_BASE_URL": "  "}):
            with self.subTest(unset=unset), fixtures.repo({**ENV, **unset}):
                self.assertEqual(vllm_sr.endpoint(), PUBLIC)
                self.assertEqual(runner.endpoint_url(model()), PUBLIC)
                runner.preflight(model())
        # the endpoint id of the published runs, so the default leaves their frozen configuration unchanged
        self.assertEqual(openai_compat.endpoint_id(PUBLIC), "endpoint-2613c336c130")
        with fixtures.repo():
            with self.assertRaises(CallError) as cm:
                runner.preflight(model())
            self.assertEqual(cm.exception.status, "auth_missing")

    def test_override_points_the_calls_and_the_probe_at_another_https_endpoint(self):
        for value, expected in (("https://bench.example.com", OTHER), ("https://bench.example.com/", OTHER),
                                ("https://bench.example.com/v1", OTHER), ("https://bench.example.com/v1/", OTHER),
                                ("HTTPS://bench.example.com/v1", OTHER),
                                (" https://bench.example.com:8443/v1 ", "https://bench.example.com:8443/v1/systemone")):
            with self.subTest(value=value), fixtures.repo({**ENV, "VLLM_SR_BASE_URL": value}), \
                    patch.object(adapters.urllib.request, "build_opener") as transport:
                answering(transport, reply())
                self.assertEqual(vllm_sr.endpoint(), expected)
                self.assertEqual(runner.endpoint_url(model()), expected)
                runner.preflight(model())
                actual = adapters.call(model(), fixtures.ROWS[0], 10)
                self.assertEqual(transport.return_value.open.call_args.args[0].full_url, expected)
                self.assertEqual(actual["resolved_model"], "vllm-sr/mobius-1")

    def test_override_refuses_http_and_odd_urls_before_any_call(self):
        for bad in ("http://bench.example.com/v1", "http://localhost:8000/v1", "ftp://bench.example.com/v1",
                    "bench.example.com/v1", "https://", "https:///v1", "https://user:secret@bench.example.com/v1",
                    "https://user@bench.example.com", "https://bench.example.com/v1?key=x",
                    "https://bench.example.com/v1#top", "https://bench.example.com/v2",
                    "https://bench.example.com/v1/systemone", "https://bench.example.com//v1",
                    "https://bench.example.com/v1/../admin", "https://bench.example.com/%76%31",
                    "https://bench.example.com/v1;x", "https://bench.example.com:bad/v1",
                    "https://bench.example.com:99999/v1", "https://bench.example.com\\@evil.example/v1",
                    "https://bench example.com/v1", "https://bench.example.com/v\t1", "https://[::1]/v1"):
            with self.subTest(bad=bad), fixtures.repo({**ENV, "VLLM_SR_BASE_URL": bad}), \
                    patch.object(adapters.urllib.request, "build_opener") as transport:
                for attempt in (vllm_sr.endpoint, lambda: runner.preflight(model()),
                                lambda: adapters.call(model(), fixtures.ROWS[0], 10)):
                    with self.assertRaises(CallError) as cm:
                        attempt()
                    self.assertEqual(cm.exception.status, "config_invalid")
                    self.assertNotIn(bad.strip(), str(cm.exception))
                transport.return_value.open.assert_not_called()

    def test_text_row_sends_the_system_one_payload_and_asks_for_meta(self):
        m, case = model(), fixtures.ROWS[0]
        before = copy.deepcopy((m, case))
        with fixtures.repo(ENV), patch.object(adapters.urllib.request, "build_opener") as transport:
            answering(transport, reply())
            actual = adapters.call(m, case, 30)
        request = transport.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url, PUBLIC)
        self.assertEqual(request.get_header("Authorization"), f"Bearer {fixtures.FAKE_KEY}")
        payload, public = sent(transport), public_input(case)
        self.assertEqual(set(payload), {"model", "state", "questions", "options"})
        self.assertEqual(payload["model"], "vllm-sr/mobius-1")
        self.assertEqual(payload["state"], public["state"])
        self.assertEqual(payload["options"], {"return_meta": True})
        self.assertEqual(payload["questions"], {"decision": {
            "type": "choice", "instructions": JUDGMENT_POLICY + public["questions"][0]["instructions"],
            "criteria": public["questions"][0]["options"]}})
        self.assertEqual(list(payload["questions"]["decision"]["criteria"]), ["b", "a"])
        self.assertEqual(actual["source"], "native")
        self.assertEqual(actual["resolved_model"], "vllm-sr/mobius-1")
        self.assertEqual(actual["provider_duration_ms"], 119.75)
        self.assertEqual(actual["usage"]["input_tokens"], 851)
        self.assertEqual((actual["images_sent"], actual["cost_usd"], actual["cost_basis"]), (0, None, "unavailable"))
        self.assertEqual(actual["payload"]["options"], {"return_meta": True})
        self.assertEqual((m, case), before)

    def test_image_row_sends_data_uris_and_stores_no_image_bytes(self):
        encoded = base64.b64encode(b"\x89PNGdata").decode()
        with fixtures.repo(ENV), patch.object(adapters, "image_assets", return_value=[("image/png", b"\x89PNGdata")]), \
                patch.object(adapters.urllib.request, "build_opener") as transport:
            answering(transport, reply(usage={"input_tokens": 2085, "output_tokens": 0}))
            actual = adapters.call(model(), fixtures.ROWS[0], 30)
        self.assertEqual(sent(transport)["images"], [f"data:image/png;base64,{encoded}"])
        self.assertEqual(actual["images_sent"], 1)
        self.assertIn("base64 omitted", actual["payload"]["images"][0])
        self.assertNotIn(encoded, json.dumps(actual["payload"]))

    def test_text_only_entry_sends_no_images(self):
        with fixtures.repo(ENV), patch.object(adapters, "image_assets", return_value=[("image/png", b"png")]), \
                patch.object(adapters.urllib.request, "build_opener") as transport:
            answering(transport, reply())
            actual = adapters.call(model(vision=False), fixtures.ROWS[0], 30)
        self.assertNotIn("images", sent(transport))
        self.assertEqual(actual["images_sent"], 0)

    def test_another_model_name_is_refused_before_any_call(self):
        with fixtures.repo(ENV), patch.object(adapters.urllib.request, "build_opener") as transport:
            for name in ("vllm-sr/retired-name", "vllm-sr/an-alias", "mobius-1"):
                with self.subTest(name=name), self.assertRaises(CallError) as cm:
                    adapters.call(model(), fixtures.ROWS[0], 10, name)
                self.assertEqual(cm.exception.status, "config_invalid")
            transport.return_value.open.assert_not_called()
            answering(transport, reply())
            same = adapters.call(model(), fixtures.ROWS[0], 10, "vllm-sr/mobius-1")
        self.assertEqual(same["resolved_model"], "vllm-sr/mobius-1")

    def test_an_answer_that_does_not_confirm_the_model_and_revision_fails(self):
        no_model = reply()
        del no_model["model"]
        no_meta = reply()
        del no_meta["meta"]
        no_revision = reply()
        del no_revision["meta"]["revision"]
        examples = [reply(model="vllm-sr/retired-name"), no_model, no_meta, reply(meta="vllm-sr/mobius-1"),
                    reply(meta=meta(model_id="vllm-sr/an-alias")), reply(meta=meta(revision="0" * 40)), no_revision]
        with fixtures.repo(ENV), patch.object(adapters.urllib.request, "build_opener") as transport:
            for body in examples:
                with self.subTest(body=body):
                    answering(transport, body)
                    with self.assertRaises(CallError) as cm:
                        adapters.call(model(), fixtures.ROWS[0], 10)
                    self.assertEqual(cm.exception.status, "model_mismatch")
                    self.assertFalse(cm.exception.retryable)
                    self.assertEqual(cm.exception.metadata["usage"]["input_tokens"], 851)

    def test_without_a_pinned_revision_only_the_model_is_checked(self):
        with fixtures.repo(ENV), patch.object(adapters.urllib.request, "build_opener") as transport:
            answering(transport, reply(meta=meta(revision="0" * 40)))
            actual = adapters.call(model(request={}), fixtures.ROWS[0], 10)
        self.assertEqual(actual["response"]["meta"]["revision"], "0" * 40)

    def test_missing_or_invalid_server_time_is_null(self):
        with fixtures.repo(ENV), patch.object(adapters.urllib.request, "build_opener") as transport:
            for timing in ({"queue_ms": None}, {"compute_ms": "slow"}, {"queue_ms": -1}, {"compute_ms": True}):
                with self.subTest(timing=timing):
                    answering(transport, reply(meta=meta(**timing)))
                    self.assertIsNone(adapters.call(model(), fixtures.ROWS[0], 10)["provider_duration_ms"])

    def test_http_errors_are_redacted_and_only_transient_ones_retry(self):
        body = json.dumps({"error": {"code": "x", "message": f"key {fixtures.FAKE_KEY}, see "
                                                             "https://app.vllm-sr.ai/docs"}}).encode()
        with fixtures.repo(ENV), patch.object(adapters.urllib.request, "build_opener") as transport:
            for code, retryable in ((429, True), (503, True), (504, True), (401, False), (422, False)):
                with self.subTest(code=code):
                    transport.return_value.open.side_effect = HTTPError(PUBLIC, code, "x", {}, io.BytesIO(body))
                    with self.assertRaises(CallError) as cm:
                        adapters.call(model(), fixtures.ROWS[0], 10)
                    self.assertEqual((cm.exception.status, cm.exception.retryable), (code, retryable))
                    recorded = json.dumps(cm.exception.raw) + str(cm.exception)
                    self.assertNotIn(fixtures.FAKE_KEY, recorded)
                    self.assertNotIn("app.vllm-sr.ai", recorded)

    def test_non_json_or_non_object_answers_are_transport_errors(self):
        with fixtures.repo(ENV), patch.object(adapters.urllib.request, "build_opener") as transport:
            for body in (b"<html>busy</html>", b"[1, 2]"):
                with self.subTest(body=body):
                    answering(transport, body)
                    with self.assertRaises(CallError) as cm:
                        adapters.call(model(), fixtures.ROWS[0], 10)
                    self.assertEqual(cm.exception.status, "invalid_transport_output")

    def test_transport_error_is_retryable(self):
        with fixtures.repo(ENV), patch.object(adapters.urllib.request, "build_opener") as transport:
            transport.return_value.open.side_effect = URLError("unreachable")
            with self.assertRaises(CallError) as cm:
                adapters.call(model(), fixtures.ROWS[0], 10)
        self.assertEqual((cm.exception.status, cm.exception.retryable), ("transport_error", True))

    def test_revision_must_be_a_full_commit_id(self):
        config._check_model(model())
        for bad in ("", "e17c4ecd996d", REVISION.upper(), REVISION + "0", 42, None):
            with self.subTest(bad=bad), self.assertRaisesRegex(config.ConfigError, "revision"):
                config._check_model(model(request={"revision": bad}))
        with self.assertRaisesRegex(config.ConfigError, "not used by provider vllm-sr"):
            config._check_model(model(request={"region": "eu"}))

    def test_committed_entry_pins_the_served_revision_and_has_a_logo(self):
        entry = config.get_model("mobius-1")
        self.assertEqual((entry["provider"], entry["model"], entry["vision"]), ("vllm-sr", "vllm-sr/mobius-1", True))
        self.assertEqual(entry["request"], {"revision": REVISION})
        self.assertNotIn("pricing", entry)
        self.assertEqual(config.load_logos()[entry["vendor"]], "vllm-sr.ai")

    def test_the_key_and_the_override_are_redacted_and_kept_from_cli_children(self):
        with fixtures.repo({**ENV, "VLLM_SR_BASE_URL": "https://bench.example.com/v1"}):
            self.assertEqual(openai_compat.redact({"echo": f"Bearer {fixtures.FAKE_KEY} at {OTHER} (bench.example.com)"}),
                             {"echo": "Bearer [REDACTED] at [ENDPOINT]/systemone ([ENDPOINT])"})
        self.assertIn("VLLM_SR_API_KEY", adapters.HARNESS_SECRETS)
        self.assertIn("VLLM_SR_BASE_URL", adapters.HARNESS_SECRETS)


class VllmSrRun(unittest.TestCase):
    def run_and_publish(self, env=None, fail_first=False):
        """A full run on the fixture corpus through the adapter (the transport faked), then `publish`. With
        fail_first, the first call fails with an error body that names the URL it was sent to."""
        urls = []

        def answer(request, timeout=None):
            urls.append(request.full_url)
            if fail_first and len(urls) == 1:
                raise HTTPError(request.full_url, 503, "busy", {}, io.BytesIO(f"{request.full_url} is busy".encode()))
            state = json.loads(request.data)["state"]
            return opened(reply("b" if "2r" in state["message"] else "a"))

        with fixtures.repo({**ENV, **(env or {})}) as root, patch.object(runner.time, "sleep"), \
                patch.object(adapters.urllib.request, "build_opener") as transport:
            cfg = json.loads((root / "config/models.json").read_text())
            cfg["models"].append(model())
            cfg["logos"]["vLLM Semantic Router"] = "example.com"
            (root / "config/models.json").write_text(json.dumps(cfg))
            transport.return_value.open.side_effect = answer
            meta_ = runner.run(argparse.Namespace(model="fake-mobius-1", run_id="mobius-test", api_model=None, jobs=1,
                                                  timeout=5, max_attempts=2, limit=None, ids=None,
                                                  retry_errors=False))
            local = [json.loads(line) for line in (root / "runs/mobius-test/results.jsonl").read_text().splitlines()]
            results.publish("mobius-test")
            folder = root / "results/mini/fake-mobius-1"
            published = json.loads((folder / "metadata.json").read_text())
            predictions = [json.loads(line) for line in (folder / "predictions.jsonl").read_text().splitlines()]
            written = {d: "".join(p.read_text(errors="replace") for p in (root / d).rglob("*") if p.is_file())
                       for d in ("runs", "results")}
        return meta_, local, published, predictions, written, urls

    def test_a_run_keeps_the_revision_locally_and_publishes_only_answers(self):
        meta_, local, published, predictions, written, urls = self.run_and_publish()
        self.assertEqual((meta_["status"], meta_["question_correct"], meta_["question_total"]), ("completed", 3, 3))
        self.assertEqual(set(urls), {PUBLIC})
        self.assertEqual(meta_["config"]["request"], {"revision": REVISION})
        self.assertEqual(meta_["config"]["api_model"], "vllm-sr/mobius-1")
        self.assertEqual(meta_["config"]["endpoint_id"], openai_compat.endpoint_id(PUBLIC))
        self.assertEqual({r["raw_response"]["meta"]["revision"] for r in local}, {REVISION})
        self.assertEqual({r["provider_duration_ms"] for r in local}, {119.75})
        self.assertEqual(published["request"], {"revision": REVISION})
        self.assertEqual(published["model"]["resolved_models"], ["vllm-sr/mobius-1"])
        self.assertEqual([set(json.loads(p["output_text"])) for p in predictions], [{"answers"}] * 3)
        for text in written.values():
            self.assertNotIn(fixtures.FAKE_KEY, text)
            self.assertNotIn("app.vllm-sr.ai", text)

    def test_a_run_on_the_override_never_writes_its_endpoint(self):
        meta_, local, published, predictions, written, urls = self.run_and_publish(
            {"VLLM_SR_BASE_URL": "https://bench.example.com/v1/"}, fail_first=True)
        self.assertEqual((meta_["status"], meta_["question_correct"]), ("completed", 3))
        self.assertEqual(set(urls), {OTHER})
        self.assertEqual(len(urls), 4)
        self.assertEqual(meta_["config"]["endpoint_id"], openai_compat.endpoint_id(OTHER))
        self.assertNotEqual(meta_["config"]["endpoint_id"], openai_compat.endpoint_id(PUBLIC))
        self.assertEqual(published["run"]["endpoint_id"], openai_compat.endpoint_id(OTHER))
        self.assertIn("[ENDPOINT]", written["runs"])
        for text in written.values():
            self.assertNotIn("bench.example.com", text)
            self.assertNotIn(fixtures.FAKE_KEY, text)


if __name__ == "__main__":
    unittest.main()
