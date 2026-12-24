from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect

from labelu.internal.adapter.persistence import (
    crud_attachment,
    crud_auto_label_job,
    crud_export_job,
    crud_task,
    crud_user,
)
from labelu.internal.common.config import settings
from labelu.internal.common.db import begin_transaction
from labelu.internal.common.security import (
    AccessToken,
    create_access_token,
    generate_media_signature,
    get_password_hash,
)
from labelu.internal.domain.models.task import Task
from labelu.internal.domain.models.user import User
from labelu.tests.utils.utils import empty_task_upload


def _ensure_user_and_headers(db: Session, username: str) -> tuple[User, dict[str, str], str]:
    user = crud_user.get_user_by_username(db=db, username=username)
    if not user:
        with begin_transaction(db):
            user = crud_user.create(
                db=db,
                user=User(
                    username=username,
                    hashed_password=get_password_hash("StrongPass@123"),
                ),
            )
    else:
        db.rollback()
    token = create_access_token(
        token=AccessToken(id=user.id, username=user.username),
        expires_delta=timedelta(minutes=settings.TOKEN_ACCESS_EXPIRE_MINUTES),
    )
    return user, {"Authorization": f"Bearer {token}"}, token


def _create_task(client: TestClient, headers: dict[str, str], name: str) -> int:
    res = client.post(
        f"{settings.API_V1_STR}/tasks",
        headers=headers,
        json={"name": name, "description": "desc", "tips": "tips"},
    )
    assert res.status_code == 201
    return res.json()["data"]["id"]


def _upload_file(
    client: TestClient,
    headers: dict[str, str],
    task_id: int,
    file_path: str,
    filename: str,
    content_type: str,
) -> dict:
    empty_task_upload(task_id, filename)
    with Path(file_path).open("rb") as f:
        res = client.post(
            f"{settings.API_V1_STR}/tasks/{task_id}/attachments",
            headers=headers,
            files={"file": (filename, f, content_type)},
        )
    assert res.status_code == 201
    return res.json()["data"]


