#!/usr/bin/env python3
"""Tests for KPI model attribution: engine_model_name, and the tps_models field
kpi_pass emits so the UI can name the model behind the decode rate. Also the
/api/requests query contract (`since`, `limit`, and its 400s)."""

import unittest

import fleet
import speculum


def _reset_kpi_state():
    S = speculum.S
    S.engines.clear()
    S._swap_models = []
    S.strata["models"] = []
    S.requests.clear()
    S.gpus.clear()
    S.gpu["last"] = None
    S.gpu["hist"].clear()
    S.gpu["present"] = None
    S.host["last"] = None


class TestEngineModelName(unittest.TestCase):
    def test_by_origin(self):
        swap = [("llama", "llama-3.3-70b"), ("ninfer", "NInfer-Qwen3-8B")]
        strata = ["strata-model"]
        e = {
            "llama":  {"key": "llama", "origin": "llama-swap", "up": True, "label": "llama-3.3-70b"},
            "ninfer": {"key": "ninfer", "origin": "ninfer", "up": True, "label": "NInfer-Qwen3-8B"},
            "strata": {"key": "strata", "origin": "strata", "up": True, "label": "Strata"},
            "ollama": {"key": "ollama", "origin": "ollama", "up": True, "label": "Ollama",
                       "models": [{"id": "qwen3:8b"}]},
            "down":   {"key": "vllm", "origin": "vllm", "up": False, "label": "vLLM",
                       "models": [{"id": "m"}]},
        }
        self.assertEqual(speculum.engine_model_name("llama", e["llama"], swap, strata), "llama-3.3-70b")
        self.assertEqual(speculum.engine_model_name("ninfer", e["ninfer"], swap, strata), "NInfer-Qwen3-8B")
        self.assertEqual(speculum.engine_model_name("strata", e["strata"], swap, strata), "strata-model")
        self.assertEqual(speculum.engine_model_name("ollama", e["ollama"], swap, strata), "qwen3:8b")
        self.assertIsNone(speculum.engine_model_name("vllm", e["down"], swap, strata))
        # idle llama-swap engine (absent from the running set) attributes no model
        self.assertIsNone(speculum.engine_model_name("llama", e["llama"], [], strata))

    def test_discovered_engine_without_models(self):
        e = {"key": "sglang", "origin": "sglang", "up": True, "label": "SGLang"}
        self.assertIsNone(speculum.engine_model_name("sglang", e, [], []))


class TestKpiPassTpsModels(unittest.TestCase):
    def setUp(self):
        _reset_kpi_state()

    def test_ninfer_decode_rate_names_model(self):
        S = speculum.S
        e = S.engine("ninfer", "NInfer-Qwen3-8B", "ninfer")
        e["up"] = True
        e["rates"] = {"decode_tps": 72.0}
        speculum.kpi_pass()
        self.assertEqual(S.kpi["last"]["tps_models"], ["NInfer-Qwen3-8B"])

    def test_llama_swap_model_from_running_set(self):
        S = speculum.S
        e = S.engine("llama", "llama-3.3-70b", "llama-swap")
        e["up"] = True
        e["rates"] = {"decode_tps": 45.0}
        S._swap_models = [("llama", "llama-3.3-70b")]
        speculum.kpi_pass()
        self.assertEqual(S.kpi["last"]["tps_models"], ["llama-3.3-70b"])

    def test_idle_engine_attributes_no_model(self):
        S = speculum.S
        e = S.engine("ninfer", "NInfer-Qwen3-8B", "ninfer")
        e["up"] = True
        e["rates"] = None            # up but not decoding: no model to attribute
        speculum.kpi_pass()
        self.assertEqual(S.kpi["last"]["tps_models"], [])


class TestBuiltinEndpoints(unittest.TestCase):
    """llama-swap and Strata can be moved off their stock ports, by url or by
    the host/port shorthand, since the built-in threads are not discovery."""

    def test_default_when_unset(self):
        self.assertEqual(speculum.endpoint_url({}, "http://127.0.0.1:9090"),
                         "http://127.0.0.1:9090")
        self.assertEqual(speculum.endpoint_url(None, "http://127.0.0.1:9090"),
                         "http://127.0.0.1:9090")

    def test_url_override(self):
        self.assertEqual(
            speculum.endpoint_url({"url": "http://127.0.0.1:9091/"},
                                  "http://127.0.0.1:9090"),
            "http://127.0.0.1:9091")

    def test_port_shorthand_overrides_default(self):
        self.assertEqual(
            speculum.endpoint_url({"port": 9091}, "http://127.0.0.1:9090"),
            "http://127.0.0.1:9091")

    def test_host_shorthand(self):
        self.assertEqual(
            speculum.endpoint_url({"host": "gpu.lan"},
                                  "http://127.0.0.1:8080"),
            "http://gpu.lan:8080")


