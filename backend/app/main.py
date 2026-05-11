from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles


@dataclass
class Room:
    content: str = ""
    clients: set[WebSocket] = field(default_factory=set)


class ClipboardHub:
    def __init__(self) -> None:
        self._rooms: dict[str, Room] = {}
        self._lock = asyncio.Lock()

    async def connect(self, token: str, websocket: WebSocket) -> str:
        await websocket.accept()
        async with self._lock:
            room = self._rooms.setdefault(token, Room())
            room.clients.add(websocket)
            return room.content

    async def disconnect(self, token: str, websocket: WebSocket) -> None:
        async with self._lock:
            room = self._rooms.get(token)
            if room is None:
                return

            room.clients.discard(websocket)
            if not room.clients and room.content == "":
                self._rooms.pop(token, None)

    async def update(self, token: str, websocket: WebSocket, content: str) -> None:
        async with self._lock:
            room = self._rooms.setdefault(token, Room())
            room.content = content
            recipients = [client for client in room.clients if client is not websocket]

        if recipients:
            await self._broadcast(recipients, {"type": "snapshot", "content": content})

    async def _broadcast(self, recipients: list[WebSocket], payload: dict[str, Any]) -> None:
        send_results = await asyncio.gather(
            *(client.send_json(payload) for client in recipients),
            return_exceptions=True,
        )

        stale_clients = [
            client
            for client, result in zip(recipients, send_results, strict=True)
            if isinstance(result, Exception)
        ]

        if stale_clients:
            async with self._lock:
                for room in self._rooms.values():
                    for client in stale_clients:
                        room.clients.discard(client)


app = FastAPI(title="LocalClipboard")
hub = ClipboardHub()
static_dir = Path(
    os.environ.get(
        "LOCALCLIPBOARD_STATIC_DIR",
        Path(__file__).resolve().parents[2] / "frontend" / "dist",
    )
)
index_file = static_dir / "index.html"

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.websocket("/ws/{token:path}")
async def websocket_clipboard(websocket: WebSocket, token: str) -> None:
    if not token.strip():
        await websocket.close(code=1008)
        return

    snapshot = await hub.connect(token, websocket)
    await websocket.send_json({"type": "snapshot", "content": snapshot})

    try:
        while True:
            message = await websocket.receive_json()
            if message.get("type") != "update":
                continue

            content = message.get("content", "")
            if not isinstance(content, str):
                continue

            await hub.update(token, websocket, content)
    except WebSocketDisconnect:
        pass
    finally:
        await hub.disconnect(token, websocket)


if index_file.exists():
    assets_dir = static_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/", include_in_schema=False)
    async def serve_index() -> FileResponse:
        return FileResponse(index_file)

    @app.get("/{path:path}", include_in_schema=False)
    async def serve_spa(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(status_code=404)
        return FileResponse(index_file)