class TestCrossTaskAttachmentScoping:
    """Regression tests ensuring attachment IDs cannot be accessed or deleted across tasks."""

    def test_sample_create_rejects_foreign_attachment_id(
        self, client: TestClient, testuser_token_headers: dict, db: Session
    ) -> None:
        _, attacker_headers, _ = _ensure_user_and_headers(db, "attacker_sample@example.com")

        victim_task_id = _create_task(client, testuser_token_headers, "victim-task")
        victim_att = _upload_file(
            client, testuser_token_headers, victim_task_id, "labelu/tests/data/test.png", "secret.png", "image/png"
        )

        attacker_task_id = _create_task(client, attacker_headers, "attacker-task")
        res = client.post(
            f"{settings.API_V1_STR}/tasks/{attacker_task_id}/samples",
            headers=attacker_headers,
            json=[{"file_id": victim_att["id"], "data": {}}],
        )
        assert res.status_code == 404
        assert res.json()["err_code"] == 51001

    def test_pre_annotation_create_rejects_foreign_attachment_id(
        self, client: TestClient, testuser_token_headers: dict, db: Session
    ) -> None:
        _, attacker_headers, _ = _ensure_user_and_headers(db, "attacker_preann@example.com")

        victim_task_id = _create_task(client, testuser_token_headers, "victim-preann-task")
        victim_att = _upload_file(
            client,
            testuser_token_headers,
            victim_task_id,
            "labelu/tests/data/test.jsonl",
            "secret.jsonl",
            "application/json",
        )

        attacker_task_id = _create_task(client, attacker_headers, "attacker-preann-task")
        res = client.post(
            f"{settings.API_V1_STR}/tasks/{attacker_task_id}/pre_annotations",
            headers=attacker_headers,
            json=[{"file_id": victim_att["id"]}],
        )
        assert res.status_code == 404
        assert res.json()["err_code"] == 51001

    def test_attachment_delete_rejects_foreign_attachment_id(
        self, client: TestClient, testuser_token_headers: dict, db: Session
    ) -> None:
        _, attacker_headers, _ = _ensure_user_and_headers(db, "attacker_del_att@example.com")

        victim_task_id = _create_task(client, testuser_token_headers, "victim-del-task")
        victim_att = _upload_file(
            client, testuser_token_headers, victim_task_id, "labelu/tests/data/test.png", "keep.png", "image/png"
        )
        victim_file = Path(settings.MEDIA_ROOT) / "upload" / str(victim_task_id) / "keep.png"
        assert victim_file.exists()

        attacker_task_id = _create_task(client, attacker_headers, "attacker-del-task")
        attacker_att = _upload_file(
            client, attacker_headers, attacker_task_id, "labelu/tests/data/test.txt", "own.txt", "text/plain"
        )
        # Mixed batch with both attacker's own attachment and victim's attachment must fail atomically
        res = client.request(
            "DELETE",
            f"{settings.API_V1_STR}/tasks/{attacker_task_id}/attachments",
            headers=attacker_headers,
            json={"attachment_ids": [attacker_att["id"], victim_att["id"]]},
        )
        assert res.status_code == 404
        assert res.json()["err_code"] == 51001
        assert victim_file.exists()
        assert crud_attachment.get(db=db, attachment_id=victim_att["id"]) is not None
        assert crud_attachment.get(db=db, attachment_id=attacker_att["id"]) is not None

    def test_pre_annotation_file_delete_rejects_foreign_attachment_id(
        self, client: TestClient, testuser_token_headers: dict, db: Session
    ) -> None:
        _, attacker_headers, _ = _ensure_user_and_headers(db, "attacker_del_pre@example.com")

        victim_task_id = _create_task(client, testuser_token_headers, "victim-pre-del")
        victim_att = _upload_file(
            client,
            testuser_token_headers,
            victim_task_id,
            "labelu/tests/data/test.jsonl",
            "keep.jsonl",
            "application/json",
        )
        victim_file = Path(settings.MEDIA_ROOT) / "upload" / str(victim_task_id) / "keep.jsonl"
        assert victim_file.exists()

        attacker_task_id = _create_task(client, attacker_headers, "attacker-pre-del")
        res = client.delete(
            f"{settings.API_V1_STR}/tasks/{attacker_task_id}/pre_annotations/files/{victim_att['id']}",
            headers=attacker_headers,
        )
        assert res.status_code == 404
        assert res.json()["err_code"] == 51001
        assert victim_file.exists()
        assert crud_attachment.get(db=db, attachment_id=victim_att["id"]) is not None


