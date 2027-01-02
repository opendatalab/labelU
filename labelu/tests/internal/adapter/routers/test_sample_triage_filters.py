from datetime import datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from labelu.internal.adapter.persistence import crud_user
from labelu.internal.common.config import settings
from labelu.internal.common.db import begin_transaction
from labelu.internal.domain.models.attachment import TaskAttachment
from labelu.internal.domain.models.pre_annotation import TaskPreAnnotation
from labelu.internal.domain.models.sample import SampleState, TaskSample
from labelu.internal.domain.models.task import Task


class TestSampleTriageFilters:
    def test_filter_by_state_and_pre_annotated_with_pagination(
        self, client: TestClient, testuser_token_headers: dict, db: Session
    ) -> None:
        owner = crud_user.get_user_by_username(db=db, username="test@example.com")
        with begin_transaction(db):
            task = Task(name="triage-filter", created_by=owner.id, updated_by=owner.id)
            other_task = Task(name="other-task", created_by=owner.id, updated_by=owner.id)
            db.add_all([task, other_task])
            db.flush()

            def add_sample(
                task_id: int,
                inner_id: int,
                filename: str | None,
                state: SampleState,
            ) -> int:
                file_obj = (
                    TaskAttachment(filename=filename, path=filename, task_id=task_id)
                    if filename is not None
                    else None
                )
                sample = TaskSample(
                    task_id=task_id,
                    inner_id=inner_id,
                    state=state.value,
                    created_by=owner.id,
                    updated_by=owner.id,
                    data="{}",
                    file=file_obj,
                )
                db.add(sample)
                db.flush()
                return sample.id

            s_done_pre = add_sample(task.id, 1, "street_01.png", SampleState.DONE)
            s_new_pre_legacy = add_sample(task.id, 2, "a1b2c3d4-street_02.png", SampleState.NEW)
            s_new_plain = add_sample(task.id, 3, "street_03.png", SampleState.NEW)
            s_skipped = add_sample(task.id, 4, "highway_04.png", SampleState.SKIPPED)
            s_deleted_pre = add_sample(task.id, 5, "deleted_pre_05.png", SampleState.NEW)
            s_no_file = add_sample(task.id, 6, None, SampleState.NEW)

            # Pre-annotations: exact match, legacy 9-char stripped match, soft-deleted, and other task
            db.add_all(
                [
                    TaskPreAnnotation(
                        task_id=task.id,
                        sample_name="street_01.png",
                        data="{}",
                        created_by=owner.id,
                        updated_by=owner.id,
                    ),
                    TaskPreAnnotation(
                        task_id=task.id,
                        sample_name="street_02.png",
                        data="{}",
                        created_by=owner.id,
                        updated_by=owner.id,
                    ),
                    TaskPreAnnotation(
                        task_id=task.id,
                        sample_name="deleted_pre_05.png",
                        data="{}",
                        deleted_at=datetime.now(),
                        created_by=owner.id,
                        updated_by=owner.id,
                    ),
                    TaskPreAnnotation(
                        task_id=other_task.id,
                        sample_name="street_03.png",
                        data="{}",
                        created_by=owner.id,
                        updated_by=owner.id,
                    ),
                ]
            )

        def query(**params):
            resp = client.get(
                f"{settings.API_V1_STR}/tasks/{task.id}/samples",
                headers=testuser_token_headers,
                params={"page": 0, "size": 20, "sort": "inner_id:asc", **params},
            )
            assert resp.status_code == 200
            body = resp.json()
            return [row["id"] for row in body["data"]], body["meta_data"]["total"]

        # State filters
        assert query(state="DONE") == ([s_done_pre], 1)
        assert query(state="SKIPPED") == ([s_skipped], 1)
        assert query(state="NEW") == ([s_new_pre_legacy, s_new_plain, s_deleted_pre, s_no_file], 4)

        # Invalid state -> 422
        invalid_resp = client.get(
            f"{settings.API_V1_STR}/tasks/{task.id}/samples",
            headers=testuser_token_headers,
            params={"page": 0, "state": "INVALID"},
        )
        assert invalid_resp.status_code == 422

        # is_pre_annotated filters (matches exact + legacy 9-char prefix; ignores deleted & other task)
        assert query(is_pre_annotated="true") == ([s_done_pre, s_new_pre_legacy], 2)
        assert query(is_pre_annotated="false") == ([s_new_plain, s_skipped, s_deleted_pre, s_no_file], 4)

        # Combined filename + state + is_pre_annotated + pagination before slicing
        assert query(filename="street", state="NEW", is_pre_annotated="true") == ([s_new_pre_legacy], 1)
        assert query(filename="street", state="NEW", is_pre_annotated="false") == ([s_new_plain], 1)
        assert query(state="NEW", size=2, page=0) == ([s_new_pre_legacy, s_new_plain], 4)
        assert query(state="NEW", size=2, page=1) == ([s_deleted_pre, s_no_file], 4)
