"""AI原始号码→平滑先验→系统十注，全部使用内存假客户端，无外部费用。"""

import copy
import json
import os
from collections import Counter
from fractions import Fraction
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import main
from modules.dlt.backend.ai import AISelectionError, OpenAICompatibleSelector
from modules.dlt.backend.ai_seeded import build_seed_reference, mix_sampling_weights, validate_seeds
from modules.dlt.backend.automation import AutomationRunner
from modules.dlt.backend.coverage import validate_ticket_portfolio
from modules.dlt.backend.data import load_draws, write_json_atomic
from modules.dlt.backend.journal import PredictionJournal
from modules.dlt.backend.notifier import format_prediction_text
from modules.dlt.backend.predictor import generate_prediction, prediction_profile, _candidate_pool, _area_features, _strategy_scores
from modules.dlt.backend.runtime import PredictionStore, GenerationBlocked, read_state
from tests.fixtures import history_rows
from modules.dlt.tests.test_ai import FakeResponse, api_response, sse_event


def seeds(shift=0):
    return [{"front": [f"{n + shift:02d}" for n in (1, 2, 3, 4, last)], "back": ["01", "02"]}
            for last in range(5, 15)]


class SeedClient:
    profile_id = "test-seed-client"
    model = "offline-seed-model"

    def __init__(self, value=None):
        self.value = {"seeds": seeds()} if value is None else value
        self.requests = []

    def predict_seeds(self, request):
        self.requests.append(copy.deepcopy(request))
        return copy.deepcopy(self.value)

    def select(self, _request):
        raise AssertionError("AI先验模式不得二次重排")


class AISeededTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = history_rows(205)

    def generate(self, client=None):
        return generate_prediction(self.rows, model_policy="ai_seeded", ai_selector=client or SeedClient(), candidate_count=100)

    def test_normalizes_valid_numbers_but_rejects_missing_duplicate_and_out_of_range(self):
        unformatted = [{"front": [int(n) for n in reversed(t["front"])], "back": ["2", "1"]} for t in seeds()]
        self.assertEqual(validate_seeds(unformatted), seeds())
        invalid = [None, [], seeds()[:9], seeds() + seeds()[:1]]
        for bad in (0, 36, -1, True, 1.5, "001", "1e1", "０１", "<script>"):
            value = seeds()
            value[0]["front"][0] = bad
            invalid.append(value)
        repeated = seeds()
        repeated[-1] = {**repeated[0], "back": ["03", "04"]}
        invalid.append(repeated)
        repeated_number = seeds()
        repeated_number[0]["back"] = ["01", "01"]
        invalid.append(repeated_number)
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(AISelectionError):
                validate_seeds(value)

    def test_priors_are_separate_normalized_smoothed_frequencies(self):
        reference = build_seed_reference(seeds())
        self.assertEqual(sum(reference["frequencies"]["front"].values()), 50)
        self.assertEqual(sum(reference["frequencies"]["back"].values()), 20)
        for area, maximum in (("front", 35), ("back", 12)):
            self.assertEqual(len(reference["priors"][area]), maximum)
            self.assertAlmostEqual(sum(reference["priors"][area].values()), 1)
            self.assertTrue(all(p > 0 for p in reference["priors"][area].values()))
        self.assertAlmostEqual(reference["priors"]["front"]["01"], 11 / 85)
        self.assertAlmostEqual(reference["priors"]["front"]["35"], 1 / 85)
        self.assertAlmostEqual(reference["priors"]["back"]["01"], 11 / 32)
        self.assertAlmostEqual(reference["priors"]["back"]["12"], 1 / 32)
        weights = mix_sampling_weights({"01":3, "02":1}, {"01":0.1, "02":0.9})
        self.assertAlmostEqual(weights["01"], 0.75 * 0.75 + 0.25 * 0.1)
        self.assertAlmostEqual(sum(weights.values()), 1)

    def test_one_ai_request_then_system_ten_with_correct_cost_and_no_rerank_or_divination(self):
        client = SeedClient()
        prediction = self.generate(client)
        self.assertEqual(len(client.requests), 1)
        request = client.requests[0]
        self.assertEqual(request["known_history"], self.rows[:200])
        self.assertTrue(all(row["issue"] < prediction["target_issue"] for row in request["known_history"]))
        self.assertEqual(prediction["ai"]["status"], "seeded")
        self.assertTrue(prediction["ai"]["required"])
        self.assertEqual(prediction["ai_seed"]["seeds"], seeds())
        self.assertEqual(Counter(t["strategy"] for t in prediction["recommendations"]), {"balanced":4,"trend":3,"explore":3})
        self.assertNotIn("divination", prediction)
        self.assertTrue(all("divination" not in t["factors"] for t in prediction["recommendations"]))
        portfolio = validate_ticket_portfolio(prediction["recommendations"])
        self.assertEqual(portfolio["total_cost_yuan"], 30)
        self.assertEqual(Fraction(portfolio["first_or_second_prize"]["fraction"]), Fraction(210, 21425712))

    def test_actual_sampler_uses_normalized_mixture_and_seed_permutation_keeps_final_tickets(self):
        with patch("modules.dlt.backend.predictor._candidate_pool", wraps=_candidate_pool) as build:
            first = self.generate()
        self.assertEqual(build.call_count, 3)
        front_history = _strategy_scores(_area_features(self.rows, "front", 35), "balanced")
        expected = mix_sampling_weights(front_history, first["ai_seed"]["priors"]["front"])
        self.assertEqual(build.call_args_list[0].kwargs["sampling_weights"]["front"], expected)
        same = self.generate(SeedClient({"seeds":list(reversed(seeds()))}))
        self.assertEqual(first["recommendations"], same["recommendations"])
        other = self.generate(SeedClient({"seeds":seeds(19)}))
        self.assertNotEqual(first["recommendations"], other["recommendations"])
        self.assertEqual(first, self.generate())

    def test_profile_separates_old_modes_and_rejects_incompatible_options(self):
        profile = prediction_profile(SeedClient(), model_policy="ai_seeded")
        self.assertEqual(profile, prediction_profile(SeedClient()))
        with self.assertRaises(ValueError): prediction_profile(model_policy="evidence_gated")
        self.assertIn("prior25-laplace1-history200", profile)
        for kwargs in ({"ticket_count":3},{"selection_policy":"joint"},{"candidate_policy":"spread"}):
            with self.assertRaises(ValueError):
                prediction_profile(SeedClient(),model_policy="ai_seeded",**kwargs)

    def test_invalid_or_missing_ai_never_publishes_statistical_fallback(self):
        for value in ({"seeds":seeds()[:9]}, {"selections":[]}, {"seeds":[]}, []):
            with self.subTest(value=value), self.assertRaises(AISelectionError):
                self.generate(SeedClient(value))
        with self.assertRaises(AISelectionError):
            generate_prediction(self.rows,model_policy="ai_seeded")



    def test_transport_accepts_json_and_sse_for_raw_numbers_without_second_request(self):
        for stream in (False,True):
            calls=[]
            def opener(request,**kwargs):
                calls.append(json.loads(request.data))
                content=json.dumps({"seeds":seeds()})
                body=(sse_event(content,finish_reason="stop")+"data: [DONE]\n\n").encode() if stream else api_response(content)
                return FakeResponse(body,"text/event-stream" if stream else "application/json")
            client=OpenAICompatibleSelector(base_url="https://example.com/v1",api_key="test-secret",model="test-model",opener=opener)
            value=self.generate(client)
            self.assertEqual(value["ai_seed"]["seeds"],seeds())
            self.assertEqual(len(calls),1)
            request=json.loads(calls[0]["messages"][1]["content"])
            self.assertEqual(request["constraints"]["seed_count"],10)
            self.assertNotIn("candidates",request)

    def test_default_factory_uses_new_mode_with_required_ai(self):
        rows=self.rows
        with patch.dict(os.environ,{"AI_ENABLED":"true","AI_REQUIRED":"false"},clear=True), patch("modules.dlt.backend.cli.build_ai_selector",return_value=(SeedClient(),False)):
            predict,profile=main.build_predict_function()
            self.assertIn("ai-seeded",profile)
            self.assertEqual(predict(rows)["methodology"]["policy"],"ai_seeded")
        with patch.dict(os.environ,{},clear=True), self.assertRaisesRegex(ValueError,"AI_ENABLED=true"):
            main.build_predict_function()

