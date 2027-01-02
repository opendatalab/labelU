# -*- coding: utf-8 -*-
"""Text annotation sample service (media_type=TEXT).

Imports text corpus files (.txt/.jsonl/.json/.xlsx) as task samples:
one sample per row, each backed by a generated .txt attachment, with
optional pre-annotations carried by row-level `tags`/`texts` fields.

Result protocol (stored in task_sample.data.result, stringified JSON):
    tagTool:  {"toolName": "tagTool",  "result": [{"id", "type": "tag",  "value": {attr: [v..]}}]}
    textTool: {"toolName": "textTool", "result": [{"id", "type": "text", "value": {attr: v}}]}
"""
import json
import re
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from fastapi import status
from sqlalchemy.orm import Session

from labelu.internal.common.config import settings
from labelu.internal.common.db import begin_transaction
from labelu.internal.common.error_code import ErrorCode, LabelUException
from labelu.internal.common.storage import (
    build_attachment_api_path,
    get_storage_backend,
)
from labelu.internal.adapter.persistence import crud_task
from labelu.internal.application.service.access import assert_task_access
from labelu.internal.domain.models.attachment import TaskAttachment
from labelu.internal.domain.models.pre_annotation import TaskPreAnnotation
from labelu.internal.domain.models.task import MediaType, Task, TaskStatus
from labelu.internal.domain.models.sample import TaskSample
from labelu.internal.domain.models.user import User

TAG_TOOL = "tagTool"
TEXT_TOOL = "textTool"
DEFAULT_TAG_ATTR = "label"

TEXT_DATASET_EXTS = {".txt", ".jsonl", ".json", ".xlsx"}
_XLSX_HEADER_CELLS = {"text", "query", "label", "content", "sentence"}

# Multi-turn dialogue convention: turn{i}Query / turn{i}SoftGt / turn{i}Tools
TURN_ATTR_PATTERN = re.compile(r"^turn(\d+)(Query|SoftGt|Tools)$")


def build_tag_attr(
    key: str, value: str, multi: bool = False, options: Optional[list] = None
) -> Dict[str, Any]:
    return {"key": key, "value": value, "multi": multi, "options": options or []}


def build_text_attr(key: str, value: str) -> Dict[str, str]:
    return {"key": key, "value": value}


def _row_to_annotation(row: Dict[str, Any]) -> Dict[str, Any]:
    """Row-level tags/texts -> LabelU global-tool annotation structure."""
    tag_value: Dict[str, List[str]] = {}
    for attr, values in (row.get("tags") or {}).items():
        vals = [str(v).strip() for v in (values or []) if str(v).strip()]
        if vals:
            tag_value[str(attr)] = vals
    # legacy: single "label"/"labels" field falls into the default tag attr
    legacy_labels = [
        str(v).strip() for v in (row.get("labels") or []) if str(v).strip()
    ]
    if legacy_labels and DEFAULT_TAG_ATTR not in tag_value:
        tag_value[DEFAULT_TAG_ATTR] = legacy_labels

    text_value: Dict[str, str] = {}
    for attr, value in (row.get("texts") or {}).items():
        val = str(value or "").strip()
        if val:
            text_value[str(attr)] = val

    result: Dict[str, Any] = {}
    if tag_value:
        result[TAG_TOOL] = {
            "toolName": TAG_TOOL,
            "result": [{"id": uuid.uuid4().hex[:8], "type": "tag", "value": tag_value}],
        }
    if text_value:
        result[TEXT_TOOL] = {
            "toolName": TEXT_TOOL,
            "result": [
                {"id": uuid.uuid4().hex[:8], "type": "text", "value": text_value}
            ],
        }
    return result


def _sanitize_filename(filename: str) -> str:
    sanitized = re.sub(r"%", "_pct_", filename)
    return re.sub(r'[\\/*?:"<>|#]', "_", sanitized)