class TestFleetContract(unittest.TestCase):
    def setUp(self):
        _reset_kpi_state()

    def _add_gpu(self, key, index, used, total):
        row = {"name": key, "temperature.gpu": 60 + index,
               "utilization.gpu": 70 + index, "power.draw": 200 + index,
               "memory.used_gb": used, "memory.total_gb": total,
               "memory.used": used * 1024, "memory.total": total * 1024,
               "t": 100 + index}
        fleet.update_record(speculum.S.gpus, key, "local", index, "local", "local", row)
        speculum.sync_legacy_gpu()

    def test_snapshot_and_tick_expose_each_gpu(self):
        self._add_gpu("local:0", 0, 2, 24)
        self._add_gpu("local:1", 1, 3, 48)
        snap = speculum.snapshot()
        self.assertEqual(snap["collector"]["version"], "2.0")
        self.assertEqual(snap["collector"]["gpu_count"], 2)
        self.assertEqual(len(snap["gpus"]), 2)
        self.assertEqual(snap["gpus"][0]["last"]["memory.used_gb"], 2)
        self.assertEqual(snap["gpus"][1]["hist"]["vram_gb"], [3])
        tick = speculum.tick()
        self.assertEqual(len(tick["gpus"]), 2)
        self.assertNotIn("hist", tick["gpus"][0])

    def test_kpi_vram_is_the_fleet_total(self):
        self._add_gpu("local:0", 0, 2, 24)
        self._add_gpu("local:1", 1, 3, 48)
        speculum.kpi_pass()
        self.assertEqual(speculum.S.kpi["last"]["vram"], 5.0)
        self.assertEqual(speculum.S.kpi["last"]["vram_total"], 72.0)
        self.assertEqual(speculum.S.kpi["last"]["gpu_count"], 2)
        speculum.S.gpus["local:1"]["up"] = False
        speculum.kpi_pass()
        self.assertEqual(speculum.S.kpi["last"]["vram"], 2.0)
        self.assertEqual(speculum.S.kpi["last"]["vram_total"], 24.0)
        self.assertEqual(speculum.S.kpi["last"]["gpu_count"], 1)


class _FakeHist:
    """Records the (since, limit) the API hands to the history layer."""

    def __init__(self):
        self.calls = []

    def requests(self, since, limit=1000):
        self.calls.append((since, limit))
        return []


class _JsonRecorder(speculum.Handler):
    """A Handler with its socket stripped out: records what _json would send,
    so the request-API query validation runs without a real server."""

    def __init__(self):
        self.responses = []

    def _json(self, obj, code=200):
        self.responses.append((code, obj))


class TestRequestsApiContract(unittest.TestCase):
    """GET /api/requests reads `since` (epoch seconds) and `limit`; the README
    documents those two params. History.requests then clamps limit to 1000."""

    def setUp(self):
        self._real_hist = speculum.HIST
        self.fake = _FakeHist()
        speculum.HIST = self.fake

    def tearDown(self):
        speculum.HIST = self._real_hist

    def test_defaults_since_zero_and_limit_1000(self):
        h = _JsonRecorder()
        h._requests_api("")
        self.assertEqual(self.fake.calls, [(0, 1000)])
        self.assertEqual(h.responses[-1][0], 200)

    def test_since_and_limit_are_passed_through(self):
        h = _JsonRecorder()
        h._requests_api("since=1700000000&limit=50")
        self.assertEqual(self.fake.calls, [(1700000000, 50)])
        self.assertEqual(h.responses[-1][0], 200)

    def test_non_integer_or_zero_limit_is_rejected(self):
        for query in ("since=abc", "limit=x", "limit=0"):
            with self.subTest(query=query):
                h = _JsonRecorder()
                h._requests_api(query)
                self.assertEqual(h.responses[-1], (400, {
                    "error": "since and limit must be integers"}))
        self.assertEqual(self.fake.calls, [])   # nothing was queried


if __name__ == "__main__":
    unittest.main()
