from datetime import datetime

from sqlalchemy import event

from labelu.internal.adapter.persistence import crud_user
from labelu.internal.common.config import settings
from labelu.internal.common.db import begin_transaction
from labelu.internal.domain.models.attachment import TaskAttachment
from labelu.internal.domain.models.pre_annotation import TaskPreAnnotation
from labelu.internal.domain.models.sample import TaskSample
from labelu.internal.domain.models.task import Task


def test_sample_list_batches_related_data(db, client, testuser_token_headers):
    owner = crud_user.get_user_by_username(db=db, username="test@example.com")
    with begin_transaction(db):
        task = Task(name="test", created_by=owner.id)
        other = Task(name="other", created_by=owner.id)
        db.add_all([task, other])
        db.flush()
        task_id = task.id
        names = ["a.png", "12345678_b.png", "c.png", "d.png", "a.png"]
        names += [f"other-{i}.png" for i in range(20)]
        for i, name in enumerate(names):
            db.add(
                TaskSample(
                    task_id=task_id,
                    inner_id=i + 1,
                    created_by=owner.id,
                    data="{}",
                    file=TaskAttachment(task_id=task_id, filename=name, path=name),
                    updaters=[owner],
                )
            )
        db.add_all(
            [
                TaskPreAnnotation(task_id=task_id, sample_name="a.png"),
                TaskPreAnnotation(task_id=task_id, sample_name="b.png"),
                TaskPreAnnotation(task_id=other.id, sample_name="c.png"),
                TaskPreAnnotation(
                    task_id=task_id, sample_name="d.png", deleted_at=datetime.now()
                ),
            ]
        )

    def fetch(size):
        statements = []

        def count_selects(conn, cursor, statement, *args):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        engine = db.get_bind()
        event.listen(engine, "before_cursor_execute", count_selects)
        try:
            response = client.get(
                f"{settings.API_V1_STR}/tasks/{task_id}/samples",
                headers=testuser_token_headers,
                params={"page": 0, "size": size},
            )
        finally:
            event.remove(engine, "before_cursor_execute", count_selects)
        assert response.status_code == 200
        return response.json()["data"], len(statements)

    _, single = fetch(1)
    rows, page = fetch(len(names))
    assert [r["file"]["filename"] for r in rows] == names
    flags = [True, True, False, False, True] + [False] * 20
    assert [r["is_pre_annotated"] for r in rows] == flags
    assert all(r["updaters"] == [r["created_by"]] for r in rows)
    assert page == single
