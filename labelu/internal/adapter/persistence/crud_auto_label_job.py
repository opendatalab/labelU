import json
from typing import Optional

from sqlalchemy.orm import Session

from labelu.internal.domain.models.auto_label_job import AutoLabelJob, AutoLabelStatus


ACTIVE_STATUSES = (AutoLabelStatus.PENDING.value, AutoLabelStatus.PROCESSING.value, "RUNNING")


def parse_id_list(raw: Optional[str]) -> list[int]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [int(x) for x in parsed if isinstance(x, (int, str)) and str(x).isdigit()]
    except (ValueError, TypeError):
        return []
    return []


def dump_id_list(ids: Optional[list[int]]) -> Optional[str]:
    if ids is None:
        return None
    return json.dumps([int(x) for x in ids])


def create(
    db: Session,
    task_id: int,
    user_id: int,
    sample_count: int,
    filter_by_labels: bool,
    overwrite: bool = False,
    sample_ids: Optional[list[int]] = None,
) -> AutoLabelJob:
    job = AutoLabelJob(
        task_id=task_id,
        created_by=user_id,
        sample_count=sample_count,
        filter_by_labels=filter_by_labels,
        overwrite=overwrite,
        sample_ids=dump_id_list(sample_ids),
        failed_sample_ids=dump_id_list([]),
    )
    db.add(job)
    db.flush()
    db.refresh(job)
    return job


def get(db: Session, job_id: int) -> Optional[AutoLabelJob]:
    return db.query(AutoLabelJob).filter(AutoLabelJob.id == job_id).first()


def get_active_by_task(db: Session, task_id: int) -> Optional[AutoLabelJob]:
    return (
        db.query(AutoLabelJob)
        .filter(
            AutoLabelJob.task_id == task_id,
            AutoLabelJob.status.in_(ACTIVE_STATUSES),
        )
        .order_by(AutoLabelJob.id.desc())
        .first()
    )


def get_latest_by_task(db: Session, task_id: int) -> Optional[AutoLabelJob]:
    return (
        db.query(AutoLabelJob)
        .filter(AutoLabelJob.task_id == task_id)
        .order_by(AutoLabelJob.id.desc())
        .first()
    )


def update_status(db: Session, job: AutoLabelJob, status: str, **kwargs) -> AutoLabelJob:
    job.status = status
    for k, v in kwargs.items():
        setattr(job, k, v)
    db.flush()
    db.refresh(job)
    return job


def increment_progress(
    db: Session,
    job: AutoLabelJob,
    success: bool,
    sample_id: Optional[int] = None,
) -> AutoLabelJob:
    job.processed_count = (job.processed_count or 0) + 1
    if success:
        job.success_count = (job.success_count or 0) + 1
    else:
        job.failed_count = (job.failed_count or 0) + 1
        if sample_id is not None:
            failed = parse_id_list(job.failed_sample_ids)
            if sample_id not in failed:
                failed.append(int(sample_id))
                job.failed_sample_ids = dump_id_list(failed)
    db.flush()
    db.refresh(job)
    return job
