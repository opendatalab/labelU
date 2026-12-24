from pathlib import Path, PurePosixPath
from typing import Optional
import re
import aiofiles
from sqlalchemy.orm import Session
from fastapi import APIRouter, status, Depends, Security, Query, Request
from fastapi import File, Header, UploadFile
from fastapi.responses import FileResponse, StreamingResponse, Response, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials
import mimetypes

from labelu.internal.common import db as db_module
from labelu.internal.common.config import settings
from labelu.internal.common.error_code import ErrorCode, LabelUException
from labelu.internal.common.security import security, verify_media_signature
from labelu.internal.domain.models.user import User
from labelu.internal.dependencies.user import decode_access_token, get_current_user
from labelu.internal.adapter.persistence import crud_attachment, crud_task, crud_user
from labelu.internal.application.service.access import assert_task_access
from labelu.internal.application.service import attachment as service
from labelu.internal.application.command.attachment import AttachmentCommand
from labelu.internal.application.command.attachment import AttachmentDeleteCommand
from labelu.internal.application.response.base import OkResp
from labelu.internal.application.response.base import CommonDataResp
from labelu.internal.application.response.attachment import AttachmentResponse


router = APIRouter(prefix="/tasks", tags=["attachments"])


def _resolve_media_task_id(db: Session, file_path: str) -> Optional[int]:
    normalized = file_path.replace("\\", "/").lstrip("/")
    if not normalized:
        return None
    posix_path = PurePosixPath(normalized)
    if any(part in ("..", ".") for part in posix_path.parts):
        raise LabelUException(
            code=ErrorCode.CODE_51001_TASK_ATTACHMENT_NOT_FOUND,
            status_code=status.HTTP_404_NOT_FOUND,
        )

    attachment = crud_attachment.get_by_path(db=db, path=normalized)
    if attachment is not None:
        return attachment.task_id

    if posix_path.stem.endswith("-thumbnail"):
        original_stem = posix_path.stem[: -len("-thumbnail")]
        original_path = str(posix_path.with_name(f"{original_stem}{posix_path.suffix}"))
        attachment = crud_attachment.get_by_path(db=db, path=original_path)
        if attachment is not None:
            return attachment.task_id

    parts = posix_path.parts
    if len(parts) >= 3 and parts[0] == settings.UPLOAD_DIR and parts[1].isdigit():
        return int(parts[1])

    return None


