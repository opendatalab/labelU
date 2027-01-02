import importlib.util
import inspect
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PIL import Image


REPO_ROOT = Path(__file__).resolve().parents[5]


def _load_model_server(monkeypatch: pytest.MonkeyPatch, rel_path: str, module_name: str):
    """Import a model_server/*/server.py module without requiring GPU dependencies."""
    stub_torch = types.ModuleType("torch")
    stub_torch.Tensor = type("FakeTensor", (), {})
    stub_torch.cuda = types.SimpleNamespace(is_available=lambda: False)
    stub_torch.float16 = "float16"
    stub_torch.float32 = "float32"

    class _NoGrad:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    stub_torch.inference_mode = lambda: _NoGrad()

    stub_cv2 = types.ModuleType("cv2")
    stub_cv2.RETR_EXTERNAL = 0
    stub_cv2.CHAIN_APPROX_SIMPLE = 0
    stub_cv2.findContours = lambda *a, **kw: ([], None)

    stub_transformers = types.ModuleType("transformers")
    stub_transformers.AutoModelForCausalLM = MagicMock()
    stub_transformers.AutoProcessor = MagicMock()

    monkeypatch.setitem(sys.modules, "torch", stub_torch)
    monkeypatch.setitem(sys.modules, "cv2", stub_cv2)
    monkeypatch.setitem(sys.modules, "transformers", stub_transformers)

    server_path = REPO_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(module_name, server_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, module_name, mod)
    spec.loader.exec_module(mod)
    return mod


def _dummy_image() -> Image.Image:
    return Image.new("RGB", (200, 100), (255, 255, 255))


