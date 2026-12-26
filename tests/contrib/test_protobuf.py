"""The transcoding of the services of protobuf to HTTP, of JSON."""

import itertools
import typing as t
import unittest

from google.api import annotations_pb2, http_pb2
from google.protobuf import descriptor_pb2, descriptor_pool
from google.rpc import code_pb2
from ingots.puer import Slot
from starlette.requests import Request

from ingot_starlette import StarletteProject
from ingot_starlette.contrib.protobuf import (
    BaseStarletteProtobufEndpoint,
    HttpRule,
    StarletteProtobufRpc,
    get_http_rule,
    get_http_status,
)
from ingot_starlette.starlette import StarletteApiUnit, StarletteUnit

from ..proto import echo_pb2
from ..serving import create_runner, serving

if t.TYPE_CHECKING:
    from collections.abc import Iterator

    from google.protobuf.descriptor import MethodDescriptor
    from starlette.routing import BaseRoute


class EchoEndpoint(BaseStarletteProtobufEndpoint):
    METHODS: t.ClassVar = echo_pb2.DESCRIPTOR.services_by_name["Echo"].methods_by_name

    async def send(
        self, message: echo_pb2.SendEchoRequest, request: Request
    ) -> echo_pb2.SendEchoResponse:
        reply = echo_pb2.SendEchoResponse(text=message.text, times=message.times * 2)
        if message.HasField("at"):
            reply.at.CopyFrom(message.at)
        return reply

    async def get(
        self, message: echo_pb2.GetEchoRequest, request: Request
    ) -> echo_pb2.SendEchoResponse:
        text = message.text.upper() if message.loud else message.text
        return echo_pb2.SendEchoResponse(text=text)

    async def list(
        self, message: echo_pb2.ListEchoesRequest, request: Request
    ) -> echo_pb2.ListEchoesResponse:
        texts = [f"{message.filter}{suffix}" for suffix in message.suffixes]
        return echo_pb2.ListEchoesResponse(texts=texts, total_size=message.page_size)

    @t.override
    def _iter_rpcs(self) -> "Iterator[StarletteProtobufRpc]":
        methods = self.METHODS
        yield StarletteProtobufRpc(method=methods["SendEcho"], handler=self.send)
        yield StarletteProtobufRpc(method=methods["SetEcho"], handler=self.send)
        yield StarletteProtobufRpc(method=methods["GetEcho"], handler=self.get)
        yield StarletteProtobufRpc(method=methods["ListEchoes"], handler=self.list)


class EchoApiUnit(StarletteApiUnit):
    echo = Slot(EchoEndpoint)

    @t.override
    def _iter_routes(self) -> "Iterator[BaseRoute]":
        yield from self.echo.get_routes()


class EchoStarletteUnit(StarletteUnit):
    api = Slot(EchoApiUnit)


class EchoProject(StarletteProject):
    starlette = Slot(EchoStarletteUnit)


