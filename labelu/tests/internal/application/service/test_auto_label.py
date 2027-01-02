import json
import uuid
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from labelu.internal.adapter.persistence import crud_auto_label_job
from labelu.internal.application.service import auto_label
from labelu.internal.common.config import settings
from labelu.internal.common.db import begin_transaction
from labelu.internal.common.error_code import ErrorCode, LabelUException
from labelu.internal.domain.models.auto_label_job import AutoLabelStatus


IMAGE_CONFIG = {
    "tools": [
        {
            "tool": "rectTool",
            "config": {
                "attributes": [
                    {"key": "Traffic Light", "value": "TrafficLight", "color": "#1890ff"},
                ]
            },
        },
        {
            "tool": "polygonTool",
            "config": {
                "attributes": [
                    {"key": "Road Area", "value": "RoadArea", "color": "#52c41a"},
                ]
            },
        },
        {
            "tool": "lineTool",
            "config": {
                "attributes": [
                    {"key": "Lane", "value": "Lane", "color": "#fa8c16"},
                ]
            },
        },
        {
            "tool": "pointTool",
            "config": {
                "attributes": [
                    {"key": "Landmark", "value": "Landmark", "color": "#eb2f96"},
                ]
            },
        },
    ]
}


class TestAutoLabelNormalization:
    def test_valid_mixed_case_and_all_tools_preserved(self):
        model_data = {
            "model": "test-model",
            "latency_ms": 42,
            "results": [
                {
                    "toolName": "rectTool",
                    "label": "TrafficLight",
                    "result": {"x": 10, "y": 20, "width": 30, "height": 40},
                    "score": 0.91,
                },
                {
                    "toolName": "polygonTool",
                    "label": "RoadArea",
                    "result": {
                        "type": "line",
                        "points": [
                            {"x": 0, "y": 0},
                            {"x": 10, "y": 0},
                            {"x": 10, "y": 10},
                        ],
                    },
                },
                {
                    "toolName": "lineTool",
                    "label": "Lane",
                    "result": {
                        "points": [{"x": 1, "y": 2}, {"x": 5, "y": 6}],
                    },
                },
                {
                    "toolName": "pointTool",
                    "label": "Landmark",
                    "result": {"x": 15.5, "y": 25.5},
                },
            ],
        }

        normalized = auto_label._normalize_results(model_data, "img.png", IMAGE_CONFIG)
        ann = normalized["annotations"]
        assert ann["rectTool"]["result"][0]["label"] == "TrafficLight"
        assert ann["rectTool"]["result"][0]["attributes"] == {"score": "0.91"}
        assert ann["polygonTool"]["result"][0]["label"] == "RoadArea"
        assert len(ann["polygonTool"]["result"][0]["points"]) == 3
        assert len(ann["lineTool"]["result"][0]["points"]) == 2
        assert ann["pointTool"]["result"][0]["x"] == 15.5

    def test_drops_zero_point_and_degenerate_polygons_and_lines(self):
        model_data = {
            "results": [
                # bbox dict mistakenly sent under polygonTool (no points key) -> dropped
                {
                    "toolName": "polygonTool",
                    "label": "RoadArea",
                    "result": {"x": 1, "y": 2, "width": 10, "height": 10},
                },
                # <3 points polygon -> dropped
                {
                    "toolName": "polygonTool",
                    "label": "RoadArea",
                    "result": {"points": [{"x": 0, "y": 0}, {"x": 1, "y": 1}]},
                },
                # <2 points line -> dropped
                {
                    "toolName": "lineTool",
                    "label": "Lane",
                    "result": {"points": [{"x": 0, "y": 0}]},
                },
                # 0 points line -> dropped
                {
                    "toolName": "lineTool",
                    "label": "Lane",
                    "result": {"points": []},
                },
                # valid rect kept
                {
                    "toolName": "rectTool",
                    "label": "TrafficLight",
                    "result": {"x": 1, "y": 2, "width": 3, "height": 4},
                },
            ]
        }

        normalized = auto_label._normalize_results(model_data, "img.png", IMAGE_CONFIG)
        ann = normalized["annotations"]
        assert "polygonTool" not in ann
        assert "lineTool" not in ann
        assert len(ann["rectTool"]["result"]) == 1

    def test_point_list_fallback_when_points_key_is_none(self):
        item = {
            "label": "RoadArea",
            "result": {
                "points": None,
                "pointList": [{"x": 0, "y": 0}, {"x": 10, "y": 0}, {"x": 10, "y": 10}],
            },
        }
        normalized = auto_label._normalize_single_result("polygonTool", item, 0)
        assert normalized is not None
        assert len(normalized["points"]) == 3

    def test_no_deprecated_get_event_loop_in_auto_label(self):
        import inspect
        source = inspect.getsource(auto_label)
        assert "get_event_loop(" not in source
        assert "get_running_loop(" in source

    @pytest.mark.parametrize(
        "tool_name,item",
        [
            ("rectTool", {"label": "Car", "result": {"x": 1, "y": 2}}),  # missing width/height
            ("rectTool", {"label": "Car", "result": {"x": "bad", "y": 2, "width": 3, "height": 4}}),
            ("rectTool", {"label": "Car", "result": {"x": float("nan"), "y": 2, "width": 3, "height": 4}}),
            ("rectTool", {"label": "Car", "result": {"x": True, "y": 2, "width": 3, "height": 4}}),
            ("pointTool", {"label": "P", "result": {"x": 10}}),  # missing y
            ("polygonTool", {"label": "Poly", "result": {"points": "not-a-list"}}),
            ("polygonTool", {"label": "Poly", "result": {"points": [{"x": 1}]}}),  # missing y
            ("lineTool", {"label": "Line", "result": {"points": [{"x": 1, "y": float("inf")}, {"x": 2, "y": 3}]}}),
            ("rectTool", "not-a-dict"),
        ],
    )
    def test_malformed_geometry_raises_502_not_keyerror(self, tool_name, item):
        with pytest.raises(LabelUException) as exc_info:
            auto_label._normalize_single_result(tool_name, item, 0)
        assert exc_info.value.status_code == 502
        assert exc_info.value.code == ErrorCode.CODE_56005_AUTO_LABEL_INVALID_RESPONSE.value[0]