class TestGroundingDinoSamServer:
    def test_polygon_fallback_case_preservation_multi_tool_and_prompt(self, monkeypatch):
        mod = _load_model_server(
            monkeypatch,
            "model_server/grounding_dino_sam/server.py",
            "test_gdino_sam_server",
        )
        # predict must be sync so FastAPI runs inference off the asyncio event loop
        assert not inspect.iscoroutinefunction(mod.predict)

        captured_prompts = []
        monkeypatch.setattr(mod, "_download_image", lambda url: _dummy_image())
        monkeypatch.setattr(mod, "sam_model", None)  # --no-sam fallback path

        def fake_detect(image, text_prompt, **kwargs):
            captured_prompts.append(text_prompt)
            return (
                [[10.0, 20.0, 60.0, 80.0]],
                ["trafficlight"],  # lowercased by GroundingDINO
                [0.88],
            )

        monkeypatch.setattr(mod, "_detect_objects", fake_detect)

        req = mod.PredictRequest(
            image_url="http://example.com/a.png",
            labels=[
                mod.LabelItem(name="TrafficLight", tool="rectTool"),
                mod.LabelItem(name="TrafficLight", tool="polygonTool"),
            ],
            constraints=mod.Constraints(
                allowed_tools=["rectTool", "polygonTool"],
                filter_by_labels=True,
            ),
            prompt="custom traffic prompt",
        )
        resp = mod.predict(req)

        # Prompt override honored
        assert captured_prompts == ["custom traffic prompt ."]

        # Both tools sharing "TrafficLight" emitted with original casing preserved
        by_tool = {r.toolName: r for r in resp.results}
        assert set(by_tool.keys()) == {"rectTool", "polygonTool"}
        assert by_tool["rectTool"].label == "TrafficLight"
        assert by_tool["rectTool"].result == {"x": 10.0, "y": 20.0, "width": 50.0, "height": 60.0}

        # polygonTool emits valid 4-corner polygon (never {x, y, width, height})
        assert by_tool["polygonTool"].label == "TrafficLight"
        poly = by_tool["polygonTool"].result
        assert poly["type"] == "line"
        assert poly["points"] == [
            {"x": 10.0, "y": 20.0},
            {"x": 60.0, "y": 20.0},
            {"x": 60.0, "y": 80.0},
            {"x": 10.0, "y": 80.0},
        ]

    def test_sam_degenerate_mask_falls_back_to_4_corner_polygon_and_prompt_respects_allowed(self, monkeypatch):
        mod = _load_model_server(
            monkeypatch,
            "model_server/grounding_dino_sam/server.py",
            "test_gdino_sam_degenerate",
        )
        captured_prompts = []
        monkeypatch.setattr(mod, "_download_image", lambda url: _dummy_image())
        monkeypatch.setattr(mod, "sam_model", object())  # SAM loaded
        monkeypatch.setattr(mod, "_segment_box", lambda image, box: [[1]])
        monkeypatch.setattr(mod, "_mask_to_polygon", lambda mask, epsilon=0.005: [{"x": 1.0, "y": 2.0}, {"x": 3.0, "y": 4.0}])  # <3 pts

        def fake_detect(image, text_prompt, **kwargs):
            captured_prompts.append(text_prompt)
            return ([[5.0, 15.0, 25.0, 35.0]], ["roadsign"], [0.77])

        monkeypatch.setattr(mod, "_detect_objects", fake_detect)

        req = mod.PredictRequest(
            image_url="http://example.com/a.png",
            labels=[
                mod.LabelItem(name="RoadSign", tool="polygonTool"),
                mod.LabelItem(name="IgnoredRect", tool="rectTool"),
            ],
            constraints=mod.Constraints(allowed_tools=["polygonTool"], filter_by_labels=True),
        )
        resp = mod.predict(req)

        assert captured_prompts == ["RoadSign ."]
        assert len(resp.results) == 1
        assert resp.results[0].toolName == "polygonTool"
        assert resp.results[0].label == "RoadSign"
        assert resp.results[0].result == {
            "type": "line",
            "points": [
                {"x": 5.0, "y": 15.0},
                {"x": 25.0, "y": 15.0},
                {"x": 25.0, "y": 35.0},
                {"x": 5.0, "y": 35.0},
            ],
        }

    def test_gdino_sam_lru_cache_interactive_and_thresholds(self, monkeypatch):
        import numpy as np
        from fastapi import HTTPException

        mod = _load_model_server(
            monkeypatch,
            "model_server/grounding_dino_sam/server.py",
            "test_gdino_sam_interactive",
        )
        assert not inspect.iscoroutinefunction(mod.predict_interactive)

        # --no-sam -> interactive raises 501
        monkeypatch.setattr(mod, "sam_model", None)
        with pytest.raises(HTTPException) as exc_info:
            mod.predict_interactive(
                mod.InteractivePredictRequest(
                    image_url="http://example.com/a.png",
                    points=[mod.InteractivePoint(x=10, y=10, label=1)],
                )
            )
        assert exc_info.value.status_code == 501

        # Verify LRU cache eviction at maxsize=8
        mod.EMBEDDING_CACHE.clear()
        for i in range(10):
            mod.EMBEDDING_CACHE.put(f"k{i}", {"idx": i})
        assert len(mod.EMBEDDING_CACHE) == 8
        assert mod.EMBEDDING_CACHE.get("k0") is None
        assert mod.EMBEDDING_CACHE.get("k1") is None
        assert mod.EMBEDDING_CACHE.get("k9") == {"idx": 9}
        mod.EMBEDDING_CACHE.clear()

        # Mock SAM encoder + decoder to verify cache hit across interactive clicks
        encode_calls = []
        decode_kwargs = []
        epsilons_seen = []

        class _FakeTensorBox:
            def __init__(self, arr):
                self._arr = np.asarray(arr)

            def cpu(self):
                return self

            def numpy(self):
                return self._arr

        class _FakeInputs(dict):
            def to(self, dev):
                return self

        class _FakeSamProcessor:
            def __init__(self):
                self.image_processor = types.SimpleNamespace(
                    post_process_masks=lambda pred, orig, reshaped: [pred]
                )

            def __call__(self, image, **kwargs):
                data = {
                    "pixel_values": "px",
                    "original_sizes": _FakeTensorBox([[100, 200]]),
                    "reshaped_input_sizes": _FakeTensorBox([[100, 200]]),
                }
                for k in ("input_points", "input_labels", "input_boxes"):
                    if k in kwargs:
                        data[k] = kwargs[k]
                return _FakeInputs(data)

        class _FakeSamModel:
            def get_image_embeddings(self, pixel_values):
                encode_calls.append(pixel_values)
                return f"emb-{len(encode_calls)}"

            def __call__(self, **kwargs):
                decode_kwargs.append(kwargs)
                # Two candidate masks; mask 1 has higher IoU (0.93)
                m0 = np.zeros((100, 200), dtype=np.uint8)
                m1 = np.zeros((100, 200), dtype=np.uint8)
                m1[20:60, 30:90] = 1
                return types.SimpleNamespace(
                    pred_masks=_FakeTensorBox(np.stack([m0, m1])[None, ...]),
                    iou_scores=_FakeTensorBox([[0.42, 0.93]]),
                )

        monkeypatch.setattr(mod, "sam_model", _FakeSamModel())
        monkeypatch.setattr(mod, "sam_processor", _FakeSamProcessor())
        monkeypatch.setattr(mod, "_download_image", lambda url: _dummy_image())

        def fake_mask_to_poly(mask, epsilon=0.005):
            epsilons_seen.append(mod._clamp_epsilon(epsilon))
            return [{"x": 30.0, "y": 20.0}, {"x": 89.0, "y": 20.0}, {"x": 89.0, "y": 59.0}]

        monkeypatch.setattr(mod, "_mask_to_polygon", fake_mask_to_poly)

        # First click: cache miss -> encodes image once
        r1 = mod.predict_interactive(
            mod.InteractivePredictRequest(
                image_url="http://example.com/a.png",
                points=[mod.InteractivePoint(x=50, y=40, label=1)],
                box=mod.InteractiveBox(x1=20, y1=15, x2=100, y2=70),
                tool="polygonTool",
                label="Car",
                epsilon=0.02,
            )
        )
        assert r1.cache_hit is False
        assert len(encode_calls) == 1
        assert len(r1.results) == 1
        assert r1.results[0].label == "Car"
        assert r1.results[0].score == 0.93
        assert epsilons_seen == [0.02]

        # Second click refinement on same image: cache HIT -> 0 extra encodes!
        r2 = mod.predict_interactive(
            mod.InteractivePredictRequest(
                image_url="http://example.com/a.png",
                points=[
                    mod.InteractivePoint(x=50, y=40, label=1),
                    mod.InteractivePoint(x=5, y=5, label=0),
                ],
                tool="rectTool",
                label="Car",
                epsilon=0.9,  # clamped
            )
        )
        assert r2.cache_hit is True
        assert len(encode_calls) == 1
        assert decode_kwargs[-1]["image_embeddings"] == "emb-1"
        assert r2.results[0].toolName == "rectTool"
        assert r2.results[0].result == {"x": 30.0, "y": 20.0, "width": 59.0, "height": 39.0}
        assert r2.results[0].score == 0.93

        # Verify predict forwards box_threshold, text_threshold, and clamped epsilon
        detect_args = {}

        def fake_detect(image, text_prompt, box_threshold=0.25, text_threshold=0.25):
            detect_args["box_threshold"] = box_threshold
            detect_args["text_threshold"] = text_threshold
            return ([[10.0, 10.0, 50.0, 50.0]], ["car"], [0.85])

        monkeypatch.setattr(mod, "_detect_objects", fake_detect)
        monkeypatch.setattr(mod, "_segment_box", lambda img, box: np.ones((10, 10), dtype=np.uint8))
        epsilons_seen.clear()
        mod.predict(
            mod.PredictRequest(
                image_url="http://example.com/a.png",
                labels=[mod.LabelItem(name="Car", tool="polygonTool")],
                box_threshold=0.41,
                text_threshold=0.33,
                epsilon=0.015,
            )
        )
        assert detect_args == {"box_threshold": 0.41, "text_threshold": 0.33}
        assert epsilons_seen == [0.015]


