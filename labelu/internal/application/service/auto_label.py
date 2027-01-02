import asyncio
import json
import math
import threading
import time
import uuid
from typing import Any, Optional

import httpx
from fastapi import status
from loguru import logger
from sqlalchemy.orm import Session

from labelu.internal.application.service.access import assert_task_access
from labelu.internal.adapter.persistence import crud_pre_annotation, crud_sample, crud_task
from labelu.internal.adapter.persistence import crud_auto_label_job
from labelu.internal.application.command.auto_label import AutoLabelCommand, BatchAutoLabelCommand
from labelu.internal.application.response.auto_label import AutoLabelResponse, AutoLabelJobResponse
from labelu.internal.common.db import begin_transaction
from labelu.internal.common.error_code import ErrorCode, LabelUException
from labelu.internal.common.storage import get_model_read_url
from labelu.internal.common.config import settings
from labelu.internal.domain.models.auto_label_job import AutoLabelStatus
from labelu.internal.domain.models.pre_annotation import TaskPreAnnotation
from labelu.internal.domain.models.task import MediaType
from labelu.internal.domain.models.user import User


SUPPORTED_IMAGE_TOOLS = {"rectTool", "polygonTool", "pointTool", "lineTool"}

_TASK_JOB_LOCK = threading.Lock()
_ACTIVE_TASK_JOBS: dict[int, int] = {}


def _invalid_response(detail: str) -> LabelUException:
    return LabelUException(
        code=ErrorCode.CODE_56005_AUTO_LABEL_INVALID_RESPONSE,
        message=detail,
        status_code=status.HTTP_502_BAD_GATEWAY,
    )