def _create_text_attachment(
    db: Session, task_id: int, filename: str, content: str, user_id: int
) -> TaskAttachment:
    """Persist text content as an attachment via the configured storage backend."""
    sanitized = _sanitize_filename(filename)
    key = f"{settings.UPLOAD_DIR}/{task_id}/text/{sanitized}"

    storage = get_storage_backend()
    if storage.exists(key):
        raise LabelUException(
            code=ErrorCode.CODE_51002_TASK_ATTACHMENT_ALREADY_EXISTS,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    storage.save_bytes(
        content.encode("utf-8"), key, content_type="text/plain; charset=utf-8"
    )

    attachment = TaskAttachment(
        path=key,
        url=build_attachment_api_path(key),
        filename=sanitized,
        task_id=task_id,
        created_by=user_id,
        updated_by=user_id,
    )
    db.add(attachment)
    db.flush()
    db.refresh(attachment)
    return attachment


def _text_obj_to_row(obj: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(obj, dict):
        return None
    value = str(obj.get("text") or obj.get("query") or "").strip()
    if not value:
        return None
    row: Dict[str, Any] = {"text": value}
    if isinstance(obj.get("tags"), dict):
        row["tags"] = obj["tags"]
    if isinstance(obj.get("texts"), dict):
        row["texts"] = obj["texts"]
    label = obj.get("label") or obj.get("case_level")
    if label:
        row["labels"] = [str(label)]
    return row


def parse_text_dataset(filename: str, content: bytes) -> List[Dict[str, Any]]:
    """Parse a text corpus file into rows.

    jsonl/json row format:
        {"text": "...", "label": "P0"}
        {"text": "...", "tags": {"scene": ["售后"]}, "texts": {"response": "..."}}
    xlsx: first column text, optional second column label.
    """
    suffix = Path(filename or "").suffix.lower()
    rows: List[Dict[str, Any]] = []
    if suffix == ".txt":
        text = content.decode("utf-8-sig", errors="ignore")
        for line in text.splitlines():
            if line.strip():
                rows.append({"text": line.strip()})
    elif suffix == ".jsonl":
        text = content.decode("utf-8-sig", errors="ignore")
        for lineno, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"jsonl line {lineno} parse failed: {exc}")
            row = _text_obj_to_row(obj)
            if row:
                rows.append(row)
    elif suffix == ".json":
        text = content.decode("utf-8-sig", errors="ignore")
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"json parse failed: {exc}")
        objs = payload if isinstance(payload, list) else [payload]
        for obj in objs:
            row = _text_obj_to_row(obj)
            if row:
                rows.append(row)
    elif suffix == ".xlsx":
        import openpyxl
        from io import BytesIO

        wb = openpyxl.load_workbook(BytesIO(content), read_only=True, data_only=True)
        ws = wb.active
        for ridx, r in enumerate(ws.iter_rows(values_only=True)):
            if ridx == 0 and any(
                str(c).strip().lower() in _XLSX_HEADER_CELLS for c in r if c is not None
            ):
                continue
            value = str(r[0]).strip() if r and r[0] is not None else ""
            if not value:
                continue
            label = str(r[1]).strip() if len(r) > 1 and r[1] is not None else ""
            rows.append({"text": value, "labels": [label] if label else []})
        wb.close()
    else:
        raise ValueError("only .txt / .jsonl / .json / .xlsx are supported")
    if not rows:
        raise ValueError("no importable text rows in the dataset file")
    return rows


