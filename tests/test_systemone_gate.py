"""The key and model gate, image placement and error answers that the Modal System One servers share."""
import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("systemone_gate",
                                              Path(__file__).resolve().parents[1] / "scripts/systemone_gate.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)

KEY = "k" * 24
MODEL = "owner/model@revision"


class RequireKey(unittest.TestCase):
    def test_missing_key_stops_the_deploy(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(SystemExit) as raised:
            gate.require_key("SERVE_API_KEY")
        self.assertIn("SERVE_API_KEY", str(raised.exception))

    def test_short_key_stops_the_deploy_without_echoing_it(self):
        with patch.dict(os.environ, {"SERVE_API_KEY": "s" * 23}), self.assertRaises(SystemExit) as raised:
            gate.require_key("SERVE_API_KEY")
        self.assertNotIn("s" * 23, str(raised.exception))

    def test_key_of_24_characters_is_returned(self):
        with patch.dict(os.environ, {"SERVE_API_KEY": KEY}):
            self.assertEqual(gate.require_key("SERVE_API_KEY"), KEY)


class Refusal(unittest.TestCase):
    def test_right_key_and_model_is_answered(self):
        self.assertIsNone(gate.refusal(f"Bearer {KEY}", {"model": MODEL}, KEY, MODEL))

    def test_missing_wrong_or_unprefixed_key_is_401(self):
        for authorization in ("", f"Bearer {'x' * 24}", KEY, f"bearer {KEY}", f"Bearer {KEY} "):
            with self.subTest(authorization=authorization):
                self.assertEqual(gate.refusal(authorization, {"model": MODEL}, KEY, MODEL),
                                 (401, "invalid bearer key"))

    def test_other_or_missing_model_is_422_naming_the_served_model(self):
        for body in ({"model": "other"}, {}):
            with self.subTest(body=body):
                self.assertEqual(gate.refusal(f"Bearer {KEY}", body, KEY, MODEL),
                                 (422, f"this endpoint serves {MODEL}"))

    def test_key_is_checked_before_the_model(self):
        self.assertEqual(gate.refusal("", {"model": "other"}, KEY, MODEL)[0], 401)


class PlaceImages(unittest.TestCase):
    def test_a_state_without_images_is_unchanged(self):
        for urls in (None, []):
            with self.subTest(urls=urls):
                self.assertEqual(gate.place_images({"a": 1}, urls), ({"a": 1}, None))

    def test_images_go_in_front_of_the_state_in_order(self):
        state, assets = gate.place_images({"a": 1}, ["data:image/png;base64,QQ==", "data:image/jpeg;base64,Qg=="])
        self.assertEqual(state, ["⟦vsr-image-1⟧", "⟦vsr-image-2⟧", {"a": 1}])
        self.assertEqual(assets, {"⟦vsr-image-1⟧": {"type": "image", "data_base64": "data:image/png;base64,QQ=="},
                                  "⟦vsr-image-2⟧": {"type": "image", "data_base64": "data:image/jpeg;base64,Qg=="}})


class Reply(unittest.TestCase):
    BODY = {"model": MODEL, "state": {"a": 1}, "questions": {"q": {}}}

    def reply(self, answer, body=BODY, authorization=f"Bearer {KEY}", **options):
        return gate.reply(answer, authorization, body, KEY, MODEL, **options)

    def failing(self, error):
        def answer(_body):
            raise error
        return answer

    def test_the_answer_is_returned(self):
        self.assertEqual(self.reply(lambda body: {"state": body["state"]}), (200, {"state": {"a": 1}}))

    def test_a_refused_or_incomplete_request_never_reaches_the_model(self):
        unreached = self.failing(AssertionError("the model was called"))
        self.assertEqual(self.reply(unreached, authorization=""), (401, {"detail": "invalid bearer key"}))
        for change in ({"state": None}, {"questions": None}, {"questions": {}}, {"questions": ["q"]}):
            with self.subTest(change=change):
                self.assertEqual(self.reply(unreached, {**self.BODY, **change}),
                                 (422, {"detail": "state and a non-empty questions object are required"}))

    def test_a_bad_request_is_422_or_its_own_status(self):
        too_large = ValueError("too long")
        too_large.status = 413
        self.assertEqual(self.reply(self.failing(ValueError("bad option"))), (422, {"detail": "bad option"}))
        self.assertEqual(self.reply(self.failing(too_large)), (413, {"detail": "too long"}))

    def test_an_error_inside_the_model_is_not_blamed_on_the_request(self):
        with self.assertRaises(KeyError):
            self.reply(self.failing(KeyError("weight")))
        with self.assertRaises(ValueError):
            self.reply(self.failing(ValueError("shape")), bad_request=LookupError)


if __name__ == "__main__":
    unittest.main()