def _setup_image_task(client: TestClient, headers: dict) -> tuple[int, int]:
    """Create an image task with configured tools and 1 NEW sample."""
    r = client.post(
        f"{settings.API_V1_STR}/tasks",
        headers=headers,
        json={
            "name": "auto-label-test-task",
            "description": "test",
            "tips": "test",
            "media_type": "IMAGE",
        },
    )
    assert r.status_code == 201
    task_id = r.json()["data"]["id"]

    patch_r = client.patch(
        f"{settings.API_V1_STR}/tasks/{task_id}",
        headers=headers,
        json={
            "media_type": "IMAGE",
            "config": json.dumps(IMAGE_CONFIG),
        },
    )
    assert patch_r.status_code == 200

    filename = f"sample-{uuid.uuid4().hex[:8]}.png"
    with open("labelu/tests/data/test.png", "rb") as fh:
        up = client.post(
            f"{settings.API_V1_STR}/tasks/{task_id}/attachments",
            headers=headers,
            files={"file": (filename, fh, "image/png")},
        )
    assert up.status_code == 201
    file_id = up.json()["data"]["id"]

    sc = client.post(
        f"{settings.API_V1_STR}/tasks/{task_id}/samples",
        headers=headers,
        json=[{"file_id": file_id, "data": {"result": "{}"}}],
    )
    assert sc.status_code == 201
    sample_id = sc.json()["data"]["ids"][0]
    return task_id, sample_id


