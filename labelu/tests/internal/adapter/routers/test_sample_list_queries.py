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


def test_sample_list_pre_annotation_edge_cases(db, client, testuser_token_headers):
    owner = crud_user.get_user_by_username(db=db, username="test@example.com")
    with begin_transaction(db):
        task_with_pa = Task(name="edge-with-pa", created_by=owner.id)
        task_with_empty_pa = Task(name="edge-empty-pa", created_by=owner.id)
        task_without_pa = Task(name="edge-no-pa", created_by=owner.id)
        db.add_all([task_with_pa, task_with_empty_pa, task_without_pa])
        db.flush()

        # Task 1: pre-annotation has non-empty name; empty filename matches (list_by parity),
        # missing attachment / None filename stay False.
        db.add_all(
            [
                TaskSample(
                    task_id=task_with_pa.id,
                    inner_id=1,
                    created_by=owner.id,
                    data="{}",
                    file=TaskAttachment(task_id=task_with_pa.id, filename="", path="empty"),
                ),
                TaskSample(
                    task_id=task_with_pa.id,
                    inner_id=2,
                    created_by=owner.id,
                    data="{}",
                    file=None,
                ),
                TaskSample(
                    task_id=task_with_pa.id,
                    inner_id=3,
                    created_by=owner.id,
                    data="{}",
                    file=TaskAttachment(task_id=task_with_pa.id, filename=None, path="null-name"),
                ),
                TaskSample(
                    task_id=task_with_pa.id,
                    inner_id=4,
                    created_by=owner.id,
                    data="{}",
                    file=TaskAttachment(task_id=task_with_pa.id, filename="short.png", path="short.png"),
                ),
                TaskPreAnnotation(task_id=task_with_pa.id, sample_name="unrelated.png"),
            ]
        )

        # Task 2: pre-annotation has sample_name == ""; short filenames (len <= 9) match
        # via name[9:] == "", while longer non-matching names stay False.
        db.add_all(
            [
                TaskSample(
                    task_id=task_with_empty_pa.id,
                    inner_id=1,
                    created_by=owner.id,
                    data="{}",
                    file=TaskAttachment(task_id=task_with_empty_pa.id, filename="short.png", path="short.png"),
                ),
                TaskSample(
                    task_id=task_with_empty_pa.id,
                    inner_id=2,
                    created_by=owner.id,
                    data="{}",
                    file=TaskAttachment(
                        task_id=task_with_empty_pa.id,
                        filename="12345678_longer.png",
                        path="12345678_longer.png",
                    ),
                ),
                TaskPreAnnotation(task_id=task_with_empty_pa.id, sample_name=""),
            ]
        )

        # Task 3: no non-deleted pre-annotations at all -> empty filename stays False.
        db.add_all(
            [
                TaskSample(
                    task_id=task_without_pa.id,
                    inner_id=1,
                    created_by=owner.id,
                    data="{}",
                    file=TaskAttachment(task_id=task_without_pa.id, filename="", path="empty"),
                ),
                TaskPreAnnotation(
                    task_id=task_without_pa.id,
                    sample_name="deleted.png",
                    deleted_at=datetime.now(),
                ),
            ]
        )

    r1 = client.get(
        f"{settings.API_V1_STR}/tasks/{task_with_pa.id}/samples",
        headers=testuser_token_headers,
        params={"page": 0, "size": 10},
    )
    assert r1.status_code == 200
    assert [row["is_pre_annotated"] for row in r1.json()["data"]] == [True, False, False, False]

    r2 = client.get(
        f"{settings.API_V1_STR}/tasks/{task_with_empty_pa.id}/samples",
        headers=testuser_token_headers,
        params={"page": 0, "size": 10},
    )
    assert r2.status_code == 200
    assert [row["is_pre_annotated"] for row in r2.json()["data"]] == [True, False]

    r3 = client.get(
        f"{settings.API_V1_STR}/tasks/{task_without_pa.id}/samples",
        headers=testuser_token_headers,
        params={"page": 0, "size": 10},
    )
    assert r3.status_code == 200
    assert [row["is_pre_annotated"] for row in r3.json()["data"]] == [False]


def test_pre_annotated_sample_names_chunks_large_pages(db):
    from labelu.internal.adapter.persistence import crud_pre_annotation

    owner = crud_user.get_user_by_username(db=db, username="test@example.com")
    with begin_transaction(db):
        task = Task(name="chunk-test", created_by=owner.id)
        db.add(task)
        db.flush()
        task_id = task.id
        # 300 long filenames -> 600 unique (name, name[9:]) candidates (> 500 chunk size).
        sample_names = [f"12345678_item_{i:04d}.png" for i in range(300)]
        db.add_all(
            [
                TaskPreAnnotation(task_id=task_id, sample_name=sample_names[0]),
                TaskPreAnnotation(task_id=task_id, sample_name="item_0299.png"),
            ]
        )

    matched = crud_pre_annotation.pre_annotated_sample_names(db, task_id, sample_names)
    assert matched == {sample_names[0], sample_names[299]}
