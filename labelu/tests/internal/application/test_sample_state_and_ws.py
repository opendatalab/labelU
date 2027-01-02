import asyncio
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from labelu.internal.adapter.persistence import crud_sample, crud_task, crud_user
from labelu.internal.clients.ws import sampleConnectionManager
from labelu.internal.common.config import settings
from labelu.internal.common.db import begin_transaction
from labelu.internal.common.websocket import ConnectionData, ConnectionManager, Message, MessageType
from labelu.internal.domain.models.sample import SampleState, TaskSample
from labelu.internal.domain.models.task import Task, TaskStatus


class _FakeWebSocket:
    def __init__(self, *, fail_on_send: bool = False):
        self.accepted = False
        self.fail_on_send = fail_on_send
        self.sent: list[Any] = []

    async def accept(self):
        self.accepted = True

    async def send_json(self, payload: Any):
        if self.fail_on_send:
            raise RuntimeError("socket closed")
        self.sent.append(payload)


class TestSamplePatchTaskStatus:
    def _create_task_and_samples(
        self,
        db: Session,
        *,
        task_status: str = TaskStatus.CONFIGURED.value,
        sample_states: list[str] | None = None,
    ) -> tuple[Task, list[TaskSample]]:
        owner = crud_user.get_user_by_username(db=db, username="test@example.com")
        states = sample_states or [SampleState.NEW.value]
        with begin_transaction(db):
            task = crud_task.create(
                db=db,
                task=Task(
                    name="status-test",
                    description="d",
                    tips="t",
                    status=task_status,
                    created_by=owner.id,
                    updated_by=owner.id,
                ),
            )
            samples = crud_sample.batch(
                db=db,
                samples=[
                    TaskSample(
                        task_id=task.id,
                        file_id=idx + 1,
                        state=state,
                        data='{"result": "{}"}',
                        created_by=owner.id,
                        updated_by=owner.id,
                    )
                    for idx, state in enumerate(states)
                ],
            )
        return task, samples

    def test_patch_to_new_on_last_new_sample_does_not_mark_task_finished(
        self, client: TestClient, testuser_token_headers: dict, db: Session
    ) -> None:
        task, samples = self._create_task_and_samples(
            db,
            task_status=TaskStatus.CONFIGURED.value,
            sample_states=[SampleState.NEW.value],
        )

        response = client.patch(
            f"{settings.API_V1_STR}/tasks/{task.id}/samples/{samples[0].id}",
            headers=testuser_token_headers,
            json={"state": SampleState.NEW.value, "data": {"result": "{}"}, "annotated_count": 0},
        )

        assert response.status_code == 200
        assert response.json()["data"]["state"] == SampleState.NEW.value

        db.expire_all()
        refreshed_task = crud_task.get(db=db, task_id=task.id)
        assert refreshed_task.status == TaskStatus.INPROGRESS.value

    def test_cancel_skip_on_finished_task_reverts_task_to_inprogress(
        self, client: TestClient, testuser_token_headers: dict, db: Session
    ) -> None:
        task, samples = self._create_task_and_samples(
            db,
            task_status=TaskStatus.CONFIGURED.value,
            sample_states=[SampleState.NEW.value],
        )

        # Skip the only sample -> task becomes FINISHED
        skip_resp = client.patch(
            f"{settings.API_V1_STR}/tasks/{task.id}/samples/{samples[0].id}",
            headers=testuser_token_headers,
            json={"state": SampleState.SKIPPED.value},
        )
        assert skip_resp.status_code == 200
        assert skip_resp.json()["data"]["state"] == SampleState.SKIPPED.value

        db.expire_all()
        assert crud_task.get(db=db, task_id=task.id).status == TaskStatus.FINISHED.value

        # Cancel skip (patch back to NEW) -> task reverts to INPROGRESS
        cancel_resp = client.patch(
            f"{settings.API_V1_STR}/tasks/{task.id}/samples/{samples[0].id}",
            headers=testuser_token_headers,
            json={"state": SampleState.NEW.value, "data": {"result": "{}"}, "annotated_count": 0},
        )
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["data"]["state"] == SampleState.NEW.value

        db.expire_all()
        assert crud_task.get(db=db, task_id=task.id).status == TaskStatus.INPROGRESS.value

        # Annotate sample as DONE -> task becomes FINISHED again
        done_resp = client.patch(
            f"{settings.API_V1_STR}/tasks/{task.id}/samples/{samples[0].id}",
            headers=testuser_token_headers,
            json={"state": SampleState.DONE.value, "data": {"result": "{}"}, "annotated_count": 1},
        )
        assert done_resp.status_code == 200
        assert done_resp.json()["data"]["state"] == SampleState.DONE.value

        db.expire_all()
        assert crud_task.get(db=db, task_id=task.id).status == TaskStatus.FINISHED.value

    def test_patch_to_new_without_data_preserves_existing_sample_data(
        self, client: TestClient, testuser_token_headers: dict, db: Session
    ) -> None:
        task, samples = self._create_task_and_samples(
            db,
            task_status=TaskStatus.FINISHED.value,
            sample_states=[SampleState.SKIPPED.value],
        )

        response = client.patch(
            f"{settings.API_V1_STR}/tasks/{task.id}/samples/{samples[0].id}",
            headers=testuser_token_headers,
            json={"state": SampleState.NEW.value},
        )

        assert response.status_code == 200
        body = response.json()["data"]
        assert body["state"] == SampleState.NEW.value
        assert body["data"] == {"result": "{}"}

        db.expire_all()
        assert crud_task.get(db=db, task_id=task.id).status == TaskStatus.INPROGRESS.value


