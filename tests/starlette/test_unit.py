"""The Starlette unit: its subtrees, and the caller its operations run for."""

import json
import typing as t
import unittest

from ingots.defaults.operations import (
    BaseOperation,
    Caller,
    OperationMetadata,
    Permissions,
)
from ingots.puer import Factory, Slot, Unit
from starlette.requests import HTTPConnection, Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route

from ingot_starlette import StarletteProject
from ingot_starlette.starlette import (
    StarletteApiUnit,
    StarletteCallers,
    StarletteUnit,
    StarletteWebSocketsUnit,
)
from ingot_starlette.starlette.websockets import (
    BaseStarletteWebSocketResource,
    StarletteWebSocketRoute,
)

from ..serving import WebSocketClient, create_runner, serving

if t.TYPE_CHECKING:
    from collections.abc import Iterator

    from starlette.routing import BaseRoute


class WhoAmIOperation(BaseOperation[None, str]):
    @t.override
    def _get_permissions(self) -> Permissions:
        return Permissions()

    @t.override
    async def _run(self, parameters: None, metadata: OperationMetadata) -> str:
        return metadata.caller.uid


class UsersUnit(Unit):
    op_who_am_i = Factory(WhoAmIOperation)


class UsersApiUnit(StarletteApiUnit):
    project: "UsersProject"

    async def tell(self, request: Request) -> Response:
        run = self.project.starlette.run_operation
        uid = await run(self.project.users.op_who_am_i, None, request)
        return PlainTextResponse(uid)

    @t.override
    def _iter_routes(self) -> "Iterator[BaseRoute]":
        yield Route("/me", self.tell)


class MeResource(BaseStarletteWebSocketResource):
    project: "UsersProject"

    @t.override
    async def _receive(self, message: t.Any) -> None:
        uid = await self.run_operation(self.project.users.op_who_am_i, None)
        await self.send([uid, self.caller.uid])


class UsersWebSocketsUnit(StarletteWebSocketsUnit):
    me = Factory(MeResource)

    @t.override
    def _iter_routes(self) -> "Iterator[BaseRoute]":
        yield StarletteWebSocketRoute("/me", self.me)


class CountingCallers(StarletteCallers):
    """Tells a caller by a header, and how many were told."""

    count = 0

    @t.override
    async def _get_caller(self, connection: HTTPConnection) -> Caller:
        self.count += 1
        return Caller(uid=f"{connection.headers['x-user']}-{self.count}")


class UsersStarletteUnit(StarletteUnit):
    callers = Slot(CountingCallers)
    api = Slot(UsersApiUnit)
    ws = Slot(UsersWebSocketsUnit)


class UsersProject(StarletteProject):
    starlette = Slot(UsersStarletteUnit)
    users = Slot(UsersUnit)


class AnonymousStarletteUnit(StarletteUnit):
    api = Slot(UsersApiUnit)


class AnonymousProject(StarletteProject):
    starlette = Slot(AnonymousStarletteUnit)
    users = Slot(UsersUnit)


class CallersTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_an_operation_runs_for_the_caller_of_its_request(self) -> None:
        async with serving(create_runner(UsersProject)) as client:
            for user, uid in (("ann", "ann-1"), ("bob", "bob-2")):
                response = await client.get("/api/me", headers={"x-user": user})
                self.assertEqual(response.text, uid)

    async def test_a_websocket_is_of_the_caller_of_its_handshake(self) -> None:
        runner = create_runner(UsersProject)
        async with serving(runner):
            for user, uid in (("ann", "ann-1"), ("bob", "bob-2")):
                ws = WebSocketClient(runner, "/ws/me", headers={"x-user": user})
                self.assertEqual((await ws.receive())["type"], "websocket.accept")
                for _ in range(2):
                    ws.send("{}")
                    message = await ws.receive()
                    self.assertEqual(json.loads(message["text"]), [uid, uid])
                ws.leave()
                await ws.wait_served()

    async def test_a_request_telling_no_one_is_anonymous(self) -> None:
        async with serving(create_runner(AnonymousProject)) as client:
            self.assertEqual((await client.get("/api/me")).text, "anonymous")


class SubtreesTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_what_no_route_takes_is_not_found_in_the_form_of_its_subtree(
        self,
    ) -> None:
        async with serving(create_runner(StarletteProject)) as client:
            for path, content_type in (
                ("/", "text/html; charset=utf-8"),
                ("/apiary", "text/html; charset=utf-8"),
                ("/api/", "application/problem+json"),
                ("/api/nope", "application/problem+json"),
            ):
                with self.subTest(path):
                    response = await client.get(path)
                    self.assertEqual(response.status_code, 404)
                    self.assertEqual(response.headers["content-type"], content_type)

    async def test_the_routes_are_named_under_their_subtree(self) -> None:
        runner = create_runner(UsersProject)
        async with serving(runner):
            self.assertEqual(runner.url_path_for("api:tell"), "/api/me")
            self.assertEqual(runner.url_path_for("ws:MeResource"), "/ws/me")