class TestSam3Server:
    def test_set_image_called_once_polygon_fallback_prompt_and_device(self, monkeypatch):
        mod = _load_model_server(
            monkeypatch,
            "model_server/sam3/server.py",
            "test_sam3_server",
        )
        assert not inspect.iscoroutinefunction(mod.predict)

        set_image_calls = []
        prompt_calls = []

        class FakeProcessor:
            def set_image(self, image):
                set_image_calls.append(image)
                return {"encoded": True}

            def set_text_prompt(self, state, prompt):
                assert state == {"encoded": True}
                prompt_calls.append(prompt)
                return {
                    "boxes": [[5.0, 10.0, 55.0, 70.0]],
                    "masks": None,  # force 4-corner polygon fallback
                    "scores": [0.95],
                }

        monkeypatch.setattr(mod, "_download_image", lambda url: _dummy_image())
        monkeypatch.setattr(mod, "sam3_processor", FakeProcessor())

        req = mod.PredictRequest(
            image_url="http://example.com/a.png",
            labels=[
                mod.LabelItem(name="Car", tool="rectTool"),
                mod.LabelItem(name="RoadSign", tool="polygonTool"),
                mod.LabelItem(name="CenterPoint", tool="pointTool"),
            ],
            constraints=mod.Constraints(allowed_tools=["rectTool", "polygonTool", "pointTool"]),
        )
        resp = mod.predict(req)

        # set_image MUST only execute once across all 3 labels
        assert len(set_image_calls) == 1
        assert prompt_calls == ["Car", "RoadSign", "CenterPoint"]

        by_tool = {r.toolName: r for r in resp.results}
        assert by_tool["rectTool"].label == "Car"
        assert by_tool["polygonTool"].label == "RoadSign"
        assert len(by_tool["polygonTool"].result["points"]) == 4
        assert by_tool["pointTool"].result == {"x": 30.0, "y": 40.0}

        # Prompt override path (clear LRU cache first to verify uncached single-encode behavior,
        # then repeat same image to verify LRU cache hit!)
        mod.EMBEDDING_CACHE.clear()
        set_image_calls.clear()
        prompt_calls.clear()
        req_prompt = mod.PredictRequest(
            image_url="http://example.com/a.png",
            labels=[mod.LabelItem(name="RoadSign", tool="polygonTool")],
            constraints=mod.Constraints(allowed_tools=["polygonTool"], filter_by_labels=True),
            prompt="red stop sign",
        )
        resp_prompt = mod.predict(req_prompt)
        assert len(set_image_calls) == 1
        assert prompt_calls == ["red stop sign"]
        assert resp_prompt.results[0].label == "RoadSign"
        assert len(resp_prompt.results[0].result["points"]) == 4

        # Second call on the identical image reuses LRU embedding cache (0 additional set_image calls)
        resp_cached = mod.predict(req_prompt)
        assert len(set_image_calls) == 1
        assert len(resp_cached.results) == 1

        # Verify main() moves sam3_model to requested --device
        fake_model = MagicMock()
        fake_model.to.return_value = fake_model
        fake_model.eval.return_value = fake_model

        sam3_pkg = types.ModuleType("sam3")
        sam3_builder = types.ModuleType("sam3.model_builder")
        sam3_builder.build_sam3_image_model = lambda: fake_model
        sam3_model_pkg = types.ModuleType("sam3.model")
        sam3_proc_mod = types.ModuleType("sam3.model.sam3_image_processor")
        sam3_proc_mod.Sam3Processor = lambda m: MagicMock(model=m)

        monkeypatch.setitem(sys.modules, "sam3", sam3_pkg)
        monkeypatch.setitem(sys.modules, "sam3.model_builder", sam3_builder)
        monkeypatch.setitem(sys.modules, "sam3.model", sam3_model_pkg)
        monkeypatch.setitem(sys.modules, "sam3.model.sam3_image_processor", sam3_proc_mod)
        monkeypatch.setattr(mod.uvicorn, "run", lambda *a, **kw: None)
        monkeypatch.setattr(sys, "argv", ["server.py", "--device", "cuda:1"])

        mod.main()
        fake_model.to.assert_called_once_with("cuda:1")

    def test_sam3_degenerate_mask_fallback_and_non_linetool_default(self, monkeypatch):
        mod = _load_model_server(
            monkeypatch,
            "model_server/sam3/server.py",
            "test_sam3_degenerate",
        )
        monkeypatch.setattr(mod, "_download_image", lambda url: _dummy_image())
        monkeypatch.setattr(mod, "_mask_to_polygon", lambda mask, epsilon=0.005: [{"x": 0.0, "y": 0.0}])  # <3 pts

        class FakeProc:
            def set_image(self, image):
                return {"ok": True}

            def set_text_prompt(self, state, prompt):
                return {
                    "boxes": [[2.0, 4.0, 12.0, 24.0]],
                    "masks": [[[1]]],  # non-empty mask but <3 points after contour
                    "scores": [0.81],
                }

        monkeypatch.setattr(mod, "sam3_processor", FakeProc())

        req = mod.PredictRequest(
            image_url="http://example.com/a.png",
            labels=[
                mod.LabelItem(name="Lane", tool="lineTool"),
                mod.LabelItem(name="Building", tool="polygonTool"),
            ],
            constraints=mod.Constraints(allowed_tools=["lineTool", "polygonTool"], filter_by_labels=False),
            prompt="custom tower",
        )
        resp = mod.predict(req)
        assert len(resp.results) == 1
        assert resp.results[0].toolName == "polygonTool"
        assert resp.results[0].label == "custom tower"
        assert len(resp.results[0].result["points"]) == 4

    def test_sam3_lru_cache_interactive_and_score_threshold(self, monkeypatch):
        import numpy as np

        mod = _load_model_server(
            monkeypatch,
            "model_server/sam3/server.py",
            "test_sam3_interactive",
        )
        assert not inspect.iscoroutinefunction(mod.predict_interactive)
        mod.EMBEDDING_CACHE.clear()

        set_image_calls = []
        geom_calls = []
        epsilons_seen = []

        mask_hi = np.zeros((100, 200), dtype=np.uint8)
        mask_hi[10:50, 20:80] = 1

        class FakeSam3Proc:
            def set_image(self, image):
                set_image_calls.append(image)
                return {"backbone": f"feat-{len(set_image_calls)}"}

            def set_text_prompt(self, state, prompt):
                # Mutate state to prove shallow copy protects cached state
                state["mutated_prompt"] = prompt
                return {
                    "boxes": [[1.0, 2.0, 11.0, 12.0], [20.0, 20.0, 60.0, 60.0]],
                    "masks": [mask_hi, mask_hi],
                    "scores": [0.20, 0.88],
                }

            def add_geometric_prompt(self, box, label, state):
                geom_calls.append((box, label, state["backbone"]))
                return {
                    **state,
                    "masks": [np.zeros((100, 200), dtype=np.uint8), mask_hi],
                    "boxes": [[0.0, 0.0, 5.0, 5.0], [20.0, 10.0, 80.0, 50.0]],
                    "scores": [0.31, 0.94],
                }

        monkeypatch.setattr(mod, "sam3_processor", FakeSam3Proc())
        monkeypatch.setattr(mod, "_download_image", lambda url: _dummy_image())

        def fake_poly(mask, epsilon=0.005):
            epsilons_seen.append(mod._clamp_epsilon(epsilon))
            return [{"x": 20.0, "y": 10.0}, {"x": 79.0, "y": 10.0}, {"x": 79.0, "y": 49.0}]

        monkeypatch.setattr(mod, "_mask_to_polygon", fake_poly)

        # Predict with box_threshold=0.5 filters out the 0.20 detection and keeps 0.88
        p_resp = mod.predict(
            mod.PredictRequest(
                image_url="http://example.com/a.png",
                labels=[mod.LabelItem(name="Car", tool="polygonTool")],
                box_threshold=0.5,
                epsilon=0.03,
            )
        )
        assert len(set_image_calls) == 1
        assert len(p_resp.results) == 1
        assert p_resp.results[0].score == 0.88
        assert epsilons_seen == [0.03]

        # Cached state was NOT polluted by set_text_prompt mutation
        cached_val = mod.EMBEDDING_CACHE.get(mod._image_cache_key(_dummy_image()))
        assert "mutated_prompt" not in cached_val

        # Interactive call on same image -> cache HIT (0 extra set_image calls!)
        epsilons_seen.clear()
        i_resp = mod.predict_interactive(
            mod.InteractivePredictRequest(
                image_url="http://example.com/a.png",
                points=[mod.InteractivePoint(x=40, y=30, label=1)],
                box=mod.InteractiveBox(x1=20, y1=10, x2=80, y2=50),
                tool="polygonTool",
                label="Car",
                epsilon=0.01,
            )
        )
        assert i_resp.cache_hit is True
        assert len(set_image_calls) == 1
        assert len(geom_calls) == 2  # box + point
        assert i_resp.results[0].score == 0.94
        assert i_resp.results[0].label == "Car"
        assert epsilons_seen == [0.01]

        # Interactive rectTool on a DIFFERENT image -> cache MISS -> set_image called 2nd time
        other_img = Image.new("RGB", (200, 100), (10, 20, 30))
        monkeypatch.setattr(mod, "_download_image", lambda url: other_img)
        i_resp2 = mod.predict_interactive(
            mod.InteractivePredictRequest(
                image_url="http://example.com/b.png",
                points=[mod.InteractivePoint(x=40, y=30, label=1)],
                tool="rectTool",
                label="Car",
            )
        )
        assert i_resp2.cache_hit is False
        assert len(set_image_calls) == 2
        assert i_resp2.results[0].toolName == "rectTool"
        assert i_resp2.results[0].result == {"x": 20.0, "y": 10.0, "width": 59.0, "height": 39.0}