def create_text_samples(
    db: Session,
    task_id: int,
    rows: List[Dict[str, Any]],
    current_user: User,
    attachment_id: Optional[int] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> List[int]:
    """Bulk-create text samples: one .txt attachment + one sample per row.

    Rows carrying tags/texts also produce a pre-annotation (plus a same-name
    .json review attachment). Filenames are deterministic per source dataset
    attachment so re-import is detectable and idempotent.
    """
    with begin_transaction(db):
        task = crud_task.get(db=db, task_id=task_id, lock=True)
        if not task:
            raise LabelUException(
                code=ErrorCode.CODE_50002_TASK_NOT_FOUND,
                status_code=status.HTTP_404_NOT_FOUND,
            )
        assert_task_access(task, current_user)
        if task.media_type != MediaType.TEXT.value:
            raise LabelUException(
                code=ErrorCode.CODE_50000_TASK_ERROR,
                status_code=status.HTTP_400_BAD_REQUEST,
                message="task media_type is not TEXT",
            )
        base_inner_id = task.last_sample_inner_id or 0

    rows = [r for r in rows if (r or {}).get("text", "").strip()]
    if not rows:
        raise ValueError("no importable text rows")

    prefix = f"t{attachment_id:08d}-" if attachment_id else f"m{uuid.uuid4().hex[:8]}-"
    # idempotency: same dataset attachment imported twice -> refuse early
    if attachment_id:
        existing = (
            db.query(TaskAttachment)
            .filter(
                TaskAttachment.task_id == task_id,
                TaskAttachment.deleted_at.is_(None),
                TaskAttachment.filename.like(f"{prefix}%"),
            )
            .count()
        )
        if existing:
            raise LabelUException(
                code=ErrorCode.CODE_51002_TASK_ATTACHMENT_ALREADY_EXISTS,
                status_code=status.HTTP_400_BAD_REQUEST,
                message="this dataset file has already been imported",
            )

    sample_ids: List[int] = []
    total = len(rows)
    chunk_size = 500
    for chunk_start in range(0, total, chunk_size):
        chunk = rows[chunk_start : chunk_start + chunk_size]
        with begin_transaction(db):
            for offset_in_chunk, row in enumerate(chunk):
                seq = base_inner_id + chunk_start + offset_in_chunk + 1
                filename = f"{prefix}{seq:06d}.txt"
                attachment = _create_text_attachment(
                    db, task_id, filename, row["text"].strip(), current_user.id
                )
                annotation = _row_to_annotation(row)
                json_attachment_id: Optional[int] = None
                if annotation:
                    review_doc = {
                        "sample_name": attachment.filename,
                        "text": row["text"].strip(),
                        "annotations": annotation,
                    }
                    json_attachment_id = _create_text_attachment(
                        db,
                        task_id,
                        f"{Path(filename).stem}.json",
                        json.dumps(review_doc, ensure_ascii=False, indent=2),
                        current_user.id,
                    ).id
                sample = TaskSample(
                    inner_id=seq,
                    task_id=task_id,
                    file_id=attachment.id,
                    created_by=current_user.id,
                    updated_by=current_user.id,
                    data=json.dumps({"result": "{}"}, ensure_ascii=False),
                )
                db.add(sample)
                db.flush()
                sample_ids.append(sample.id)
                if annotation:
                    db.add(
                        TaskPreAnnotation(
                            task_id=task_id,
                            sample_name=attachment.filename,
                            file_id=json_attachment_id,
                            created_by=current_user.id,
                            updated_by=current_user.id,
                            data=json.dumps(
                                {"annotations": annotation}, ensure_ascii=False
                            ),
                        )
                    )
                if progress_cb is not None:
                    progress_cb(chunk_start + offset_in_chunk + 1, total)

    with begin_transaction(db):
        task = crud_task.get(db=db, task_id=task_id, lock=True)
        crud_task.update(
            db=db,
            db_obj=task,
            obj_in={
                Task.last_sample_inner_id.key: base_inner_id + total,
                **(
                    {Task.status.key: TaskStatus.IMPORTED}
                    if task.status == TaskStatus.DRAFT.value
                    else {}
                ),
            },
        )
    return sample_ids


def import_text_dataset(
    db: Session, task_id: int, attachment_id: int, current_user: User
) -> Dict[str, Any]:
    """Import samples from an already-uploaded dataset attachment."""
    with begin_transaction(db):
        task = crud_task.get(db=db, task_id=task_id)
        if not task:
            raise LabelUException(
                code=ErrorCode.CODE_50002_TASK_NOT_FOUND,
                status_code=status.HTTP_404_NOT_FOUND,
            )
        assert_task_access(task, current_user)
        if task.media_type != MediaType.TEXT.value:
            raise LabelUException(
                code=ErrorCode.CODE_50000_TASK_ERROR,
                status_code=status.HTTP_400_BAD_REQUEST,
                message="task media_type is not TEXT",
            )

    attachment = (
        db.query(TaskAttachment)
        .filter(
            TaskAttachment.id == attachment_id,
            TaskAttachment.task_id == task_id,
            TaskAttachment.deleted_at.is_(None),
        )
        .first()
    )
    if not attachment:
        raise LabelUException(
            code=ErrorCode.CODE_51001_TASK_ATTACHMENT_NOT_FOUND,
            status_code=status.HTTP_404_NOT_FOUND,
        )
    suffix = Path(attachment.filename or "").suffix.lower()
    if suffix not in TEXT_DATASET_EXTS:
        raise LabelUException(
            code=ErrorCode.CODE_50000_TASK_ERROR,
            status_code=status.HTTP_400_BAD_REQUEST,
            message="only .txt / .jsonl / .json / .xlsx are supported",
        )

    storage = get_storage_backend()
    try:
        content = storage.read_bytes(attachment.path)
    except FileNotFoundError:
        raise LabelUException(
            code=ErrorCode.CODE_51001_TASK_ATTACHMENT_NOT_FOUND,
            status_code=status.HTTP_404_NOT_FOUND,
        )

    rows = parse_text_dataset(attachment.filename or "", content)
    ids = create_text_samples(
        db, task_id, rows, current_user, attachment_id=attachment_id
    )
    return {"imported": len(ids), "ids": ids}
