import asyncio
import importlib.util
import json
import shutil
import threading
import urllib.error
import urllib.request
from pathlib import Path

from fastapi.testclient import TestClient

from labelu.internal.common.config import settings
from labelu.internal.common.storage import get_storage_backend

REPO_ROOT = Path(__file__).resolve().parents[3]


def _load_script_module(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / rel_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestMockModelServer:
    def test_health_and_predict_endpoints(self) -> None:
        mock_mod = _load_script_module("mock_model_server", "scripts/mock_model_server.py")
        server = mock_mod.create_server("127.0.0.1", 0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            # GET /health
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as resp:
                assert resp.status == 200
                health = json.loads(resp.read().decode("utf-8"))
                assert health["status"] == "ok"
                assert health["mock"] is True

            # POST /predict across all 4 supported tools
            req_body = {
                "request_id": "req-1",
                "image_url": "http://localhost:8000/api/v1/tasks/attachment/upload/1/warehouse_forklift_04.png",
                "labels": [
                    {"name": "vehicle", "tool": "rectTool"},
                    {"name": "drivable_area", "tool": "polygonTool"},
                    {"name": "lane_line", "tool": "lineTool"},
                    {"name": "landmark", "tool": "pointTool"},
                ],
                "constraints": {
                    "allowed_tools": ["rectTool", "polygonTool", "lineTool", "pointTool"],
                    "max_results_per_label": 5,
                },
            }
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/predict",
                data=json.dumps(req_body).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                assert resp.status == 200
                pred = json.loads(resp.read().decode("utf-8"))
                assert pred["model"] == mock_mod.MOCK_MODEL_NAME
                tools_returned = {item["toolName"] for item in pred["results"]}
                assert tools_returned == {"rectTool", "polygonTool", "lineTool", "pointTool"}
                for item in pred["results"]:
                    if item["toolName"] == "rectTool":
                        assert item["result"]["width"] > 0 and item["result"]["height"] > 0
                    elif item["toolName"] == "polygonTool":
                        assert len(item["result"]["points"]) >= 3
                    elif item["toolName"] == "lineTool":
                        assert len(item["result"]["points"]) >= 2
                    elif item["toolName"] == "pointTool":
                        assert "x" in item["result"] and "y" in item["result"]

            # Fallback geometry for unknown filename
            fallback = mock_mod.build_mock_predictions(
                {
                    "image_url": "http://localhost:8000/custom_image.png",
                    "labels": [{"name": "Cat", "tool": "rectTool"}],
                    "constraints": {"allowed_tools": ["rectTool"]},
                }
            )
            assert len(fallback["results"]) == 1
            assert fallback["results"][0]["label"] == "Cat"
            assert fallback["results"][0]["result"]["width"] > 0

            # Invalid JSON -> 400
            bad_req = urllib.request.Request(
                f"http://127.0.0.1:{port}/predict",
                data=b"not-json",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                urllib.request.urlopen(bad_req, timeout=5)
                raise AssertionError("Expected HTTP 400")
            except urllib.error.HTTPError as exc:
                assert exc.code == 400
        finally:
            server.shutdown()
            server.server_close()


class TestSeedPreview:
    def _isolate_media(self, tmp_path: Path, monkeypatch) -> None:
        media_dir = tmp_path / "media"
        media_dir.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(settings, "MEDIA_ROOT", media_dir)
        get_storage_backend.cache_clear()

    def test_seed_preview_creates_multimodal_tasks_idempotently(
        self, client: TestClient, tmp_path: Path, monkeypatch
    ) -> None:
        self._isolate_media(tmp_path, monkeypatch)
        try:
            seed_mod = _load_script_module("seed_preview", "scripts/seed_preview.py")

            # Run seeder against the isolated hermetic test DB + storage
            asyncio.run(seed_mod.seed())
            # Second invocation must be idempotent
            asyncio.run(seed_mod.seed())

            login = client.post(
                "/api/v1/users/login",
                json={"username": seed_mod.DEMO_USERNAME, "password": seed_mod.DEMO_PASSWORD},
            )
            assert login.status_code == 200
            token = login.json()["data"]["token"]
            headers = {"Authorization": token if token.startswith("Bearer ") else f"Bearer {token}"}

            tasks_resp = client.get("/api/v1/tasks", params={"page": 0, "size": 20}, headers=headers)
            assert tasks_resp.status_code == 200
            tasks = tasks_resp.json()["data"]
            by_media = {t["media_type"]: t for t in tasks}

            assert "IMAGE" in by_media
            assert "AUDIO" in by_media
            if shutil.which("ffmpeg"):
                assert "VIDEO" in by_media

            # Image task: 5 samples covering DONE, SKIPPED, NEW + 1 pre-annotated sample
            img_id = by_media["IMAGE"]["id"]
            img_samples = client.get(
                f"/api/v1/tasks/{img_id}/samples",
                params={"page": 0, "size": 20},
                headers=headers,
            ).json()["data"]
            assert len(img_samples) == 5
            assert {s["state"] for s in img_samples} == {"DONE", "SKIPPED", "NEW"}
            pre_annotated_samples = [s for s in img_samples if s["is_pre_annotated"]]
            assert len(pre_annotated_samples) == 1
            assert pre_annotated_samples[0]["file"]["filename"] == "crosswalk_preann_03.png"

            # Audio task: 4 samples covering DONE, SKIPPED, NEW
            audio_id = by_media["AUDIO"]["id"]
            audio_samples = client.get(
                f"/api/v1/tasks/{audio_id}/samples",
                params={"page": 0, "size": 20},
                headers=headers,
            ).json()["data"]
            assert len(audio_samples) == 4
            assert {s["state"] for s in audio_samples} == {"DONE", "SKIPPED", "NEW"}

            # Video task (when ffmpeg is available): 3 MP4 clips covering DONE, NEW, SKIPPED
            if "VIDEO" in by_media:
                video_id = by_media["VIDEO"]["id"]
                video_samples = client.get(
                    f"/api/v1/tasks/{video_id}/samples",
                    params={"page": 0, "size": 20},
                    headers=headers,
                ).json()["data"]
                assert len(video_samples) == 3
                assert {s["state"] for s in video_samples} == {"DONE", "NEW", "SKIPPED"}
                assert all(s["file"]["filename"].endswith(".mp4") for s in video_samples)
        finally:
            get_storage_backend.cache_clear()

    def test_seed_preview_with_mock_ai_auto_label_end_to_end(
        self, client: TestClient, tmp_path: Path, monkeypatch
    ) -> None:
        self._isolate_media(tmp_path, monkeypatch)
        seed_mod = _load_script_module("seed_preview", "scripts/seed_preview.py")
        mock_mod = _load_script_module("mock_model_server", "scripts/mock_model_server.py")

        try:
            asyncio.run(seed_mod.seed())
            login = client.post(
                "/api/v1/users/login",
                json={"username": seed_mod.DEMO_USERNAME, "password": seed_mod.DEMO_PASSWORD},
            )
            token = login.json()["data"]["token"]
            headers = {"Authorization": token if token.startswith("Bearer ") else f"Bearer {token}"}
            tasks = client.get("/api/v1/tasks", params={"page": 0, "size": 20}, headers=headers).json()["data"]
            img_task = next(t for t in tasks if t["media_type"] == "IMAGE")
            img_samples = client.get(
                f"/api/v1/tasks/{img_task['id']}/samples",
                params={"page": 0, "size": 20, "sort": "inner_id:asc"},
                headers=headers,
            ).json()["data"]
            target_sample = next(s for s in img_samples if s["file"]["filename"] == "warehouse_forklift_04.png")

            server = mock_mod.create_server("127.0.0.1", 0)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                monkeypatch.setattr(settings, "AI_AUTO_LABEL_ENABLED", True)
                monkeypatch.setattr(settings, "AI_MODEL_ENDPOINT", f"http://127.0.0.1:{port}/predict")
                monkeypatch.setattr(settings, "AI_PROVIDER", "preview_mock")
                monkeypatch.setattr(settings, "AI_MODEL_NAME", mock_mod.MOCK_MODEL_NAME)

                resp = client.post(
                    f"/api/v1/tasks/{img_task['id']}/samples/{target_sample['id']}/auto_label",
                    headers=headers,
                    json={"overwrite": True, "filter_by_labels": True},
                )
                assert resp.status_code == 200
                data = resp.json()["data"]
                assert data["status"] == "COMPLETED"
                assert data["model"] == mock_mod.MOCK_MODEL_NAME
                assert data["pre_annotation_id"] is not None

                # Verify persisted pre-annotation contains valid normalized geometry
                pre_anns = client.get(
                    f"/api/v1/tasks/{img_task['id']}/pre_annotations",
                    params={"sample_name": "warehouse_forklift_04.png", "page": 0, "size": 10},
                    headers=headers,
                ).json()["data"]
                assert len(pre_anns) >= 1
                parsed = json.loads(pre_anns[-1]["data"])
                assert parsed["meta"]["source_type"] == "ai_generated"
                assert len(parsed["annotations"]["rectTool"]["result"]) >= 1
            finally:
                server.shutdown()
                server.server_close()
        finally:
            get_storage_backend.cache_clear()