def _as_finite_float(value: Any, field_name: str, tool_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _invalid_response(
            f"AI model returned invalid numeric field '{field_name}' for {tool_name}"
        )
    fval = float(value)
    if not math.isfinite(fval):
        raise _invalid_response(
            f"AI model returned non-finite field '{field_name}' for {tool_name}"
        )
    return fval


def _validate_points(raw_points: Any, tool_name: str) -> list[dict[str, float]]:
    if not isinstance(raw_points, list):
        raise _invalid_response(
            f"AI model returned non-list points payload for {tool_name}"
        )
    points: list[dict[str, float]] = []
    for pt in raw_points:
        if not isinstance(pt, dict) or "x" not in pt or "y" not in pt:
            raise _invalid_response(
                f"AI model returned malformed point entry for {tool_name}"
            )
        points.append(
            {
                "x": _as_finite_float(pt["x"], "points[].x", tool_name),
                "y": _as_finite_float(pt["y"], "points[].y", tool_name),
            }
        )
    return points


def _parse_task_config(raw_config: str | dict | None) -> dict[str, Any]:
    if not raw_config:
        return {}
    if isinstance(raw_config, dict):
        return raw_config
    try:
        return json.loads(raw_config)
    except json.JSONDecodeError:
        logger.warning("failed to parse task config: {}", raw_config)
        return {}


def _extract_tool_configs(task_config: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    labels: list[dict[str, Any]] = []
    config_by_tool: dict[str, Any] = {}
    for tool in task_config.get("tools", []) or []:
        tool_name = tool.get("tool")
        tool_config = tool.get("config", {}) or {}
        if tool_name not in SUPPORTED_IMAGE_TOOLS:
            continue
        attributes = tool_config.get("attributes", []) or []
        if not attributes:
            continue
        config_by_tool[tool_name] = tool_config
        for attr in attributes:
            labels.append(
                {
                    "name": attr.get("value") or attr.get("key"),
                    "display_name": attr.get("key"),
                    "color": attr.get("color"),
                    "tool": tool_name,
                }
            )
    return labels, config_by_tool


def _get_image_url(attachment) -> str:
    """Get a readable URL for the image, handling both local/global-S3 and external data source attachments."""
    if getattr(attachment, "data_source_id", None) and getattr(attachment, "data_source", None):
        from labelu.internal.application.service.datasource import get_presigned_url
        return get_presigned_url(attachment.data_source, attachment.path)
    return get_model_read_url(attachment.path)


def _build_model_payload(sample, task, task_config: dict[str, Any], cmd: AutoLabelCommand) -> dict[str, Any]:
    labels, config_by_tool = _extract_tool_configs(task_config)
    if not labels:
        raise LabelUException(
            code=ErrorCode.CODE_56002_AUTO_LABEL_NO_LABELS_CONFIGURED,
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    return {
        "request_id": str(uuid.uuid4()),
        "image_url": _get_image_url(sample.file),
        "task": {
            "id": task.id,
            "name": task.name,
        },
        "labels": labels,
        "constraints": {
            "allowed_tools": list(config_by_tool.keys()),
            "max_results_per_label": 100,
            "filter_by_labels": cmd.filter_by_labels,
        },
        "prompt": cmd.prompt,
    }


def _annotation_meta(data: str | dict | None) -> dict[str, Any]:
    if not data:
        return {}
    parsed = data if isinstance(data, dict) else json.loads(data)
    return parsed.get("meta", {}) or {}


def _is_ai_generated(pre_annotation: TaskPreAnnotation) -> bool:
    try:
        return _annotation_meta(pre_annotation.data).get("source_type") == "ai_generated"
    except Exception:
        return False


def _normalize_single_result(
    tool_name: str,
    item: dict[str, Any],
    order: int,
) -> Optional[dict[str, Any]]:
    if not isinstance(item, dict):
        raise _invalid_response(f"AI model returned non-object item for {tool_name}")

    result_payload = item.get("result", item)
    if not isinstance(result_payload, dict):
        raise _invalid_response(f"AI model returned non-object result payload for {tool_name}")

    attributes = item.get("attributes") or {}
    if not isinstance(attributes, dict):
        raise _invalid_response(f"AI model returned non-object attributes for {tool_name}")
    if item.get("score") is not None:
        attributes = {**attributes, "score": str(item["score"])}

    base = {
        "id": item.get("id") or str(uuid.uuid4()),
        "order": item.get("order", order),
        "label": item.get("label"),
        "visible": item.get("visible", True),
    }
    if attributes:
        base["attributes"] = attributes

    if tool_name == "rectTool":
        for req_key in ("x", "y", "width", "height"):
            if req_key not in result_payload:
                raise _invalid_response(
                    f"AI model response missing required '{req_key}' field for rectTool"
                )
        return {
            **base,
            "x": _as_finite_float(result_payload["x"], "x", tool_name),
            "y": _as_finite_float(result_payload["y"], "y", tool_name),
            "width": _as_finite_float(result_payload["width"], "width", tool_name),
            "height": _as_finite_float(result_payload["height"], "height", tool_name),
        }

    if tool_name == "polygonTool":
        raw_points = result_payload.get("points")
        if raw_points is None:
            raw_points = result_payload.get("pointList")
        if raw_points is None:
            return None
        points = _validate_points(raw_points, tool_name)
        if len(points) < 3:
            return None
        return {
            **base,
            "type": result_payload.get("type", "line"),
            "points": points,
        }

    if tool_name == "lineTool":
        raw_points = result_payload.get("points")
        if raw_points is None:
            raw_points = result_payload.get("pointList")
        if raw_points is None:
            return None
        points = _validate_points(raw_points, tool_name)
        if len(points) < 2:
            return None
        return {
            **base,
            "type": result_payload.get("type", "line"),
            "points": points,
        }

    if tool_name == "pointTool":
        for req_key in ("x", "y"):
            if req_key not in result_payload:
                raise _invalid_response(
                    f"AI model response missing required '{req_key}' field for pointTool"
                )
        return {
            **base,
            "x": _as_finite_float(result_payload["x"], "x", tool_name),
            "y": _as_finite_float(result_payload["y"], "y", tool_name),
        }

    raise _invalid_response(f"AI model returned an unsupported tool type: {tool_name}")


def _normalize_results(model_data: dict[str, Any], sample_name: str, task_config: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(model_data, dict):
        raise _invalid_response("AI model response must be a JSON object")

    results = model_data.get("results", [])
    flattened: list[tuple[str, dict[str, Any]]] = []
    if isinstance(results, dict):
        for tool_name, items in results.items():
            if items is None:
                continue
            if not isinstance(items, list):
                raise _invalid_response(f"AI model results for {tool_name} must be a list")
            for item in items:
                flattened.append((tool_name, item))
    elif isinstance(results, list):
        for item in results:
            if not isinstance(item, dict):
                raise _invalid_response("AI model results list entries must be objects")
            flattened.append((item.get("toolName"), item))
    else:
        raise _invalid_response("AI model 'results' field must be a list or object")

    grouped_annotations: dict[str, dict[str, Any]] = {}
    order = 0
    for tool_name, item in flattened:
        if tool_name not in SUPPORTED_IMAGE_TOOLS:
            continue
        normalized = _normalize_single_result(tool_name, item, order)
        if normalized is None:
            continue
        order += 1
        grouped_annotations.setdefault(tool_name, {"toolName": tool_name, "result": []})
        grouped_annotations[tool_name]["result"].append(normalized)

    _, config_by_tool = _extract_tool_configs(task_config)
    # Pre-annotation config format: { toolName: [{key, value, color}, ...] }
    pre_annotation_config = {
        tool_name: tool_cfg.get("attributes", [])
        for tool_name, tool_cfg in config_by_tool.items()
    }
    return {
        "sample_name": sample_name,
        "annotations": grouped_annotations,
        "config": pre_annotation_config,
        "meta": {
            "source_type": "ai_generated",
            "provider": settings.AI_PROVIDER,
            "model": model_data.get("model") or settings.AI_MODEL_NAME,
            "latency_ms": model_data.get("latency_ms"),
            "warning_message": model_data.get("warning_message"),
        },
    }


def _to_job_response(job) -> AutoLabelJobResponse:
    return AutoLabelJobResponse(
        id=job.id,
        task_id=job.task_id,
        status=job.status,
        sample_count=job.sample_count or 0,
        processed_count=job.processed_count or 0,
        success_count=job.success_count or 0,
        failed_count=job.failed_count or 0,
        error_message=job.error_message,
        created_at=job.created_at,
    )


async def create(
    db: Session,
    task_id: int,
    sample_id: int,
    cmd: AutoLabelCommand,
    current_user: User,
) -> AutoLabelResponse:
    if not settings.AI_AUTO_LABEL_ENABLED:
        raise LabelUException(
            code=ErrorCode.CODE_56000_AUTO_LABEL_DISABLED,
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    if not settings.AI_MODEL_ENDPOINT:
        logger.error("AI_MODEL_ENDPOINT is not configured")
        raise LabelUException(
            code=ErrorCode.CODE_56004_AUTO_LABEL_NOT_CONFIGURED,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    task = crud_task.get(db=db, task_id=task_id)
    if not task:
        raise LabelUException(
            code=ErrorCode.CODE_50002_TASK_NOT_FOUND,
            status_code=status.HTTP_404_NOT_FOUND,
        )

    assert_task_access(task, current_user)

    if task.media_type != MediaType.IMAGE.value:
        raise LabelUException(
            code=ErrorCode.CODE_56001_AUTO_LABEL_UNSUPPORTED_MEDIA,
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    sample = crud_sample.get(db=db, sample_id=sample_id)
    if not sample or sample.task_id != task_id or not sample.file:
        raise LabelUException(
            code=ErrorCode.CODE_55001_SAMPLE_NOT_FOUND,
            status_code=status.HTTP_404_NOT_FOUND,
        )

    existing_pre_annotations, _ = crud_pre_annotation.list_by(
        db=db,
        task_id=task_id,
        sample_name=sample.file.filename,
        page=0,
        size=100,
    )
    existing_ai_annotations = [item for item in existing_pre_annotations if _is_ai_generated(item)]
    if existing_ai_annotations and not cmd.overwrite:
        latest_pre_annotation = existing_ai_annotations[-1]
        meta = _annotation_meta(latest_pre_annotation.data)
        return AutoLabelResponse(
            status="COMPLETED",
            task_id=task_id,
            sample_id=sample_id,
            media_type=task.media_type,
            provider=meta.get("provider") or settings.AI_PROVIDER,
            model=meta.get("model") or settings.AI_MODEL_NAME,
            latency_ms=meta.get("latency_ms"),
            pre_annotation_id=latest_pre_annotation.id,
            warning_message=meta.get("warning_message"),
        )

    model_payload = _build_model_payload(sample, task, _parse_task_config(task.config), cmd)
    start = time.perf_counter()
    response = None
    try:
        async with httpx.AsyncClient(timeout=settings.AI_MODEL_TIMEOUT_SECONDS) as client:
            response = await client.post(settings.AI_MODEL_ENDPOINT, json=model_payload)
            if response.status_code >= 400:
                logger.error(
                    "model service returned {}: {}",
                    response.status_code,
                    response.text,
                )
            response.raise_for_status()
            model_data = response.json()
    except Exception as exc:
        logger.opt(exception=exc).error("auto label model request failed")
        detail = response.text if response is not None and hasattr(response, "text") else str(exc)
        raise LabelUException(
            code=ErrorCode.CODE_56003_AUTO_LABEL_MODEL_ERROR,
            message=detail,
            status_code=status.HTTP_502_BAD_GATEWAY,
        )

    normalized_payload = _normalize_results(
        model_data=model_data,
        sample_name=sample.file.filename,
        task_config=_parse_task_config(task.config),
    )
    normalized_payload["meta"]["latency_ms"] = int((time.perf_counter() - start) * 1000)

    with begin_transaction(db):
        if existing_ai_annotations:
            crud_pre_annotation.delete(
                db=db,
                pre_annotation_ids=[item.id for item in existing_ai_annotations],
            )

        pre_annotations = crud_pre_annotation.batch(
            db=db,
            pre_annotations=[
                TaskPreAnnotation(
                    task_id=task_id,
                    file_id=None,
                    sample_name=sample.file.filename,
                    data=json.dumps(normalized_payload, ensure_ascii=False),
                    created_by=current_user.id,
                    updated_by=current_user.id,
                )
            ],
        )

    created_pre_annotation = pre_annotations[0]
    meta = normalized_payload.get("meta", {})
    return AutoLabelResponse(
        status="COMPLETED",
        task_id=task_id,
        sample_id=sample_id,
        media_type=task.media_type,
        provider=meta.get("provider") or settings.AI_PROVIDER,
        model=meta.get("model") or settings.AI_MODEL_NAME,
        latency_ms=meta.get("latency_ms"),
        pre_annotation_id=created_pre_annotation.id,
        warning_message=meta.get("warning_message"),
    )


# ── Batch auto-label ──────────────────────────────────────────────────────────


def _schedule_batch_job(
    job_id: int,
    task_id: int,
    sample_ids: list[int],
    filter_by_labels: bool,
) -> None:
    asyncio.get_running_loop().run_in_executor(
        None, _run_batch_auto_label_sync, job_id, task_id, sample_ids, filter_by_labels
    )


async def create_batch_job(
    db: Session,
    task_id: int,
    cmd: BatchAutoLabelCommand,
    current_user: User,
) -> AutoLabelJobResponse:
    if not settings.AI_AUTO_LABEL_ENABLED:
        raise LabelUException(
            code=ErrorCode.CODE_56000_AUTO_LABEL_DISABLED,
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    if not settings.AI_MODEL_ENDPOINT:
        raise LabelUException(
            code=ErrorCode.CODE_56004_AUTO_LABEL_NOT_CONFIGURED,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    task = crud_task.get(db=db, task_id=task_id)
    if not task:
        raise LabelUException(
            code=ErrorCode.CODE_50002_TASK_NOT_FOUND,
            status_code=status.HTTP_404_NOT_FOUND,
        )

    assert_task_access(task, current_user)

    if task.media_type != MediaType.IMAGE.value:
        raise LabelUException(
            code=ErrorCode.CODE_56001_AUTO_LABEL_UNSUPPORTED_MEDIA,
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    task_config = _parse_task_config(task.config)
    labels, _ = _extract_tool_configs(task_config)
    if not labels:
        raise LabelUException(
            code=ErrorCode.CODE_56002_AUTO_LABEL_NO_LABELS_CONFIGURED,
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    # Get all NEW state samples
    new_samples = crud_sample.list_new_samples(db=db, task_id=task_id)
    if not new_samples:
        raise LabelUException(
            code=ErrorCode.CODE_56006_AUTO_LABEL_NO_SAMPLES,
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    sample_ids = [s.id for s in new_samples]

    with _TASK_JOB_LOCK:
        active_job_id = _ACTIVE_TASK_JOBS.get(task_id)
        if active_job_id is not None:
            raise LabelUException(
                code=ErrorCode.CODE_56003_AUTO_LABEL_MODEL_ERROR,
                message=f"An auto-label batch job (id={active_job_id}) is already running for this task",
                status_code=status.HTTP_409_CONFLICT,
            )

        existing_active = crud_auto_label_job.get_active_by_task(db=db, task_id=task_id)
        if existing_active is not None:
            raise LabelUException(
                code=ErrorCode.CODE_56003_AUTO_LABEL_MODEL_ERROR,
                message=f"An auto-label batch job (id={existing_active.id}) is already running for this task",
                status_code=status.HTTP_409_CONFLICT,
            )

        with begin_transaction(db):
            job = crud_auto_label_job.create(
                db=db,
                task_id=task_id,
                user_id=current_user.id,
                sample_count=len(sample_ids),
                filter_by_labels=cmd.filter_by_labels,
            )
            job_id = job.id
            created_at = job.created_at
        _ACTIVE_TASK_JOBS[task_id] = job_id

    try:
        _schedule_batch_job(job_id, task_id, sample_ids, cmd.filter_by_labels)
    except Exception as exc:
        with _TASK_JOB_LOCK:
            if _ACTIVE_TASK_JOBS.get(task_id) == job_id:
                _ACTIVE_TASK_JOBS.pop(task_id, None)
        try:
            with begin_transaction(db):
                crud_auto_label_job.update_status(
                    db, job, AutoLabelStatus.FAILED.value, error_message=str(exc)
                )
        except Exception:
            logger.error("Failed to mark auto-label job {} as FAILED after schedule error", job_id)
        raise

    return AutoLabelJobResponse(
        id=job_id,
        task_id=task_id,
        status=AutoLabelStatus.PENDING.value,
        sample_count=len(sample_ids),
        processed_count=0,
        success_count=0,
        failed_count=0,
        created_at=created_at,
    )


def get_task_batch_job(
    db: Session, task_id: int, current_user: User
) -> Optional[AutoLabelJobResponse]:
    """Return the active batch auto-label job for a task, or the most recent job if none is active."""
    task = crud_task.get(db=db, task_id=task_id)
    if not task:
        raise LabelUException(
            code=ErrorCode.CODE_50002_TASK_NOT_FOUND,
            status_code=status.HTTP_404_NOT_FOUND,
        )
    assert_task_access(task, current_user)

    job = crud_auto_label_job.get_active_by_task(db=db, task_id=task_id)
    if job is None:
        job = crud_auto_label_job.get_latest_by_task(db=db, task_id=task_id)
    if job is None:
        return None
    return _to_job_response(job)


def get_batch_job(
    db: Session, task_id: int, job_id: int, current_user: User
) -> AutoLabelJobResponse:
    task = crud_task.get(db=db, task_id=task_id)
    if not task:
        raise LabelUException(
            code=ErrorCode.CODE_50002_TASK_NOT_FOUND,
            status_code=status.HTTP_404_NOT_FOUND,
        )
    assert_task_access(task, current_user)

    job = crud_auto_label_job.get(db=db, job_id=job_id)
    if not job or job.task_id != task_id:
        raise LabelUException(
            code=ErrorCode.CODE_50002_TASK_NOT_FOUND,
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return _to_job_response(job)


def _run_batch_auto_label_sync(job_id: int, task_id: int, sample_ids: list[int], filter_by_labels: bool):
    """Run batch auto-label in a thread. Processes samples sequentially."""
    from labelu.internal.common.db import SessionLocal

    db = SessionLocal()
    try:
        job = crud_auto_label_job.get(db=db, job_id=job_id)
        if not job:
            return
        with begin_transaction(db):
            crud_auto_label_job.update_status(db, job, AutoLabelStatus.PROCESSING.value)

        task = crud_task.get(db=db, task_id=task_id)
        if not task:
            raise ValueError(f"Task {task_id} not found")
        task_config = _parse_task_config(task.config)

        for sample_id in sample_ids:
            try:
                _process_single_sample(db, task, task_config, sample_id, filter_by_labels, job)
                with begin_transaction(db):
                    crud_auto_label_job.increment_progress(db, job, success=True)
            except Exception as exc:
                logger.error("Batch auto-label failed for sample {}: {}", sample_id, str(exc))
                with begin_transaction(db):
                    crud_auto_label_job.increment_progress(db, job, success=False)

        with begin_transaction(db):
            crud_auto_label_job.update_status(db, job, AutoLabelStatus.COMPLETED.value)
    except Exception as e:
        logger.error("Batch auto-label job {} failed: {}", job_id, str(e))
        try:
            job = crud_auto_label_job.get(db=db, job_id=job_id)
            with begin_transaction(db):
                crud_auto_label_job.update_status(
                    db, job, AutoLabelStatus.FAILED.value,
                    error_message=str(e),
                )
        except Exception:
            logger.error("Failed to update auto-label job status for job {}", job_id)
    finally:
        with _TASK_JOB_LOCK:
            if _ACTIVE_TASK_JOBS.get(task_id) == job_id:
                _ACTIVE_TASK_JOBS.pop(task_id, None)
        db.close()


def _process_single_sample(
    db: Session,
    task,
    task_config: dict[str, Any],
    sample_id: int,
    filter_by_labels: bool,
    job,
):
    """Process a single sample: call model, normalize results, save pre-annotation."""
    sample = crud_sample.get(db=db, sample_id=sample_id)
    if not sample or not sample.file:
        raise ValueError(f"Sample {sample_id} not found or has no file")

    # Build payload
    labels, config_by_tool = _extract_tool_configs(task_config)
    payload = {
        "request_id": str(uuid.uuid4()),
        "image_url": _get_image_url(sample.file),
        "task": {"id": task.id, "name": task.name},
        "labels": labels,
        "constraints": {
            "allowed_tools": list(config_by_tool.keys()),
            "max_results_per_label": 100,
            "filter_by_labels": filter_by_labels,
        },
        "prompt": None,
    }

    # Synchronous HTTP call (we're in a thread)
    with httpx.Client(timeout=settings.AI_MODEL_TIMEOUT_SECONDS) as client:
        response = client.post(settings.AI_MODEL_ENDPOINT, json=payload)
        if response.status_code >= 400:
            logger.error("model service returned {}: {}", response.status_code, response.text)
        response.raise_for_status()
        model_data = response.json()

    normalized_payload = _normalize_results(
        model_data=model_data,
        sample_name=sample.file.filename,
        task_config=task_config,
    )

    # Delete existing AI-generated pre-annotations for this sample
    existing_pre_annotations, _ = crud_pre_annotation.list_by(
        db=db, task_id=task.id, sample_name=sample.file.filename, page=0, size=100,
    )
    existing_ai = [item for item in existing_pre_annotations if _is_ai_generated(item)]

    with begin_transaction(db):
        if existing_ai:
            crud_pre_annotation.delete(db=db, pre_annotation_ids=[item.id for item in existing_ai])

        crud_pre_annotation.batch(
            db=db,
            pre_annotations=[
                TaskPreAnnotation(
                    task_id=task.id,
                    file_id=None,
                    sample_name=sample.file.filename,
                    data=json.dumps(normalized_payload, ensure_ascii=False),
                    created_by=job.created_by,
                    updated_by=job.created_by,
                )
            ],
        )
