"""Regression checks for the free-tier synthetic planner comparison."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evaluation" / "tools"))
from compare_planners import evaluate_model, score_reply
from benchmark_cloud import ProviderStatus, load_keys, request_free_choice


OPTIONS = [
    {"id": "earliest", "date": "2026-12-07", "by_deadline": True},
    {"id": "deadline", "date": "2026-12-10", "by_deadline": True},
    {"id": "defer", "date": None, "by_deadline": True},
]


class PlannerBenchmarkTests(unittest.TestCase):
    def test_score_distinguishes_wrong_goal_ineligible_and_malformed(self):
        self.assertEqual(score_reply('{"choice":"earliest"}', OPTIONS, "deadline"),
                         ("goal_mismatch", "earliest"))
        self.assertEqual(score_reply('{"choice":"invented"}', OPTIONS, "deadline"),
                         ("blocked_choice", None))
        self.assertEqual(score_reply('{"choice":"defer","choice":"deadline"}', OPTIONS, "deadline"),
                         ("invalid_response", None))

    def test_fallback_preserves_final_accuracy_without_crediting_model(self):
        with patch("compare_planners.cases", return_value=[("flex", "flexibility", OPTIONS, "deadline")]), \
             patch("compare_planners.request_choice", return_value='{"choice":"defer"}'):
            report = evaluate_model("llama_cpp", "synthetic-model", "http://127.0.0.1:8081")
        self.assertEqual((report["correct"], report["final_correct"], report["fallbacks"]), (0, 1, 1))
        self.assertEqual(report["results"][0]["final_choice"], "deadline")

    def test_quota_response_stops_model_and_records_unattempted_cases(self):
        with patch("compare_planners.request_free_choice", side_effect=ProviderStatus(429)) as request:
            report = evaluate_model("groq", "openai/gpt-oss-20b", key="synthetic")
        self.assertEqual(request.call_count, 1)
        self.assertEqual(report["calls_attempted"], 1)
        self.assertEqual(report["not_attempted"], 35)
        self.assertEqual(report["stopped_on_http"], 429)
        self.assertEqual(report["final_correct"], 36)

    def test_key_file_reads_only_requested_names_and_accepts_google_alias(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "keys.env"
            path.write_text('GOOGLE_API_KEY="synthetic-key"\nOPENAI_API_KEY=unused\n', encoding="utf-8")
            self.assertEqual(load_keys(path, ["gemini"]), {"gemini": "synthetic-key"})

    def test_cloud_calls_keep_provider_endpoints_and_send_options_without_labels(self):
        cases = [
            ("groq", "openai/gpt-oss-20b", "api.groq.com", "/openai/v1/chat/completions",
             "Authorization", "Bearer synthetic-key",
             {"choices": [{"message": {"content": '{"choice":"deadline"}'}}]}),
            ("gemini", "gemini-3.5-flash-lite", "generativelanguage.googleapis.com",
             "/v1beta/models/gemini-3.5-flash-lite:generateContent", "x-goog-api-key", "synthetic-key",
             {"candidates": [{"content": {"parts": [{"text": '{"choice":"deadline"}'}]}}]}),
        ]
        for provider, model, host, path, header, expected_key, result in cases:
            with self.subTest(provider=provider), patch("benchmark_cloud.post_json", return_value=result) as post:
                raw = request_free_choice("flexibility", OPTIONS, provider, model, "synthetic-key")
                actual_host, actual_path, headers, payload = post.call_args.args
                self.assertEqual((actual_host, actual_path, headers[header]), (host, path, expected_key))
                self.assertNotIn("synthetic-key", json.dumps(payload))
                self.assertNotIn('"expected"', json.dumps(payload))
                self.assertEqual(json.loads(raw), {"choice": "deadline"})

    def test_models_outside_free_set_are_rejected_before_network(self):
        with patch("benchmark_cloud.post_json") as post:
            with self.assertRaises(ValueError):
                request_free_choice("earliest", OPTIONS, "groq", "paid-model", "synthetic")
            post.assert_not_called()