class TestTaskAccessAuthorization:
    """Regression tests for task-scoped authorization on upload, jobs, collaborators, and WS."""

    def test_attachment_upload_rejects_unauthorized_user(
        self, client: TestClient, testuser_token_headers: dict, db: Session
    ) -> None:
        _, attacker_headers, _ = _ensure_user_and_headers(db, "attacker_upload@example.com")
        victim_task_id = _create_task(client, testuser_token_headers, "victim-upload-task")

        with Path("labelu/tests/data/test.txt").open("rb") as f:
            res = client.post(
                f"{settings.API_V1_STR}/tasks/{victim_task_id}/attachments",
                headers=attacker_headers,
                files={"file": ("injected.txt", f, "text/plain")},
            )
        assert res.status_code == 403
        assert res.json()["err_code"] == 30001
        assert not (Path(settings.MEDIA_ROOT) / "upload" / str(victim_task_id) / "injected.txt").exists()

    def test_collaborators_list_rejects_unauthorized_user(
        self, client: TestClient, testuser_token_headers: dict, db: Session
    ) -> None:
        collab_user, collab_headers, _ = _ensure_user_and_headers(db, "collab_list@example.com")
        _, outsider_headers, _ = _ensure_user_and_headers(db, "outsider_list@example.com")

        task_id = _create_task(client, testuser_token_headers, "collab-task")
        add_res = client.post(
            f"{settings.API_V1_STR}/tasks/{task_id}/collaborators",
            headers=testuser_token_headers,
            json={"user_id": collab_user.id},
        )
        assert add_res.status_code == 201

        # Collaborator is allowed
        ok_res = client.get(
            f"{settings.API_V1_STR}/tasks/{task_id}/collaborators",
            headers=collab_headers,
        )
        assert ok_res.status_code == 200

        # Unrelated user is rejected with 403
        denied_res = client.get(
            f"{settings.API_V1_STR}/tasks/{task_id}/collaborators",
            headers=outsider_headers,
        )
        assert denied_res.status_code == 403
        assert denied_res.json()["err_code"] == 30001

    def test_auto_label_job_status_rejects_unauthorized_user(
        self, client: TestClient, testuser_token_headers: dict, db: Session
    ) -> None:
        owner = crud_user.get_user_by_username(db=db, username="test@example.com")
        _, outsider_headers, _ = _ensure_user_and_headers(db, "outsider_autolabel@example.com")

        task_id = _create_task(client, testuser_token_headers, "autolabel-task")
        with begin_transaction(db):
            job = crud_auto_label_job.create(
                db=db,
                task_id=task_id,
                user_id=owner.id,
                sample_count=3,
                filter_by_labels=True,
            )
            job_id = job.id

        ok_res = client.get(
            f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job/{job_id}",
            headers=testuser_token_headers,
        )
        assert ok_res.status_code == 200

        denied_res = client.get(
            f"{settings.API_V1_STR}/tasks/{task_id}/auto_label_job/{job_id}",
            headers=outsider_headers,
        )
        assert denied_res.status_code == 403
        assert denied_res.json()["err_code"] == 30001

    def test_export_job_enforces_task_id_match(
        self, client: TestClient, testuser_token_headers: dict, db: Session
    ) -> None:
        owner = crud_user.get_user_by_username(db=db, username="test@example.com")
        task1_id = _create_task(client, testuser_token_headers, "export-task-1")
        task2_id = _create_task(client, testuser_token_headers, "export-task-2")
        with begin_transaction(db):
            job = crud_export_job.create(
                db=db,
                task_id=task1_id,
                user_id=owner.id,
                export_type="JSON",
                sample_ids=[1],
            )
            job_id = job.id

        res = client.get(
            f"{settings.API_V1_STR}/tasks/{task2_id}/samples/export/{job_id}",
            headers=testuser_token_headers,
        )
        assert res.status_code == 404

    def test_websocket_rejects_unauthorized_user_and_allows_owner(
        self, client: TestClient, testuser_token_headers: dict, db: Session
    ) -> None:
        _, _, owner_token = _ensure_user_and_headers(db, "test@example.com")
        _, _, outsider_token = _ensure_user_and_headers(db, "outsider_ws@example.com")
        task_id = _create_task(client, testuser_token_headers, "ws-auth-task")

        # Outsider must be rejected before joining the room
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(f"/ws/task/{task_id}/1?token={outsider_token}"):
                pass

        # Owner can connect and receive peer presence
        with client.websocket_connect(f"/ws/task/{task_id}/1?token={owner_token}") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "peers"
            assert any(p["task_id"] == task_id for p in msg["data"])