class TestAutoLabelBatchJobEndpoints:
    def test_get_task_auto_label_job_empty_and_latest_and_active(
        self,
        client: TestClient,
        testuser_token_headers: dict,
        db: Session,
    ):
        task_id, _ = _setup_image_task(client, testuser_token_headers)

        # No job yet -> 200 with data=None
        resp = client.get(
            f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job",
            headers=testuser_token_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["data"] is None

        # Create a completed job then a processing job -> endpoint returns active job
        with begin_transaction(db):
            j1 = crud_auto_label_job.create(db, task_id=task_id, user_id=1, sample_count=3, filter_by_labels=True)
            crud_auto_label_job.update_status(db, j1, AutoLabelStatus.COMPLETED.value)
            j1_id = j1.id

        resp = client.get(
            f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job",
            headers=testuser_token_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["data"]["id"] == j1_id
        assert resp.json()["data"]["status"] == "COMPLETED"

        with begin_transaction(db):
            j2 = crud_auto_label_job.create(db, task_id=task_id, user_id=1, sample_count=5, filter_by_labels=True)
            crud_auto_label_job.update_status(db, j2, AutoLabelStatus.PROCESSING.value)
            j2_id = j2.id

        resp = client.get(
            f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job",
            headers=testuser_token_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["data"]["id"] == j2_id
        assert resp.json()["data"]["status"] == "PROCESSING"

    def test_duplicate_concurrent_batch_job_rejected_with_409(
        self,
        client: TestClient,
        testuser_token_headers: dict,
        monkeypatch: pytest.MonkeyPatch,
    ):
        task_id, _ = _setup_image_task(client, testuser_token_headers)
        monkeypatch.setattr(settings, "AI_AUTO_LABEL_ENABLED", True)
        monkeypatch.setattr(settings, "AI_MODEL_ENDPOINT", "http://mock-model.local/")

        scheduled_calls = []

        def fake_schedule(job_id, tid, sample_ids, filter_by_labels):
            # Capture without executing so job stays PENDING & active
            scheduled_calls.append((job_id, tid, sample_ids, filter_by_labels))

        try:
            with patch.object(auto_label, "_schedule_batch_job", side_effect=fake_schedule):
                first = client.post(
                    f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job",
                    headers=testuser_token_headers,
                    json={"filter_by_labels": True},
                )
                assert first.status_code == 200
                job_id = first.json()["data"]["id"]
                assert len(scheduled_calls) == 1
                assert scheduled_calls[0][0] == job_id

                # Second concurrent batch request for the SAME task must be rejected with 409
                second = client.post(
                    f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job",
                    headers=testuser_token_headers,
                    json={"filter_by_labels": True},
                )
                assert second.status_code == 409
                assert str(job_id) in second.json().get("msg", "")

                # GET /auto_label_job returns that active job for reload recovery
                status_resp = client.get(
                    f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job",
                    headers=testuser_token_headers,
                )
                assert status_resp.status_code == 200
                assert status_resp.json()["data"]["id"] == job_id
                assert status_resp.json()["data"]["status"] == "PENDING"
        finally:
            with auto_label._TASK_JOB_LOCK:
                auto_label._ACTIVE_TASK_JOBS.pop(task_id, None)

    def test_get_task_auto_label_job_404_for_missing_task(
        self,
        client: TestClient,
        testuser_token_headers: dict,
    ):
        resp = client.get(
            f"{settings.API_V1_STR}/tasks/999999/auto_label_job",
            headers=testuser_token_headers,
        )
        assert resp.status_code == 404

    def test_db_level_active_job_guard_rejects_duplicate_with_409(
        self,
        client: TestClient,
        testuser_token_headers: dict,
        db: Session,
        monkeypatch: pytest.MonkeyPatch,
    ):
        task_id, _ = _setup_image_task(client, testuser_token_headers)
        monkeypatch.setattr(settings, "AI_AUTO_LABEL_ENABLED", True)
        monkeypatch.setattr(settings, "AI_MODEL_ENDPOINT", "http://mock-model.local/")

        # Simulate an active job created by another worker (not in _ACTIVE_TASK_JOBS)
        with begin_transaction(db):
            existing = crud_auto_label_job.create(
                db, task_id=task_id, user_id=1, sample_count=2, filter_by_labels=True
            )
            crud_auto_label_job.update_status(db, existing, AutoLabelStatus.PROCESSING.value)
            existing_id = existing.id

        resp = client.post(
            f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job",
            headers=testuser_token_headers,
            json={"filter_by_labels": True},
        )
        assert resp.status_code == 409
        assert str(existing_id) in resp.json().get("msg", "")

    def test_schedule_failure_marks_job_failed_and_releases_lock(
        self,
        client: TestClient,
        testuser_token_headers: dict,
        monkeypatch: pytest.MonkeyPatch,
    ):
        task_id, _ = _setup_image_task(client, testuser_token_headers)
        monkeypatch.setattr(settings, "AI_AUTO_LABEL_ENABLED", True)
        monkeypatch.setattr(settings, "AI_MODEL_ENDPOINT", "http://mock-model.local/")

        with patch.object(
            auto_label, "_schedule_batch_job", side_effect=RuntimeError("executor down")
        ):
            with pytest.raises(RuntimeError, match="executor down"):
                client.post(
                    f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job",
                    headers=testuser_token_headers,
                    json={"filter_by_labels": True},
                )

        # In-memory lock cleared and DB row marked FAILED so a retry succeeds
        assert task_id not in auto_label._ACTIVE_TASK_JOBS
        latest = client.get(
            f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job",
            headers=testuser_token_headers,
        )
        assert latest.status_code == 200
        assert latest.json()["data"]["status"] == "FAILED"

        try:
            with patch.object(auto_label, "_schedule_batch_job", return_value=None):
                retry = client.post(
                    f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job",
                    headers=testuser_token_headers,
                    json={"filter_by_labels": True},
                )
                assert retry.status_code == 200
        finally:
            with auto_label._TASK_JOB_LOCK:
                auto_label._ACTIVE_TASK_JOBS.pop(task_id, None)

    def test_single_sample_auto_label_returns_502_on_malformed_model_geometry(
        self,
        client: TestClient,
        testuser_token_headers: dict,
        monkeypatch: pytest.MonkeyPatch,
    ):
        task_id, sample_id = _setup_image_task(client, testuser_token_headers)
        monkeypatch.setattr(settings, "AI_AUTO_LABEL_ENABLED", True)
        monkeypatch.setattr(settings, "AI_MODEL_ENDPOINT", "http://mock-model.local/")

        class _FakeResp:
            status_code = 200
            text = "{}"

            def raise_for_status(self):
                return None

            def json(self):
                return {
                    "model": "bad-model",
                    "results": [
                        {
                            "toolName": "rectTool",
                            "label": "TrafficLight",
                            "result": {"x": 10, "y": 20},  # missing width/height
                        }
                    ],
                }

        class _FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def post(self, url, json=None):
                return _FakeResp()

        with patch.object(auto_label.httpx, "AsyncClient", _FakeAsyncClient):
            resp = client.post(
                f"{settings.API_V1_STR}/tasks/{task_id}/samples/{sample_id}/auto_label",
                headers=testuser_token_headers,
                json={"overwrite": True},
            )
        assert resp.status_code == 502
        assert resp.json()["err_code"] == ErrorCode.CODE_56005_AUTO_LABEL_INVALID_RESPONSE.value[0]