class TestFlorence2Server:
    def test_clamp_loc_odd_coords_max_per_label_point_line_and_prompt(self, monkeypatch):
        mod = _load_model_server(
            monkeypatch,
            "model_server/florence2/server.py",
            "test_florence2_server",
        )
        assert not inspect.iscoroutinefunction(mod.predict)

        # Clamping bounds [0, 999]
        assert mod._clamp_loc(-50.0, 200) == 0
        assert mod._clamp_loc(250.0, 200) == 999
        assert mod._clamp_loc(100.0, 200) == 500
        assert mod._clamp_loc(10.0, 0) == 0

        # Odd-length coordinates safely drop trailing element without IndexError
        pts = mod._coords_to_points([1, 2, 3, 4, 5, 6, 999])
        assert pts == [{"x": 1.0, "y": 2.0}, {"x": 3.0, "y": 4.0}, {"x": 5.0, "y": 6.0}]

        florence_calls = []

        def fake_run_florence(image, task_prompt, text_input=""):
            florence_calls.append((task_prompt, text_input))
            if task_prompt == "<CAPTION_TO_PHRASE_GROUNDING>":
                return {
                    "<CAPTION_TO_PHRASE_GROUNDING>": {
                        "bboxes": [
                            [-10.0, 0.0, 220.0, 110.0],
                            [10.0, 20.0, 50.0, 60.0],
                            [70.0, 20.0, 90.0, 40.0],
                        ],
                        "labels": ["trafficlight", "trafficlight", "trafficlight"],
                    }
                }
            if task_prompt == "<REGION_TO_SEGMENTATION>":
                # Verify clamped loc tokens in region_text
                assert "<loc_1000>" not in text_input
                assert "<loc_-" not in text_input
                return {
                    "<REGION_TO_SEGMENTATION>": {
                        # Odd-length coord list should still produce valid 3-point polygon
                        "polygons": [[[10, 10, 50, 10, 50, 50, 999]]],
                    }
                }
            return {task_prompt: {}}

        monkeypatch.setattr(mod, "_download_image", lambda url: _dummy_image())
        monkeypatch.setattr(mod, "_run_florence", fake_run_florence)

        req = mod.PredictRequest(
            image_url="http://example.com/a.png",
            labels=[
                mod.LabelItem(name="TrafficLight", tool="pointTool"),
                mod.LabelItem(name="TrafficLight", tool="lineTool"),
                mod.LabelItem(name="TrafficLight", tool="polygonTool"),
            ],
            constraints=mod.Constraints(
                allowed_tools=["pointTool", "lineTool", "polygonTool"],
                max_results_per_label=2,
                filter_by_labels=True,
            ),
            prompt="TrafficLight",
        )
        resp = mod.predict(req)

        # Prompt override triggered phrase grounding directly (no <OD> call)
        assert all(call[0] != "<OD>" for call in florence_calls)

        # lineTool MUST be skipped (never emit 0-point bbox lineTool)
        assert not any(r.toolName == "lineTool" for r in resp.results)

        # max_results_per_label=2 enforced for both pointTool and polygonTool
        point_res = [r for r in resp.results if r.toolName == "pointTool"]
        poly_res = [r for r in resp.results if r.toolName == "polygonTool"]
        assert len(point_res) == 2
        assert len(poly_res) == 2

        # pointTool emits bbox center, preserving original label casing
        assert point_res[0].label == "TrafficLight"
        assert point_res[1].result == {"x": 30.0, "y": 40.0}

        # polygonTool preserves casing & produces valid 3-point polygon
        assert poly_res[0].label == "TrafficLight"
        assert len(poly_res[0].result["points"]) == 3

    def test_segmentation_fallback_and_linetool_unfiltered_and_allowed_default(self, monkeypatch):
        mod = _load_model_server(
            monkeypatch,
            "model_server/florence2/server.py",
            "test_florence2_fallbacks",
        )
        monkeypatch.setattr(mod, "_download_image", lambda url: _dummy_image())

        def fake_run_florence(image, task_prompt, text_input=""):
            if task_prompt == "<OD>":
                return {
                    "<OD>": {
                        "bboxes": [[10.0, 20.0, 50.0, 80.0], [1.0, 2.0, 21.0, 22.0]],
                        "labels": ["lane", "building"],
                    }
                }
            if task_prompt == "<CAPTION_TO_PHRASE_GROUNDING>":
                return {
                    "<CAPTION_TO_PHRASE_GROUNDING>": {
                        "bboxes": [[10.0, 20.0, 30.0, 40.0]],
                        "labels": ["custom"],
                    }
                }
            if task_prompt == "<REGION_TO_SEGMENTATION>":
                # Return degenerate 2-point polygon to force 4-corner fallback
                return {"<REGION_TO_SEGMENTATION>": {"polygons": [[[1, 2, 3, 4]]]}}
            return {task_prompt: {}}

        monkeypatch.setattr(mod, "_run_florence", fake_run_florence)

        # Case 1: lineTool-only label should NOT be mis-emitted as rectTool when filter_by_labels=False,
        # and failed/degenerate segmentation should emit a valid 4-corner polygon (never a bbox dict)
        req1 = mod.PredictRequest(
            image_url="http://example.com/a.png",
            labels=[
                mod.LabelItem(name="Lane", tool="lineTool"),
                mod.LabelItem(name="Car", tool="rectTool"),
                mod.LabelItem(name="Building", tool="polygonTool"),
            ],
            constraints=mod.Constraints(
                allowed_tools=["rectTool", "lineTool", "polygonTool"],
                filter_by_labels=False,
            ),
        )
        resp1 = mod.predict(req1)
        assert not any(r.toolName == "lineTool" for r in resp1.results)
        assert not any(r.toolName == "rectTool" and r.label.lower() == "lane" for r in resp1.results)
        polys = [r for r in resp1.results if r.toolName == "polygonTool"]
        assert len(polys) >= 1
        bldg = next(r for r in polys if r.label == "Building")
        assert bldg.result == {
            "type": "line",
            "points": [
                {"x": 1.0, "y": 2.0},
                {"x": 21.0, "y": 2.0},
                {"x": 21.0, "y": 22.0},
                {"x": 1.0, "y": 22.0},
            ],
        }

        # Case 2: prompt-only request with allowed_tools=["pointTool"] must respect allowed_tools
        req2 = mod.PredictRequest(
            image_url="http://example.com/a.png",
            labels=[],
            constraints=mod.Constraints(allowed_tools=["pointTool"], filter_by_labels=False),
            prompt="custom",
        )
        resp2 = mod.predict(req2)
        assert len(resp2.results) == 1
        assert resp2.results[0].toolName == "pointTool"
        assert resp2.results[0].result == {"x": 20.0, "y": 30.0}

    def test_florence2_epsilon_simplification_and_interactive_501(self, monkeypatch):
        from fastapi import HTTPException

        mod = _load_model_server(
            monkeypatch,
            "model_server/florence2/server.py",
            "test_florence2_epsilon",
        )
        # Interactive endpoint cleanly returns 501
        with pytest.raises(HTTPException) as exc_info:
            mod.predict_interactive()
        assert exc_info.value.status_code == 501

        # Dense nearly-collinear rectangle perimeter simplifies cleanly under epsilon=0.02
        dense_rect = [
            0, 0, 25, 0.2, 50, 0, 75, 0.1, 100, 0,
            100, 50, 100, 100, 50, 99.9, 0, 100, 0, 50,
        ]

        def fake_run_florence(image, task_prompt, text_input=""):
            if task_prompt == "<OD>":
                return {"<OD>": {"bboxes": [[0.0, 0.0, 100.0, 100.0]], "labels": ["box"]}}
            if task_prompt == "<REGION_TO_SEGMENTATION>":
                return {"<REGION_TO_SEGMENTATION>": {"polygons": [[dense_rect]]}}
            return {task_prompt: {}}

        monkeypatch.setattr(mod, "_download_image", lambda url: _dummy_image())
        monkeypatch.setattr(mod, "_run_florence", fake_run_florence)

        req = mod.PredictRequest(
            image_url="http://example.com/a.png",
            labels=[mod.LabelItem(name="Box", tool="polygonTool")],
            constraints=mod.Constraints(allowed_tools=["polygonTool"], filter_by_labels=True),
            box_threshold=0.3,
            text_threshold=0.3,
            epsilon=0.02,
        )
        resp = mod.predict(req)
        assert len(resp.results) == 1
        pts = resp.results[0].result["points"]
        assert 3 <= len(pts) < len(dense_rect) // 2
