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


def _add_image_sample(client: TestClient, headers: dict, task_id: int) -> int:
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
    return sc.json()["data"]["ids"][0]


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

        def fake_schedule(job_id, tid, sample_ids, filter_by_labels, **kwargs):
            # Capture without executing so job stays PENDING & active
            scheduled_calls.append((job_id, tid, sample_ids, filter_by_labels, kwargs))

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

    def test_single_sample_auto_label_forwards_thresholds_and_clamped_epsilon(
        self,
        client: TestClient,
        testuser_token_headers: dict,
        monkeypatch: pytest.MonkeyPatch,
    ):
        task_id, sample_id = _setup_image_task(client, testuser_token_headers)
        monkeypatch.setattr(settings, "AI_AUTO_LABEL_ENABLED", True)
        monkeypatch.setattr(settings, "AI_MODEL_ENDPOINT", "http://mock-model.local/")

        captured = {}

        class _FakeResp:
            status_code = 200
            text = "{}"

            def raise_for_status(self):
                return None

            def json(self):
                return {
                    "model": "gdino-sam",
                    "results": [
                        {
                            "toolName": "rectTool",
                            "label": "TrafficLight",
                            "result": {"x": 1, "y": 2, "width": 10, "height": 12},
                            "score": 0.9,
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
                captured["url"] = url
                captured["json"] = json
                return _FakeResp()

        with patch.object(auto_label.httpx, "AsyncClient", _FakeAsyncClient):
            resp = client.post(
                f"{settings.API_V1_STR}/tasks/{task_id}/samples/{sample_id}/auto_label",
                headers=testuser_token_headers,
                json={
                    "overwrite": True,
                    "box_threshold": 0.4,
                    "text_threshold": 0.35,
                    "epsilon": 0.9,  # must clamp to 0.05
                },
            )
        assert resp.status_code == 200
        assert captured["json"]["box_threshold"] == 0.4
        assert captured["json"]["text_threshold"] == 0.35
        assert captured["json"]["epsilon"] == 0.05
        assert captured["json"]["constraints"]["box_threshold"] == 0.4
        assert captured["json"]["constraints"]["text_threshold"] == 0.35
        assert captured["json"]["constraints"]["epsilon"] == 0.05

    def test_batch_sample_ids_and_overwrite_and_thresholds(
        self,
        client: TestClient,
        testuser_token_headers: dict,
        monkeypatch: pytest.MonkeyPatch,
    ):
        task_id, s1 = _setup_image_task(client, testuser_token_headers)
        s2 = _add_image_sample(client, testuser_token_headers, task_id)
        s3 = _add_image_sample(client, testuser_token_headers, task_id)

        # Mark s3 as DONE
        patch_r = client.patch(
            f"{settings.API_V1_STR}/tasks/{task_id}/samples/{s3}",
            headers=testuser_token_headers,
            json={"state": "DONE", "data": {"result": "{}"}},
        )
        assert patch_r.status_code == 200

        monkeypatch.setattr(settings, "AI_AUTO_LABEL_ENABLED", True)
        monkeypatch.setattr(settings, "AI_MODEL_ENDPOINT", "http://mock-model.local/")

        # Selecting only DONE sample with overwrite=False -> 400 CODE_56006
        r_none = client.post(
            f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job",
            headers=testuser_token_headers,
            json={"sample_ids": [s3], "overwrite": False},
        )
        assert r_none.status_code == 400
        assert r_none.json()["err_code"] == ErrorCode.CODE_56006_AUTO_LABEL_NO_SAMPLES.value[0]

        scheduled = []

        def fake_schedule(job_id, tid, sample_ids, filter_by_labels, **kwargs):
            scheduled.append((job_id, sample_ids, kwargs))

        # Selecting [s1, s3] with overwrite=True queues both + forwards thresholds/epsilon
        try:
            with patch.object(auto_label, "_schedule_batch_job", side_effect=fake_schedule):
                r_sel = client.post(
                    f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job",
                    headers=testuser_token_headers,
                    json={
                        "sample_ids": [s1, s3],
                        "overwrite": True,
                        "box_threshold": 0.45,
                        "text_threshold": 0.3,
                        "epsilon": 0.02,
                    },
                )
            assert r_sel.status_code == 200
            job_id = r_sel.json()["data"]["id"]
            assert r_sel.json()["data"]["sample_count"] == 2
            assert scheduled[-1][1] == [s1, s3]
            assert scheduled[-1][2]["overwrite"] is True
            assert scheduled[-1][2]["box_threshold"] == 0.45
            assert scheduled[-1][2]["text_threshold"] == 0.3
            assert scheduled[-1][2]["epsilon"] == 0.02

            # Cancel first job so we can test overwrite=True with sample_ids=None (all 3 samples)
            c_resp = client.post(
                f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job/{job_id}/cancel",
                headers=testuser_token_headers,
            )
            assert c_resp.status_code == 200
            assert c_resp.json()["data"]["status"] == "CANCELLED"

            with patch.object(auto_label, "_schedule_batch_job", side_effect=fake_schedule):
                r_all = client.post(
                    f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job",
                    headers=testuser_token_headers,
                    json={"overwrite": True},
                )
            assert r_all.status_code == 200
            assert r_all.json()["data"]["sample_count"] == 3
            assert set(scheduled[-1][1]) == {s1, s2, s3}
        finally:
            with auto_label._TASK_JOB_LOCK:
                auto_label._ACTIVE_TASK_JOBS.pop(task_id, None)
                auto_label._CANCELLED_JOBS.clear()

    def test_cancel_and_retry_batch_job_controls(
        self,
        client: TestClient,
        testuser_token_headers: dict,
        db: Session,
        monkeypatch: pytest.MonkeyPatch,
    ):
        task_id, s1 = _setup_image_task(client, testuser_token_headers)
        s2 = _add_image_sample(client, testuser_token_headers, task_id)
        s3 = _add_image_sample(client, testuser_token_headers, task_id)

        monkeypatch.setattr(settings, "AI_AUTO_LABEL_ENABLED", True)
        monkeypatch.setattr(settings, "AI_MODEL_ENDPOINT", "http://mock-model.local/")

        # Create a completed job where ONLY s2 failed -> retry must queue ONLY [s2]
        with begin_transaction(db):
            failed_job = crud_auto_label_job.create(
                db,
                task_id=task_id,
                user_id=1,
                sample_count=3,
                filter_by_labels=True,
                overwrite=False,
                sample_ids=[s1, s2, s3],
            )
            crud_auto_label_job.increment_progress(db, failed_job, success=True, sample_id=s1)
            crud_auto_label_job.increment_progress(db, failed_job, success=False, sample_id=s2)
            crud_auto_label_job.increment_progress(db, failed_job, success=True, sample_id=s3)
            crud_auto_label_job.update_status(db, failed_job, AutoLabelStatus.COMPLETED.value)
            failed_job_id = failed_job.id

        # Cannot cancel a COMPLETED job -> 409
        bad_cancel = client.post(
            f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job/{failed_job_id}/cancel",
            headers=testuser_token_headers,
        )
        assert bad_cancel.status_code == 409

        scheduled = []

        def fake_schedule(job_id, tid, sample_ids, filter_by_labels, **kwargs):
            scheduled.append((job_id, sample_ids, kwargs))

        try:
            with patch.object(auto_label, "_schedule_batch_job", side_effect=fake_schedule):
                retry_resp = client.post(
                    f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job/{failed_job_id}/retry",
                    headers=testuser_token_headers,
                )
            assert retry_resp.status_code == 200
            retry_data = retry_resp.json()["data"]
            assert retry_data["id"] != failed_job_id
            assert retry_data["sample_count"] == 1
            assert scheduled[-1][1] == [s2]

            # Retrying an active job -> 409
            active_retry_id = retry_data["id"]
            r_active = client.post(
                f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job/{active_retry_id}/retry",
                headers=testuser_token_headers,
            )
            assert r_active.status_code == 409

            # Cancel active job (idempotent)
            c1 = client.post(
                f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job/{active_retry_id}/cancel",
                headers=testuser_token_headers,
            )
            assert c1.status_code == 200
            assert c1.json()["data"]["status"] == "CANCELLED"
            c2 = client.post(
                f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job/{active_retry_id}/cancel",
                headers=testuser_token_headers,
            )
            assert c2.status_code == 200
            assert c2.json()["data"]["status"] == "CANCELLED"

            # Retrying a CANCELLED job re-queues remaining unprocessed samples ([s2])
            with patch.object(auto_label, "_schedule_batch_job", side_effect=fake_schedule):
                retry_cancelled = client.post(
                    f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job/{active_retry_id}/retry",
                    headers=testuser_token_headers,
                )
            assert retry_cancelled.status_code == 200
            assert scheduled[-1][1] == [s2]
            cancel_again_id = retry_cancelled.json()["data"]["id"]
            client.post(
                f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job/{cancel_again_id}/cancel",
                headers=testuser_token_headers,
            )
        finally:
            with auto_label._TASK_JOB_LOCK:
                auto_label._ACTIVE_TASK_JOBS.pop(task_id, None)
                auto_label._CANCELLED_JOBS.clear()

        # Retrying a fully-successful COMPLETED job -> 400 CODE_56006
        with begin_transaction(db):
            ok_job = crud_auto_label_job.create(
                db, task_id=task_id, user_id=1, sample_count=1, filter_by_labels=True, sample_ids=[s1]
            )
            crud_auto_label_job.increment_progress(db, ok_job, success=True, sample_id=s1)
            crud_auto_label_job.update_status(db, ok_job, AutoLabelStatus.COMPLETED.value)
            ok_job_id = ok_job.id

        r_ok = client.post(
            f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job/{ok_job_id}/retry",
            headers=testuser_token_headers,
        )
        assert r_ok.status_code == 400
        assert r_ok.json()["err_code"] == ErrorCode.CODE_56006_AUTO_LABEL_NO_SAMPLES.value[0]

    def test_sync_batch_worker_stops_cleanly_on_cancellation(
        self,
        client: TestClient,
        testuser_token_headers: dict,
        db: Session,
        monkeypatch: pytest.MonkeyPatch,
    ):
        from labelu.tests.conftest import TestingSessionLocal

        task_id, s1 = _setup_image_task(client, testuser_token_headers)
        s2 = _add_image_sample(client, testuser_token_headers, task_id)
        s3 = _add_image_sample(client, testuser_token_headers, task_id)

        with begin_transaction(db):
            job = crud_auto_label_job.create(
                db, task_id=task_id, user_id=1, sample_count=3, filter_by_labels=True, sample_ids=[s1, s2, s3]
            )
            job_id = job.id

        processed = []

        def fake_process(session, task, task_config, sample_id, filter_by_labels, j, **kwargs):
            processed.append(sample_id)
            if sample_id == s1:
                # Cancel mid-run after sample 1 completes
                with auto_label._TASK_JOB_LOCK:
                    auto_label._CANCELLED_JOBS.add(job_id)
                with begin_transaction(session):
                    crud_auto_label_job.update_status(session, j, AutoLabelStatus.CANCELLED.value)

        monkeypatch.setattr("labelu.internal.common.db.SessionLocal", TestingSessionLocal)
        with patch.object(auto_label, "_process_single_sample", side_effect=fake_process):
            auto_label._run_batch_auto_label_sync(job_id, task_id, [s1, s2, s3], True)

        # Must have stopped after s1 without processing s2/s3 and kept CANCELLED status
        assert processed == [s1]
        resp = client.get(
            f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job/{job_id}",
            headers=testuser_token_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["data"]["status"] == "CANCELLED"
        assert resp.json()["data"]["processed_count"] == 1


class TestInteractiveAutoLabelEndpoint:
    def test_interactive_endpoint_url_resolution_and_ssrf_guard(self):
        assert (
            auto_label._resolve_interactive_endpoint("http://127.0.0.1:8009/")
            == "http://127.0.0.1:8009/predict/interactive"
        )
        assert (
            auto_label._resolve_interactive_endpoint("http://127.0.0.1:8009/predict")
            == "http://127.0.0.1:8009/predict/interactive"
        )
        assert (
            auto_label._resolve_interactive_endpoint("http://127.0.0.1:8009/api/predict/interactive")
            == "http://127.0.0.1:8009/api/predict/interactive"
        )

        for bad_url in (
            "http://169.254.169.254/latest/meta-data/",
            "http://100.100.100.200/",
            "http://metadata.google.internal/",
            "file:///etc/passwd",
            "ftp://example.com/model",
        ):
            with pytest.raises(LabelUException) as exc_info:
                auto_label._resolve_interactive_endpoint(bad_url)
            assert exc_info.value.status_code == 400
            assert exc_info.value.code == ErrorCode.CODE_56004_AUTO_LABEL_NOT_CONFIGURED.value[0]

        # DNS resolution returning cloud metadata IP must also be rejected
        with patch.object(
            auto_label.socket,
            "getaddrinfo",
            return_value=[(2, 1, 6, "", ("169.254.169.254", 0))],
        ):
            with pytest.raises(LabelUException) as exc_info:
                auto_label._resolve_interactive_endpoint("http://rebind.example.com/")
            assert exc_info.value.status_code == 400

    def test_interactive_sam_non_destructive_polygon_and_rect_and_epsilon_clamp(
        self,
        client: TestClient,
        testuser_token_headers: dict,
        monkeypatch: pytest.MonkeyPatch,
    ):
        task_id, sample_id = _setup_image_task(client, testuser_token_headers)
        monkeypatch.setattr(settings, "AI_AUTO_LABEL_ENABLED", True)
        monkeypatch.setattr(settings, "AI_MODEL_ENDPOINT", "http://127.0.0.1:8009/")

        # Seed existing sample annotation so we verify interactive call is non-destructive
        orig_data = {"result": '{"rectTool": {"toolName": "rectTool", "result": [{"id": "keep-me"}]}}'}
        patch_r = client.patch(
            f"{settings.API_V1_STR}/tasks/{task_id}/samples/{sample_id}",
            headers=testuser_token_headers,
            json={"data": orig_data, "state": "DONE"},
        )
        assert patch_r.status_code == 200

        captured = {}

        class _FakeResp:
            status_code = 200
            text = "{}"

            def raise_for_status(self):
                return None

            def json(self):
                return {
                    "model": "sam3",
                    "latency_ms": 18,
                    "results": [
                        {
                            "toolName": "polygonTool",
                            "label": "RoadArea",
                            "result": {
                                "type": "line",
                                "points": [
                                    {"x": 10, "y": 20},
                                    {"x": 60, "y": 20},
                                    {"x": 60, "y": 70},
                                    {"x": 10, "y": 70},
                                ],
                            },
                            "score": 0.96,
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
                captured["url"] = url
                captured["json"] = json
                return _FakeResp()

        with patch.object(auto_label.httpx, "AsyncClient", _FakeAsyncClient):
            resp = client.post(
                f"{settings.API_V1_STR}/tasks/{task_id}/samples/{sample_id}/auto_label/interactive",
                headers=testuser_token_headers,
                json={
                    "points": [{"x": 35, "y": 45, "label": 1}, {"x": 5, "y": 5, "label": 0}],
                    "box": {"x1": 10, "y1": 20, "x2": 60, "y2": 70},
                    "tool": "polygonTool",
                    "label": "RoadArea",
                    "epsilon": 0.25,  # clamped to 0.05
                },
            )
        assert resp.status_code == 200
        body = resp.json()["data"]
        assert captured["url"] == "http://127.0.0.1:8009/predict/interactive"
        assert captured["json"]["epsilon"] == 0.05
        assert len(captured["json"]["points"]) == 2
        assert captured["json"]["box"] == {"x1": 10.0, "y1": 20.0, "x2": 60.0, "y2": 70.0}
        assert body["model"] == "sam3"
        assert len(body["results"]) == 1
        assert body["results"][0]["toolName"] == "polygonTool"
        assert body["results"][0]["label"] == "RoadArea"
        assert body["results"][0]["score"] == 0.96
        assert len(body["results"][0]["result"]["points"]) == 4

        # Verify saved sample annotations & pre-annotations were NOT mutated
        sample_after = client.get(
            f"{settings.API_V1_STR}/tasks/{task_id}/samples/{sample_id}",
            headers=testuser_token_headers,
        )
        assert sample_after.status_code == 200
        assert sample_after.json()["data"]["state"] == "DONE"
        assert "keep-me" in sample_after.json()["data"]["data"]["result"]

        pre_anns = client.get(
            f"{settings.API_V1_STR}/tasks/{task_id}/pre_annotations",
            headers=testuser_token_headers,
            params={"page": 0, "size": 20},
        )
        assert pre_anns.status_code == 200
        assert len(pre_anns.json()["data"]) == 0

    def test_interactive_validation_and_501_and_502_error_handling(
        self,
        client: TestClient,
        testuser_token_headers: dict,
        monkeypatch: pytest.MonkeyPatch,
    ):
        task_id, sample_id = _setup_image_task(client, testuser_token_headers)
        monkeypatch.setattr(settings, "AI_AUTO_LABEL_ENABLED", True)
        monkeypatch.setattr(settings, "AI_MODEL_ENDPOINT", "http://127.0.0.1:8009/")

        # Missing both points and box -> 422
        r_empty = client.post(
            f"{settings.API_V1_STR}/tasks/{task_id}/samples/{sample_id}/auto_label/interactive",
            headers=testuser_token_headers,
            json={"points": [], "box": None},
        )
        assert r_empty.status_code == 422

        # Model server does not implement /predict/interactive (returns 404/501) -> clean 501
        class _UnsupportedClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def post(self, url, json=None):
                return MagicMock(status_code=404, text="Not Found")

        with patch.object(auto_label.httpx, "AsyncClient", _UnsupportedClient):
            r_501 = client.post(
                f"{settings.API_V1_STR}/tasks/{task_id}/samples/{sample_id}/auto_label/interactive",
                headers=testuser_token_headers,
                json={"points": [{"x": 10, "y": 10, "label": 1}]},
            )
        assert r_501.status_code == 501

        # Malformed geometry returned by model server -> 502 CODE_56005
        class _MalformedClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def post(self, url, json=None):
                resp = MagicMock(status_code=200, text="{}")
                resp.raise_for_status.return_value = None
                resp.json.return_value = {
                    "results": [{"toolName": "rectTool", "result": {"x": 10}}]  # missing y/width/height
                }
                return resp

        with patch.object(auto_label.httpx, "AsyncClient", _MalformedClient):
            r_502 = client.post(
                f"{settings.API_V1_STR}/tasks/{task_id}/samples/{sample_id}/auto_label/interactive",
                headers=testuser_token_headers,
                json={"points": [{"x": 10, "y": 10, "label": 1}], "tool": "rectTool"},
            )
        assert r_502.status_code == 502
        assert r_502.json()["err_code"] == ErrorCode.CODE_56005_AUTO_LABEL_INVALID_RESPONSE.value[0]

    def test_process_single_sample_respects_overwrite_flag(
        self,
        client: TestClient,
        testuser_token_headers: dict,
        db: Session,
        monkeypatch: pytest.MonkeyPatch,
    ):
        from labelu.internal.adapter.persistence import crud_task

        task_id, sample_id = _setup_image_task(client, testuser_token_headers)
        monkeypatch.setattr(settings, "AI_AUTO_LABEL_ENABLED", True)
        monkeypatch.setattr(settings, "AI_MODEL_ENDPOINT", "http://127.0.0.1:8009/")

        task = crud_task.get(db=db, task_id=task_id)
        with begin_transaction(db):
            job = crud_auto_label_job.create(
                db, task_id=task_id, user_id=1, sample_count=1, filter_by_labels=True
            )

        calls = []

        class _FakeSyncClient:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def post(self, url, json=None):
                calls.append(json)
                resp = MagicMock(status_code=200, text="{}")
                resp.raise_for_status.return_value = None
                resp.json.return_value = {
                    "model": "sam3",
                    "results": [
                        {
                            "toolName": "rectTool",
                            "label": "TrafficLight",
                            "result": {"x": 1, "y": 2, "width": 10, "height": 10},
                        }
                    ],
                }
                return resp

        with patch.object(auto_label.httpx, "Client", _FakeSyncClient):
            # 1st run (no existing AI pre-annotation): calls model
            auto_label._process_single_sample(
                db, task, IMAGE_CONFIG, sample_id, True, job, overwrite=False, box_threshold=0.4
            )
            assert len(calls) == 1
            assert calls[0]["box_threshold"] == 0.4

            # 2nd run with overwrite=False: skips model call because AI pre-annotation already exists
            auto_label._process_single_sample(
                db, task, IMAGE_CONFIG, sample_id, True, job, overwrite=False
            )
            assert len(calls) == 1

            # 3rd run with overwrite=True: calls model and replaces pre-annotation
            auto_label._process_single_sample(
                db, task, IMAGE_CONFIG, sample_id, True, job, overwrite=True, epsilon=0.02
            )
            assert len(calls) == 2
            assert calls[1]["epsilon"] == 0.02

    def test_alembic_migration_d4e5f6a7b8c9_upgrades_cleanly(self, tmp_path):
        import os
        from alembic import command
        from alembic.config import Config
        from sqlalchemy import create_engine, inspect, text

        db_file = tmp_path / "alembic_upgrade.sqlite"
        db_url = f"sqlite:///{db_file}"
        eng = create_engine(db_url)
        try:
            # Create the pre-Batch-3 auto_label_job schema matching revision c3d4e5f6a7b8
            with eng.begin() as conn:
                conn.execute(
                    text(
                        """
                        CREATE TABLE auto_label_job (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            task_id INTEGER,
                            created_by INTEGER,
                            status VARCHAR(32),
                            sample_count INTEGER,
                            processed_count INTEGER,
                            success_count INTEGER,
                            failed_count INTEGER,
                            filter_by_labels BOOLEAN,
                            error_message TEXT,
                            created_at DATETIME,
                            updated_at DATETIME
                        )
                        """
                    )
                )

            migrations_dir = os.path.join(
                os.path.dirname(auto_label.__file__), "..", "..", "..", "alembic_labelu"
            )
            cfg = Config(os.path.join(migrations_dir, "alembic.ini"))
            cfg.set_main_option("script_location", migrations_dir)
            cfg.set_main_option("sqlalchemy.url", db_url)

            command.stamp(cfg, "c3d4e5f6a7b8")
            command.upgrade(cfg, "head")

            cols = {c["name"] for c in inspect(eng).get_columns("auto_label_job")}
            assert {"overwrite", "sample_ids", "failed_sample_ids"}.issubset(cols)
        finally:
            eng.dispose()

    def test_interactive_end_to_end_against_live_mock_model_server(
        self,
        client: TestClient,
        testuser_token_headers: dict,
        monkeypatch: pytest.MonkeyPatch,
    ):
        import importlib.util
        import threading
        from pathlib import Path

        repo_root = Path(__file__).resolve().parents[5]
        spec = importlib.util.spec_from_file_location(
            "mock_model_server_e2e", repo_root / "scripts/mock_model_server.py"
        )
        assert spec and spec.loader
        mock_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mock_mod)

        task_id, sample_id = _setup_image_task(client, testuser_token_headers)
        server = mock_mod.create_server("127.0.0.1", 0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            monkeypatch.setattr(settings, "AI_AUTO_LABEL_ENABLED", True)
            monkeypatch.setattr(settings, "AI_MODEL_ENDPOINT", f"http://127.0.0.1:{port}/predict")

            # 1st click: polygonTool with fine epsilon -> richer contour
            r1 = client.post(
                f"{settings.API_V1_STR}/tasks/{task_id}/samples/{sample_id}/auto_label/interactive",
                headers=testuser_token_headers,
                json={
                    "points": [{"x": 150, "y": 280, "label": 1}],
                    "tool": "polygonTool",
                    "label": "RoadArea",
                    "epsilon": 0.002,
                },
            )
            assert r1.status_code == 200
            d1 = r1.json()["data"]
            assert d1["model"] == mock_mod.MOCK_MODEL_NAME
            assert len(d1["results"]) == 1
            assert d1["results"][0]["toolName"] == "polygonTool"
            assert d1["results"][0]["label"] == "RoadArea"
            assert len(d1["results"][0]["result"]["points"]) == 12

            # 2nd click with coarse epsilon -> fewer vertices + refinement with negative click
            r2 = client.post(
                f"{settings.API_V1_STR}/tasks/{task_id}/samples/{sample_id}/auto_label/interactive",
                headers=testuser_token_headers,
                json={
                    "points": [
                        {"x": 150, "y": 280, "label": 1},
                        {"x": 190, "y": 280, "label": 0},
                    ],
                    "tool": "polygonTool",
                    "label": "RoadArea",
                    "epsilon": 0.04,
                },
            )
            assert r2.status_code == 200
            assert len(r2.json()["data"]["results"][0]["result"]["points"]) == 4

            # Box prompt with rectTool
            r3 = client.post(
                f"{settings.API_V1_STR}/tasks/{task_id}/samples/{sample_id}/auto_label/interactive",
                headers=testuser_token_headers,
                json={
                    "box": {"x1": 40, "y1": 50, "x2": 140, "y2": 130},
                    "tool": "rectTool",
                    "label": "TrafficLight",
                },
            )
            assert r3.status_code == 200
            rect_res = r3.json()["data"]["results"][0]
            assert rect_res["toolName"] == "rectTool"
            assert rect_res["result"] == {"x": 40.0, "y": 50.0, "width": 100.0, "height": 80.0}
            assert rect_res["score"] > 0.9

            # Verify threshold filtering in build_mock_predictions
            filtered = mock_mod.build_mock_predictions(
                {
                    "image_url": "http://localhost:8000/street_scene_01.png",
                    "labels": [{"name": "car", "tool": "rectTool"}],
                    "constraints": {"allowed_tools": ["rectTool"]},
                    "box_threshold": 0.95,
                }
            )
            assert len(filtered["results"]) == 1
            assert filtered["results"][0]["score"] >= 0.95
        finally:
            server.shutdown()
            server.server_close()
