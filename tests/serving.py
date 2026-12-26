"""An application of ASGI served in the loop of a test, every wait bounded."""

import asyncio
import contextlib
import typing as t

import httpx
from ingots.defaults.cli import ProjectCliArgs
from ingots.testing import FIXTURE_CONFIGS

from ingot_starlette import StarletteProject
from ingot_starlette.runner import StarletteRunner

if t.TYPE_CHECKING:
    from collections.abc import AsyncIterator, Mapping

    from starlette.types import ASGIApp, Message

TIMEOUT: t.Final = 5


def create_runner(cls: type[StarletteProject], **configs: str) -> StarletteRunner:
    args = ProjectCliArgs(configs=tuple({**FIXTURE_CONFIGS, **configs}.items()))
    return StarletteRunner(cls, args)


@contextlib.asynccontextmanager
async def serving(app: "ASGIApp") -> "AsyncIterator[httpx.AsyncClient]":
    """
    The application from its startup to its shutdown, and a client of it. A
    startup that fails must tell the server and raise: its error is raised.
    """
    to_app: "asyncio.Queue[Message]" = asyncio.Queue()
    from_app: "asyncio.Queue[Message]" = asyncio.Queue()
    lifespan = asyncio.ensure_future(
        app({"type": "lifespan"}, to_app.get, from_app.put)
    )
    async with asyncio.timeout(TIMEOUT):
        await to_app.put({"type": "lifespan.startup"})
        if (await from_app.get())["type"] != "lifespan.startup.complete":
            await lifespan
    try:
        async with httpx.AsyncClient(
            transport=BoundedTransport(app, raise_app_exceptions=False),
            base_url="http://testserver",
        ) as client:
            yield client
    finally:
        async with asyncio.timeout(TIMEOUT):
            await to_app.put({"type": "lifespan.shutdown"})
            await from_app.get()
            await lifespan


class BoundedTransport(httpx.ASGITransport):
    @t.override
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        async with asyncio.timeout(TIMEOUT):
            return await super().handle_async_request(request)


class WebSocketClient:
    """
    A WebSocket to the application, by the messages of ASGI:
    :attr:`task` is what serves it.
    """

    def __init__(
        self,
        app: "ASGIApp",
        path: str,
        *,
        query: str = "",
        headers: "Mapping[str, str]" = {},
    ) -> None:
        self._to_app: "asyncio.Queue[Message]" = asyncio.Queue()
        self._from_app: "asyncio.Queue[Message]" = asyncio.Queue()
        scope = {
            "type": "websocket",
            "scheme": "ws",
            "path": path,
            "query_string": query.encode(),
            "headers": [
                (name.encode(), value.encode())
                for name, value in {"host": "testserver", **headers}.items()
            ],
            "extensions": {"websocket.http.response": {}},
        }
        self._to_app.put_nowait({"type": "websocket.connect"})
        self.task = asyncio.ensure_future(
            app(scope, self._to_app.get, self._from_app.put)
        )

    def send(self, data: str | bytes) -> None:
        kind = "text" if isinstance(data, str) else "bytes"
        self._to_app.put_nowait({"type": "websocket.receive", kind: data})

    def leave(self) -> None:
        self._to_app.put_nowait({"type": "websocket.disconnect", "code": 1001})

    async def receive(self) -> "Message":
        async with asyncio.timeout(TIMEOUT):
            return await self._from_app.get()

    async def wait_served(self) -> None:
        async with asyncio.timeout(TIMEOUT):
            await self.task

    def is_silent(self) -> bool:
        """Whether the application sent nothing not received yet."""
        return self._from_app.empty()