class TestConnectionManagerResilience:
    def test_broadcast_survives_dead_socket_and_prunes_it(self) -> None:
        async def _scenario():
            manager = ConnectionManager()
            healthy_before = _FakeWebSocket()
            dead_socket = _FakeWebSocket(fail_on_send=True)
            healthy_after = _FakeWebSocket()

            conn1 = await manager.connect("task_1", healthy_before, data={"user": 1})
            conn_dead = await manager.connect("task_1", dead_socket, data={"user": 2})
            conn3 = await manager.connect("task_1", healthy_after, data={"user": 3})

            try:
                await manager.send_message(
                    client_id="task_1",
                    message=Message(type=MessageType.UPDATE, data={"sample_id": 7}),
                )

                assert healthy_before.sent == [{"type": MessageType.UPDATE, "data": {"sample_id": 7}}]
                assert healthy_after.sent == [{"type": MessageType.UPDATE, "data": {"sample_id": 7}}]
                assert dead_socket.sent == []

                remaining = manager.active_connections["task_1"]
                assert conn1.id in remaining
                assert conn3.id in remaining
                assert conn_dead.id not in remaining
            finally:
                await manager.disconnect("task_1", healthy_before)
                await manager.disconnect("task_1", healthy_after)
                assert "task_1" not in manager.active_connections

        asyncio.run(_scenario())

    def test_direct_send_prunes_dead_socket_without_raising(self) -> None:
        async def _scenario():
            manager = ConnectionManager()
            dead_socket = _FakeWebSocket(fail_on_send=True)
            conn = await manager.connect("task_2", dead_socket, data={"user": 1})

            await manager.send_message(
                client_id="task_2",
                conn_id=conn.id,
                message=Message(type=MessageType.PING),
            )

            assert "task_2" not in manager.active_connections

        asyncio.run(_scenario())

    def test_sample_patch_succeeds_when_ws_peer_is_dead(
        self, client: TestClient, testuser_token_headers: dict, db: Session
    ) -> None:
        owner = crud_user.get_user_by_username(db=db, username="test@example.com")
        with begin_transaction(db):
            task = crud_task.create(
                db=db,
                task=Task(
                    name="ws-resilience-test",
                    description="d",
                    tips="t",
                    status=TaskStatus.CONFIGURED.value,
                    created_by=owner.id,
                    updated_by=owner.id,
                ),
            )
            samples = crud_sample.batch(
                db=db,
                samples=[
                    TaskSample(
                        task_id=task.id,
                        file_id=1,
                        state=SampleState.NEW.value,
                        data='{"result": "{}"}',
                        created_by=owner.id,
                        updated_by=owner.id,
                    )
                ],
            )

        client_id = f"task_{task.id}"
        dead_ws = _FakeWebSocket(fail_on_send=True)
        healthy_ws = _FakeWebSocket()
        sampleConnectionManager.active_connections[client_id] = {
            "dead-conn": ConnectionData(id="dead-conn", ws=dead_ws, data={"user": "dead"}),
            "healthy-conn": ConnectionData(id="healthy-conn", ws=healthy_ws, data={"user": "healthy"}),
        }

        try:
            response = client.patch(
                f"{settings.API_V1_STR}/tasks/{task.id}/samples/{samples[0].id}",
                headers=testuser_token_headers,
                json={"state": SampleState.DONE.value, "data": {"result": "{}"}, "annotated_count": 1},
            )
            assert response.status_code == 200
            assert len(healthy_ws.sent) == 1
            assert healthy_ws.sent[0]["type"] == MessageType.UPDATE
            assert healthy_ws.sent[0]["data"]["sample_id"] == samples[0].id
            assert list(sampleConnectionManager.active_connections.get(client_id, {}).keys()) == [
                "healthy-conn"
            ]
        finally:
            sampleConnectionManager.active_connections.pop(client_id, None)

