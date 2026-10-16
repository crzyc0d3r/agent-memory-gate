"""Verify the public Jev contract without making network calls."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from memory_gate.jev_adapter import evaluate_live, parse_response, request_body
from memory_gate.models import Candidate, Context, Source


class JevContractTests(unittest.TestCase):
    def response(self):
        return {"model": "jev-test", "usage": {"input_tokens": 1, "output_tokens": 1}, "answers": {
            "support": {"type": "noul", "noul": 0.99},
            "scope": {"type": "choice", "choice": "trip", "confidence": 0.97,
                      "probabilities": {"user": 0.01, "trip": 0.95, "session": 0.03, "discard": 0.01}},
            "reuse_risk": {"type": "noul", "noul": 0.05},
        }}

    def test_real_shape_maps_to_local_contract(self):
        result = parse_response(self.response())
        self.assertEqual(result["scope"], "trip")
        self.assertEqual(result["scope_probability"], 0.95)
        self.assertEqual(result["support_probability"], 0.99)
        self.assertEqual(result["reuse_risk_probability"], 0.05)

    def test_invalid_answer_shapes_and_distributions_fail_closed(self):
        for bad in (None, {}, {"answers": []}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_response(bad)
        for field in ("confidence", "probabilities", "choice"):
            bad = self.response()
            del bad["answers"]["scope"][field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                parse_response(bad)
        bad = self.response()
        bad["answers"]["scope"]["probabilities"]["user"] = float("nan")
        with self.assertRaises(ValueError):
            parse_response(bad)
        bad = self.response()
        bad["answers"]["scope"]["choice"] = "user"
        with self.assertRaises(ValueError):
            parse_response(bad)

    def test_live_timeout_and_redirect_error_are_redacted(self):
        data = json.loads((Path(__file__).resolve().parents[1] / "examples" / "travel.json").read_text())
        raw = data["candidates"][0]
        candidate = Candidate.parse({key: value for key, value in raw.items() if key != "decision"})
        source = Source.parse(data["sources"][0])
        context = Context.parse(data["context"])
        for error in (TimeoutError("read timeout"), HTTPError("https://api.typesafe.ai/v1/systemone", 302, "redirect", {}, None)):
            with self.subTest(error=type(error).__name__):
                with patch.dict(os.environ, {"TYPESAFE_API_KEY": "synthetic-test-key"}):
                    with patch("memory_gate.jev_adapter.build_opener") as factory:
                        factory.return_value.open.side_effect = error
                        with self.assertRaises(RuntimeError) as caught:
                            evaluate_live(candidate, source, context)
                        self.assertNotIn("synthetic-test-key", str(caught.exception))
                        self.assertIsNone(factory.call_args.args[0].redirect_request(None, None, 302, "redirect", {}, "https://other.invalid"))

    def test_request_uses_named_typed_questions_and_no_credentials(self):
        data = json.loads((Path(__file__).resolve().parents[1] / "examples" / "travel.json").read_text())
        raw = data["candidates"][0]
        candidate = Candidate.parse({key: value for key, value in raw.items() if key != "decision"})
        result = request_body(candidate, Source.parse(data["sources"][0]), Context.parse(data["context"]))
        self.assertEqual(set(result), {"model", "state", "questions"})
        self.assertEqual(result["model"], "jev-latest")
        self.assertEqual(result["questions"]["scope"]["type"], "choice")
        self.assertEqual(set(result["questions"]["scope"]["criteria"]), {"user", "trip", "session", "discard"})
        self.assertEqual(result["questions"]["support"]["type"], "noul")
        self.assertEqual(result["state"]["candidate"]["evidence"], candidate.evidence)


if __name__ == "__main__":
    unittest.main()