class TranscodingTestCase(unittest.IsolatedAsyncioTestCase):
    @t.override
    async def asyncSetUp(self) -> None:
        self.client = await self.enterAsyncContext(serving(create_runner(EchoProject)))

    async def test_the_body_is_the_request_the_reply_canonical_json(self) -> None:
        for body, reply in (
            (
                b'{"text": "hi", "times": "21", "at": "2026-11-21T10:00:00Z"}',
                {"text": "hi", "times": "42", "at": "2026-11-21T10:00:00Z"},
            ),
            (b"{}", {"text": "", "times": "0"}),  # what has no presence is given
            (b"", {"text": "", "times": "0"}),
        ):
            with self.subTest(body):
                response = await self.client.post(
                    "/api/v1/echoes:send",
                    content=body,
                    headers={"content-type": "application/json"},
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), reply)

    async def test_the_path_and_the_query_are_the_request(self) -> None:
        for url, reply in (
            ("/echoes/hi", {"text": "hi", "times": "0"}),
            ("/echoes/hi?loud=true", {"text": "HI", "times": "0"}),
            ("/echoes/hi?loud=false", {"text": "hi", "times": "0"}),
            ("/echoes/hi?text=other", {"text": "hi", "times": "0"}),  # the path wins
            (
                "/echoes?page_size=7&filter=e&suffixes=a&suffixes=b",
                {"texts": ["ea", "eb"], "total_size": 7},
            ),
        ):
            with self.subTest(url):
                response = await self.client.get(f"/api/v1{url}")
                self.assertEqual(response.json(), reply)

    async def test_the_path_wins_over_the_body(self) -> None:
        response = await self.client.put(
            "/api/v1/echoes/hi", json={"text": "other", "times": 1}
        )
        self.assertEqual(response.json(), {"text": "hi", "times": "2"})

    async def test_a_request_not_of_its_message_is_refused(self) -> None:
        for content, told in (
            (b"not json", "Expecting value"),
            (b'"\xff"', "can't decode"),
            (b"[]", "not an object"),
            (b"[" * 100_000, "nested too deep"),
            (b'{"nope": 1}', "nope"),
            (b'{"times": "many"}', "times"),
        ):
            with self.subTest(content[:20]):
                response = await self.client.post(
                    "/api/v1/echoes:send",
                    content=content,
                    headers={"content-type": "application/json"},
                )
                self.assertEqual(response.status_code, 400)
                self.assertRegex(
                    response.json()["title"], f"^not a SendEchoRequest: .*{told}"
                )
        for query in ("page_size=x", "nope=1", "page_size=1&page_size=2"):
            with self.subTest(query):
                response = await self.client.get(f"/api/v1/echoes?{query}")
                self.assertEqual(response.status_code, 400)

    async def test_a_field_nested_too_deep_is_refused_at_every_depth(self) -> None:
        for depth in range(10_000, 80_000, 5_000):
            with self.subTest(depth):
                response = await self.client.post(
                    "/api/v1/echoes:send",
                    content=b'{"at": ' + b"[" * depth + b"]" * depth + b"}",
                    headers={"content-type": "application/json"},
                )
                self.assertEqual(response.status_code, 400)

    async def test_a_method_not_given_is_not_served(self) -> None:
        response = await self.client.post("/api/v1/echoes:hide")
        self.assertEqual(response.status_code, 404)


def build_filters() -> t.Any:
    """A service giving back its request, of a repeated field and of a bool."""
    file = descriptor_pb2.FileDescriptorProto(
        name="filters.proto",
        package="filters",
        syntax="proto3",
        dependency=["google/api/annotations.proto"],
    )
    message = file.message_type.add(name="Filters")
    field = descriptor_pb2.FieldDescriptorProto
    message.field.add(
        name="ids", number=1, type=field.TYPE_INT32, label=field.LABEL_REPEATED
    )
    message.field.add(
        name="is_on", number=2, type=field.TYPE_BOOL, label=field.LABEL_OPTIONAL
    )
    service = file.service.add(name="Service")
    for name, path in (("Query", "/query"), ("Path", "/path/{is_on}")):
        method = service.method.add(
            name=name, input_type=".filters.Filters", output_type=".filters.Filters"
        )
        method.options.Extensions[t.cast(t.Any, annotations_pb2.http)].CopyFrom(
            http_pb2.HttpRule(get=path)
        )
    pool = descriptor_pool.Default()
    pool.AddSerializedFile(file.SerializeToString())
    return pool.FindServiceByName("filters.Service")


FILTERS: t.Final = build_filters()


class FiltersEndpoint(BaseStarletteProtobufEndpoint):
    async def give_back(self, message: t.Any, request: Request) -> t.Any:
        return message

    @t.override
    def _iter_rpcs(self) -> "Iterator[StarletteProtobufRpc]":
        for method in FILTERS.methods:
            yield StarletteProtobufRpc(method=method, handler=self.give_back)


class FiltersApiUnit(StarletteApiUnit):
    filters = Slot(FiltersEndpoint)

    @t.override
    def _iter_routes(self) -> "Iterator[BaseRoute]":
        yield from self.filters.get_routes()


class FiltersStarletteUnit(StarletteUnit):
    api = Slot(FiltersApiUnit)


class FiltersProject(StarletteProject):
    starlette = Slot(FiltersStarletteUnit)


class FiltersTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_a_field_repeated_or_bool_or_named_as_in_json(self) -> None:
        async with serving(create_runner(FiltersProject)) as client:
            for url, ids, is_on in (
                ("query?ids=1", [1], False),
                ("query?ids=1&ids=2", [1, 2], False),
                ("query?isOn=true", [], True),
                ("query?is_on=true", [], True),
                ("path/true", [], True),
                ("path/true?isOn=maybe&is_on=maybe", [], True),  # the path wins
            ):
                with self.subTest(url):
                    response = await client.get(f"/api/{url}")
                    self.assertEqual(response.json(), {"ids": ids, "is_on": is_on})
            response = await client.get("/api/path/maybe")
            self.assertEqual(response.status_code, 400)


PACKAGES: t.Final = (f"rules{index}" for index in itertools.count())