class TestMediaEndpointAuthentication:
    """Regression tests for signed URL and Bearer auth on /tasks/attachment and /tasks/partial."""

    def test_unauthenticated_and_unauthorized_media_downloads_are_rejected(
        self, client: TestClient, testuser_token_headers: dict, db: Session
    ) -> None:
        _, outsider_headers, _ = _ensure_user_and_headers(db, "outsider_media@example.com")
        task_id = _create_task(client, testuser_token_headers, "media-auth-task")
        att = _upload_file(
            client, testuser_token_headers, task_id, "labelu/tests/data/test.png", "private.png", "image/png"
        )

        signed_url = att["url"]
        unsigned_path = urlsplit(signed_url).path
        unsigned_partial = unsigned_path.replace("/attachment/", "/partial/")
        signed_partial = signed_url.replace("attachment", "partial")

        # 1. Signed URLs work without Authorization header (browser <img>/<audio>/<video>)
        assert client.get(signed_url).status_code == 200
        assert client.get(att["thumbnail_url"]).status_code == 200
        assert client.get(att["stream_url"]).status_code == 200
        # Frontend compatibility: url.replace('attachment', 'partial') keeps valid signature
        r_partial = client.get(signed_partial, headers={"Range": "bytes=0-15"})
        assert r_partial.status_code == 206

        # 2. Unsigned requests without Authorization header are rejected (401)
        assert client.get(unsigned_path).status_code == 401
        assert client.get(unsigned_partial).status_code == 401

        # 3. Tampered, replayed across files, or expired signatures are rejected (401)
        qs = parse_qs(urlsplit(signed_url).query)
        exp = qs["exp"][0]
        assert client.get(f"{unsigned_path}?exp={exp}&sig=deadbeef").status_code == 401
        # Replay a valid signature from attacker's own attachment onto victim's path
        attacker_task_id = _create_task(client, outsider_headers, "attacker-media-task")
        attacker_att = _upload_file(
            client, outsider_headers, attacker_task_id, "labelu/tests/data/test.txt", "own.txt", "text/plain"
        )
        attacker_qs = parse_qs(urlsplit(attacker_att["url"]).query)
        assert (
            client.get(
                f"{unsigned_path}?exp={attacker_qs['exp'][0]}&sig={attacker_qs['sig'][0]}"
            ).status_code
            == 401
        )
        expired_exp = int(time.time()) - 10
        expired_sig = generate_media_signature(f"upload/{task_id}/private.png", expired_exp)
        assert client.get(f"{unsigned_path}?exp={expired_exp}&sig={expired_sig}").status_code == 401
        assert client.get(f"{unsigned_partial}?exp={expired_exp}&sig={expired_sig}").status_code == 401

        # 4. Authenticated owner with Bearer header can access unsigned path; outsider gets 403
        assert client.get(unsigned_path, headers=testuser_token_headers).status_code == 200
        assert client.get(unsigned_partial, headers=testuser_token_headers).status_code == 200
        assert client.get(unsigned_path, headers=outsider_headers).status_code == 403
        assert client.get(unsigned_partial, headers=outsider_headers).status_code == 403

        # 5. Authenticated user cannot read arbitrary non-upload files via Bearer header
        export_dir = Path(settings.MEDIA_ROOT) / settings.EXPORT_DIR
        export_dir.mkdir(parents=True, exist_ok=True)
        (export_dir / "leak.json").write_text("{}", encoding="utf-8")
        assert (
            client.get(
                f"{settings.API_V1_STR}/tasks/attachment/{settings.EXPORT_DIR}/leak.json",
                headers=testuser_token_headers,
            ).status_code
            == 403
        )

    def test_large_batch_attachment_scoping_and_signed_url_avoids_db(
        self, client: TestClient, testuser_token_headers: dict, db: Session
    ) -> None:
        from labelu.internal.domain.models.attachment import TaskAttachment

        owner = crud_user.get_user_by_username(db=db, username="test@example.com")
        task_id = _create_task(client, testuser_token_headers, "large-batch-task")

        # Create > 500 attachments to verify chunked SQL IN queries in crud_attachment
        with begin_transaction(db):
            attachments = [
                TaskAttachment(
                    path=f"upload/{task_id}/batch_{i}.png",
                    url=f"{settings.API_V1_STR}/tasks/attachment/upload/{task_id}/batch_{i}.png",
                    filename=f"batch_{i}.png",
                    task_id=task_id,
                    created_by=owner.id,
                    updated_by=owner.id,
                )
                for i in range(620)
            ]
            db.add_all(attachments)
            db.flush()
            ids = [a.id for a in attachments]

        found = crud_attachment.get_by_ids(db=db, attachment_ids=ids, task_id=task_id)
        assert len(found) == 620

        with begin_transaction(db):
            crud_attachment.delete(db=db, attachment_ids=ids, task_id=task_id)
        assert crud_attachment.get_by_ids(db=db, attachment_ids=ids, task_id=task_id) == []

        # Signed URL requests must not invoke the DB dependency
        att = _upload_file(
            client, testuser_token_headers, task_id, "labelu/tests/data/test.png", "nodb.png", "image/png"
        )
        from labelu.internal.common import db as db_module

        original_override = client.app.dependency_overrides.get(db_module.get_db)

        def fail_if_called():
            raise AssertionError("Signed URL download should not acquire a DB session")

        client.app.dependency_overrides[db_module.get_db] = fail_if_called
        try:
            assert client.get(att["url"]).status_code == 200
            assert client.get(att["url"].replace("attachment", "partial")).status_code == 200
        finally:
            if original_override is not None:
                client.app.dependency_overrides[db_module.get_db] = original_override
            else:
                client.app.dependency_overrides.pop(db_module.get_db, None)
