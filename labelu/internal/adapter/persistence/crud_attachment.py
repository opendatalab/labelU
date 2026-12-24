from datetime import datetime
from typing import List, Optional, Tuple

from sqlalchemy.orm import Session

from labelu.internal.domain.models.attachment import TaskAttachment

def list_by(
    db: Session,
    size: int,
    ids: List[int] | None = [],
    task_id: Optional[int] = None,
    owner_id: Optional[int] = None,
    after: Optional[int] = None,
    before: Optional[int] = None,
    page: Optional[int] = None,
    sorting: Optional[str] = None,
) -> Tuple[List[TaskAttachment], int]:
# query filter
    query_filter = [TaskAttachment.deleted_at == None, TaskAttachment.id.in_(ids)]
    if owner_id:
        query_filter.append(TaskAttachment.created_by == owner_id)
        
    if before:
        query_filter.append(TaskAttachment.id < before)
    if after:
        query_filter.append(TaskAttachment.id > after)
    if task_id:
        query_filter.append(TaskAttachment.task_id == task_id)
        
    query = db.query(TaskAttachment).filter(*query_filter)

    # default order by id, before need select last items
    if before:
        query = query.order_by(TaskAttachment.id.desc())
    else:
        query = query.order_by(TaskAttachment.id.asc())
        
    count = query.count()
    
    results = (
        query.offset(offset=page * size if page else 0)
        .limit(limit=size)
        .all()
    )
    
    if sorting:
        field, order = sorting.split(":")
        if order == "desc":
            results = sorted(results, key=lambda x: getattr(x, field), reverse=True)
        else:
            results = sorted(results, key=lambda x: getattr(x, field))
    
    if before:
        results.reverse()
        
    return results, count

def create(db: Session, attachment: TaskAttachment) -> TaskAttachment:
    db.add(attachment)
    db.flush()
    db.refresh(attachment)
    return attachment


def get(db: Session, attachment_id: int, task_id: Optional[int] = None) -> TaskAttachment:
    query = db.query(TaskAttachment).filter(
        TaskAttachment.id == attachment_id, TaskAttachment.deleted_at == None
    )
    if task_id is not None:
        query = query.filter(TaskAttachment.task_id == task_id)
    return query.first()


def get_by_path(db: Session, path: str) -> Optional[TaskAttachment]:
    return (
        db.query(TaskAttachment)
        .filter(TaskAttachment.path == path, TaskAttachment.deleted_at == None)
        .first()
    )


_SQL_IN_CHUNK_SIZE = 500


def get_by_ids(
    db: Session, attachment_ids: List[int], task_id: Optional[int] = None
) -> List[TaskAttachment]:
    unique_ids = list(dict.fromkeys(attachment_ids))
    if not unique_ids:
        return []
    results: List[TaskAttachment] = []
    for start in range(0, len(unique_ids), _SQL_IN_CHUNK_SIZE):
        chunk = unique_ids[start : start + _SQL_IN_CHUNK_SIZE]
        query = db.query(TaskAttachment).filter(
            TaskAttachment.id.in_(chunk), TaskAttachment.deleted_at == None
        )
        if task_id is not None:
            query = query.filter(TaskAttachment.task_id == task_id)
        results.extend(query.all())
    return results


def delete(
    db: Session, attachment_ids: List[int], task_id: Optional[int] = None
) -> None:
    unique_ids = list(dict.fromkeys(attachment_ids))
    if not unique_ids:
        return
    now = datetime.now()
    for start in range(0, len(unique_ids), _SQL_IN_CHUNK_SIZE):
        chunk = unique_ids[start : start + _SQL_IN_CHUNK_SIZE]
        query = db.query(TaskAttachment).filter(TaskAttachment.id.in_(chunk))
        if task_id is not None:
            query = query.filter(TaskAttachment.task_id == task_id)
        query.update({TaskAttachment.deleted_at: now}, synchronize_session=False)