def make_method(
    rule: http_pb2.HttpRule | None,
    *,
    client_streaming: bool = False,
    server_streaming: bool = False,
) -> "MethodDescriptor":
    """A method of a rule, of a file of its own: the pool keeps each name once."""
    package = next(PACKAGES)
    file = descriptor_pb2.FileDescriptorProto(
        name=f"{package}.proto",
        package=package,
        dependency=["google/api/annotations.proto"],
    )
    file.message_type.add(name="Message")
    method = file.service.add(name="Service").method.add(
        name="Call",
        input_type=f".{package}.Message",
        output_type=f".{package}.Message",
        client_streaming=client_streaming,
        server_streaming=server_streaming,
    )
    if rule is not None:
        method.options.Extensions[t.cast(t.Any, annotations_pb2.http)].CopyFrom(rule)
    pool = descriptor_pool.Default()
    pool.AddSerializedFile(file.SerializeToString())
    return pool.FindMethodByName(f"{package}.Service.Call")


class RulesTestCase(unittest.IsolatedAsyncioTestCase):
    def test_a_rule_tells_its_verb_its_path_and_its_body(self) -> None:
        path = "/v1/things/{name}"
        for rule, verb, body in (
            (http_pb2.HttpRule(get=path), "GET", ""),
            (http_pb2.HttpRule(put=path, body="*"), "PUT", "*"),
            (http_pb2.HttpRule(post=path, body="*"), "POST", "*"),
            (http_pb2.HttpRule(delete=path), "DELETE", ""),
            (http_pb2.HttpRule(patch=path, body="*"), "PATCH", "*"),
        ):
            with self.subTest(verb):
                self.assertEqual(
                    get_http_rule(make_method(rule)),
                    HttpRule(verb=verb, path=path, variables=("name",), body=body),
                )

    async def test_what_is_not_transcoded_fails_the_start(self) -> None:
        get = http_pb2.HttpRule(get="/v1/x")
        custom = http_pb2.CustomHttpPattern(kind="HEAD", path="/v1/x")
        for method, told in (
            (make_method(None), "no option google.api.http"),
            (make_method(get, client_streaming=True), "a stream"),
            (make_method(get, server_streaming=True), "a stream"),
            (make_method(http_pb2.HttpRule(custom=custom)), "custom"),
            (make_method(http_pb2.HttpRule(get="/{name=a/*}")), r"\{name=a/\*\}"),
            (make_method(http_pb2.HttpRule(get="/{book.name}")), r"\{book.name\}"),
            (make_method(http_pb2.HttpRule(post="/v1/x", body="book")), "body book"),
            (
                make_method(http_pb2.HttpRule(get="/x", additional_bindings=[get])),
                "more bindings",
            ),
        ):

            class RefusedEndpoint(EchoEndpoint):
                @t.override
                def _iter_rpcs(self) -> "Iterator[StarletteProtobufRpc]":
                    yield StarletteProtobufRpc(method=method, handler=self.send)

            class RefusedApiUnit(EchoApiUnit):
                echo = Slot(RefusedEndpoint)

            class RefusedStarletteUnit(EchoStarletteUnit):
                api = Slot(RefusedApiUnit)

            class RefusedProject(EchoProject):
                starlette = Slot(RefusedStarletteUnit)

            with self.subTest(told):
                with self.assertRaisesRegex(TypeError, f"{method.full_name}: .*{told}"):
                    async with serving(create_runner(RefusedProject)):
                        self.fail("started")


class StatusesTestCase(unittest.TestCase):
    def test_each_code_has_its_status_of_aip_193(self) -> None:
        statuses = {
            200: {"OK"},
            400: {"INVALID_ARGUMENT", "FAILED_PRECONDITION", "OUT_OF_RANGE"},
            401: {"UNAUTHENTICATED"},
            403: {"PERMISSION_DENIED"},
            404: {"NOT_FOUND"},
            409: {"ALREADY_EXISTS", "ABORTED"},
            429: {"RESOURCE_EXHAUSTED"},
            499: {"CANCELLED"},
            500: {"UNKNOWN", "INTERNAL", "DATA_LOSS"},
            501: {"UNIMPLEMENTED"},
            503: {"UNAVAILABLE"},
            504: {"DEADLINE_EXCEEDED"},
        }
        told: dict[int, set[str]] = {}
        for name, code in code_pb2.Code.items():
            told.setdefault(get_http_status(code), set()).add(name)
        self.assertEqual(told, statuses)
        self.assertEqual(get_http_status(99), 500)