def _authorize_media_access(
    request: Request,
    file_path: str,
    exp: Optional[int],
    sig: Optional[str],
) -> None:
    """Require either a valid unexpired HMAC URL signature or an authorized Bearer token.

    Signed URL verification is pure CPU and intentionally avoids acquiring a DB
    session so concurrent thumbnail/video requests cannot exhaust the DB pool.
    """
    if exp is not None or sig is not None:
        if exp is None or not sig or not verify_media_signature(file_path, exp, sig):
            raise LabelUException(
                code=ErrorCode.CODE_40003_CREDENTIAL_ERROR,
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        return

    authorization = request.headers.get("Authorization", "")
    if not authorization:
        raise LabelUException(
            code=ErrorCode.CODE_40003_CREDENTIAL_ERROR,
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    _, _, token = authorization.partition(" ")
    if not token:
        raise LabelUException(
            code=ErrorCode.CODE_40003_CREDENTIAL_ERROR,
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    token_data, _ = decode_access_token(token)

    get_db_dep = request.app.dependency_overrides.get(db_module.get_db, db_module.get_db)
    db_gen = get_db_dep()
    try:
        db = next(db_gen)
        user = crud_user.get(db, id=token_data.id)
        if not user:
            raise LabelUException(
                code=ErrorCode.CODE_40002_USER_NOT_FOUND,
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        task_id = _resolve_media_task_id(db=db, file_path=file_path)
        if task_id is None:
            raise LabelUException(
                code=ErrorCode.CODE_30001_NO_PERMISSION,
                status_code=status.HTTP_403_FORBIDDEN,
            )
        task = crud_task.get(db=db, task_id=task_id)
        if not task:
            raise LabelUException(
                code=ErrorCode.CODE_51001_TASK_ATTACHMENT_NOT_FOUND,
                status_code=status.HTTP_404_NOT_FOUND,
            )
        assert_task_access(task, user)
    finally:
        db_gen.close()


@router.post(
    "/{task_id}/attachments",
    response_model=OkResp[AttachmentResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create(
    task_id: int,
    file: UploadFile = File(...),
    authorization: HTTPAuthorizationCredentials = Security(security),
    db: Session = Depends(db_module.get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Create attechment as annnotation sample.
    """
    # business logic
    cmd = AttachmentCommand(file=file)
    data = await service.create(
        db=db, task_id=task_id, cmd=cmd, current_user=current_user
    )

    # response
    return OkResp[AttachmentResponse](data=data)

@router.get(
    "/attachment/{file_path:path}",
    response_class=FileResponse,
    status_code=status.HTTP_200_OK,
)
async def download_attachment(
    file_path: str,
    request: Request,
    exp: Optional[int] = Query(default=None),
    sig: Optional[str] = Query(default=None),
):
    """
    download attachment.
    """

    _authorize_media_access(request=request, file_path=file_path, exp=exp, sig=sig)

    # business logic
    data = await service.download_attachment(file_path=file_path)
    if data.get("redirect_url"):
        return RedirectResponse(url=data["redirect_url"], status_code=status.HTTP_307_TEMPORARY_REDIRECT)
    return FileResponse(path=data["local_path"])

@router.get(
    "/partial/{file_path:path}",
    response_class=FileResponse,
    status_code=status.HTTP_200_OK,
)
async def get_content(
    file_path: str,
    request: Request,
    range: str = Header(None),
    exp: Optional[int] = Query(default=None),
    sig: Optional[str] = Query(default=None),
):
    """
    partial content
    """

    _authorize_media_access(request=request, file_path=file_path, exp=exp, sig=sig)

    try:
        full_path = await service.download_attachment(file_path=file_path)
        if full_path.get("redirect_url"):
            return RedirectResponse(url=full_path["redirect_url"], status_code=status.HTTP_307_TEMPORARY_REDIRECT)
        full_path = Path(full_path["local_path"])
    except (FileNotFoundError, OSError, LabelUException):
        raise LabelUException(
            code=ErrorCode.CODE_51001_TASK_ATTACHMENT_NOT_FOUND,
            status_code=status.HTTP_404_NOT_FOUND,
        )
    
    if not full_path.exists():
        raise LabelUException(
            code=ErrorCode.CODE_51001_TASK_ATTACHMENT_NOT_FOUND,
            status_code=status.HTTP_404_NOT_FOUND,
        )

    # Business logic
    file_size = full_path.stat().st_size
    media_type = mimetypes.guess_type(str(full_path))[0] or "application/octet-stream"
    
    if not range:
        return FileResponse(
            path=str(full_path),
            media_type=media_type,
            headers={"Accept-Ranges": "bytes"}
        )
        
    try:
        range_match = re.match(r'bytes=(\d+)-(\d*)', range)
        if not range_match:
            raise ValueError("Invalid range format")
        
        start = int(range_match.group(1))
        end_str = range_match.group(2)
        end = int(end_str) if end_str else min(start + 1024 * 1024, file_size - 1)
        
        # 验证范围
        if start < 0 or start >= file_size:
            raise ValueError(f"Start position {start} out of bounds")
        
        if end >= file_size:
            end = file_size - 1
        
        content_length = end - start + 1
        
    except ValueError:
        return Response(
            content=full_path.read_bytes(),
            media_type=media_type,
            headers={"Accept-Ranges": "bytes"}
        )
        
        
    async def file_stream():
        async with aiofiles.open(str(full_path), 'rb') as f:
            await f.seek(start)
            remaining = content_length
            chunk_size = min(64 * 1024, remaining)
            
            while remaining > 0:
                chunk = await f.read(min(chunk_size, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk
    
    headers = {
        "Accept-Ranges": "bytes",
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Content-Length": str(content_length),
    }
    
    return StreamingResponse(
        file_stream(),
        status_code=206,
        media_type=media_type,
        headers=headers
    )


@router.delete(
    "/{task_id}/attachments",
    response_model=OkResp[CommonDataResp],
    status_code=status.HTTP_200_OK,
)
async def delete(
    task_id: int,
    cmd: AttachmentDeleteCommand,
    authorization: HTTPAuthorizationCredentials = Security(security),
    db: Session = Depends(db_module.get_db),
    current_user: User = Depends(get_current_user),
):
    """
    delete task.
    """

    # business logic
    data = await service.delete(
        db=db, task_id=task_id, cmd=cmd, current_user=current_user
    )

    # response
    return OkResp[CommonDataResp](data=data)
