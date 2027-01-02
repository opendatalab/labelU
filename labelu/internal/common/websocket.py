from dataclasses import dataclass, field
from enum import Enum
import asyncio
import time
from typing import Any, Dict, List
import uuid

from fastapi import WebSocket
from loguru import logger
from pydantic import BaseModel

HEARTBEAT_INTERVAL = 30
HEARTBEAT_TIMEOUT = 60


class MessageType(str, Enum):
    PEERS = "peers"
    PING = "ping"
    PONG = "pong"
    UPDATE = "update"


class Message(BaseModel):
    type: MessageType
    data: Any = None


@dataclass
class ConnectionData:
    id: str = None
    ws: WebSocket = None
    data: Any = None
    heartbeat_task: asyncio.Task = None
    last_heartbeat: float = field(default_factory=time.time)

    def update_heartbeat(self):
        self.last_heartbeat = time.time()


class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, Dict[str, ConnectionData]] = {}

    def _get_connection(
        self, client_id: str, connection_id: str | uuid.UUID
    ) -> ConnectionData | None:
        if client_id in self.active_connections:
            return self.active_connections[client_id].get(str(connection_id))

        return None

    async def _remove_connection(self, client_id: str, connection: ConnectionData):
        if connection.heartbeat_task and not connection.heartbeat_task.done():
            connection.heartbeat_task.cancel()

        client_conns = self.active_connections.get(client_id)
        if client_conns and connection.id in client_conns:
            del client_conns[connection.id]

        if client_id in self.active_connections and not self.active_connections[client_id]:
            del self.active_connections[client_id]

    async def _heartbeat(self, client_id: str, connection_id: str):
        while True:
            try:
                await asyncio.sleep(HEARTBEAT_INTERVAL)

                # Send ping message
                connection = self._get_connection(client_id, connection_id)

                if not connection:
                    break

                await self.send_message(
                    client_id, connection_id, Message(type=MessageType.PING)
                )

                # Connection may have been pruned if PING failed
                connection = self._get_connection(client_id, connection_id)
                if not connection:
                    break

                # Check if heartbeat timeout
                if time.time() - connection.last_heartbeat > HEARTBEAT_TIMEOUT:
                    logger.error(
                        f"Heartbeat timeout for client {getattr(connection.data, 'username', client_id)}"
                    )
                    await self.disconnect(client_id, connection.ws)
                    break

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in heartbeat for client {client_id}: {e}")
                break

    async def connect(
        self, client_id: str, websocket: WebSocket, data: Any = None
    ) -> ConnectionData:
        await websocket.accept()

        if client_id not in self.active_connections:
            self.active_connections[client_id] = {}

        logger.info(f"Client {client_id} connected")
        id = str(uuid.uuid4())
        connection_data = ConnectionData(
            id=id,
            ws=websocket,
            data=data,
            last_heartbeat=time.time(),
            heartbeat_task=asyncio.create_task(self._heartbeat(client_id, id)),
        )

        self.active_connections[client_id][id] = connection_data

        return connection_data

    async def disconnect(self, client_id: str, websocket: WebSocket):
        if client_id not in self.active_connections:
            return

        connection_to_remove = None
        for connection in list(self.active_connections[client_id].values()):
            if connection.ws == websocket:
                connection_to_remove = connection
                logger.info(f"Client {client_id} disconnected")
                break

        if connection_to_remove is not None:
            await self._remove_connection(client_id, connection_to_remove)

    async def send_message(
        self,
        client_id: str,
        conn_id: str | uuid.UUID | None = None,
        message: Message | None = None,
    ):
        if message is None:
            return

        payload = (
            message.model_dump() if hasattr(message, "model_dump") else message.dict()
        )
        if not conn_id:
            connections = list(self.active_connections.get(client_id, {}).values())
            dead_connections: List[ConnectionData] = []
            for connection in connections:
                try:
                    await connection.ws.send_json(payload)
                except Exception as e:
                    logger.warning(
                        f"Failed to send WS message to client {client_id} conn {connection.id}: {e}"
                    )
                    dead_connections.append(connection)

            for dead in dead_connections:
                await self._remove_connection(client_id, dead)
        else:
            connection = self._get_connection(client_id, conn_id)
            if connection:
                try:
                    await connection.ws.send_json(payload)
                except Exception as e:
                    logger.warning(
                        f"Failed to send WS message to client {client_id} conn {connection.id}: {e}"
                    )
                    await self._remove_connection(client_id, connection)
