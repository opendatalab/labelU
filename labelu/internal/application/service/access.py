from typing import Iterable, List

from fastapi import status
from sqlalchemy.orm import Session

from labelu.internal.adapter.persistence import crud_attachment
from labelu.internal.common.error_code import ErrorCode, LabelUException
from labelu.internal.domain.models.attachment import TaskAttachment


def assert_task_access(task, current_user) -> None:
    """Ensure current_user may access the given task's data.

    Access is granted to the task owner or any of its collaborators. Any other
    authenticated user is rejected with 403, closing IDOR/BOLA on task-scoped
    resources (samples, pre-annotations, exports, ...).
    """
    collaborator_ids = {c.id for c in task.collaborators}
    if task.created_by != current_user.id and current_user.id not in collaborator_ids:
        raise LabelUException(
            code=ErrorCode.CODE_30001_NO_PERMISSION,
            status_code=status.HTTP_403_FORBIDDEN,
        )


def assert_owner(resource, current_user) -> None:
    """Ensure current_user owns the resource (created_by).

    Used for user-private resources without a collaborator concept
    (e.g. data sources).
    """
    if resource.created_by != current_user.id:
        raise LabelUException(
            code=ErrorCode.CODE_30001_NO_PERMISSION,
            status_code=status.HTTP_403_FORBIDDEN,
        )


def assert_task_attachments(
    db: Session, task_id: int, attachment_ids: Iterable[int]
) -> List[TaskAttachment]:
    """Ensure every requested attachment ID exists and belongs to ``task_id``.

    Returns the matched attachments or raises 404 if any ID is missing or
    belongs to another task (avoiding cross-task IDOR and ID enumeration).
    """
    unique_ids = list(dict.fromkeys(attachment_ids))
    if not unique_ids:
        return []
    attachments = crud_attachment.get_by_ids(
        db=db, attachment_ids=unique_ids, task_id=task_id
    )
    if len(attachments) != len(unique_ids):
        raise LabelUException(
            code=ErrorCode.CODE_51001_TASK_ATTACHMENT_NOT_FOUND,
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return attachments
