"""The endpoint transcoding the methods of a service of protobuf to HTTP."""

__all__ = ("BaseStarletteProtobufEndpoint", "StarletteProtobufRpc")

import abc
import json
import typing as t
from dataclasses import dataclass

from google.protobuf import json_format, message_factory
from google.protobuf.descriptor import FieldDescriptor
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.routing import Route

from ingot_starlette.starlette import StarletteEndpoint

from .rules import HttpRule, get_http_rule

if t.TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterator

    from google.protobuf.descriptor import Descriptor, MethodDescriptor
    from google.protobuf.message import Message
    from starlette.requests import Request
    from starlette.responses import Response
    from starlette.routing import BaseRoute


@dataclass(frozen=True, slots=True, kw_only=True)
class StarletteProtobufRpc:
    """
    A method of a service of protobuf and its handler over HTTP: the
    request, its message, and the request of Starlette, for what the call
    bears, to the reply, its message.
    """

    method: "MethodDescriptor"
    handler: "Callable[[t.Any, Request], Awaitable[Message]]"


class BaseStarletteProtobufEndpoint(StarletteEndpoint):
    """
    The endpoint of the methods of services of protobuf over HTTP, of JSON,
    as their contract tells: the routes of the annotations
    ``google.api.http`` of its methods, :meth:`_iter_rpcs`, each to its
    handler; the request the canonical JSON of its message, of proto3, the
    fields of its names, the body ``*`` of the rule, the variables of its
    path and the query the rest; the reply the same, its fields of no
    presence given too, :attr:`IS_PRINTING_DEFAULTS`. A request not of its
    message, a field unknown, a value of another type, is refused by 400::

        class EchoEndpoint(BaseStarletteProtobufEndpoint):
            @t.override
            def _iter_rpcs(self):
                yield StarletteProtobufRpc(method=SEND_ECHO, handler=self.send)

            async def send(self, message, request):
                return echo_pb2.SendEchoResponse(text=message.text)

    An exception of a handler goes on to the policies of its subtree. Only a
    method of one request and one reply is transcoded, of a rule of a
    variable a field, a body ``*`` or none: the routes are built of what is
    taken, or refused by a ``TypeError``.
    """

    IS_PRINTING_DEFAULTS: t.ClassVar[bool] = True

    @t.final
    @t.override
    def _iter_routes(self) -> "Iterator[BaseRoute]":
        for rpc in self._iter_rpcs():
            method = rpc.method
            rule = get_http_rule(method)
            if rule is None:
                raise TypeError(f"{method.full_name}: no option google.api.http")
            if method.client_streaming or method.server_streaming:
                raise TypeError(f"{method.full_name}: no transcoding of a stream")
            yield Route(
                rule.path,
                self._create_endpoint(rpc, rule),
                methods=[rule.verb],
                name=method.name,
            )

    @abc.abstractmethod
    def _iter_rpcs(self) -> "Iterator[StarletteProtobufRpc]":
        """The methods transcoded and their handlers."""
        raise NotImplementedError

    @t.final
    def _create_endpoint(
        self, rpc: StarletteProtobufRpc, rule: HttpRule
    ) -> "Callable[[Request], Awaitable[Response]]":
        request_class = message_factory.GetMessageClass(rpc.method.input_type)

        async def endpoint(request: "Request") -> "Response":
            message = request_class()
            descriptor = t.cast("Descriptor", message.DESCRIPTOR)
            name = descriptor.name
            try:
                if rule.body == "*":
                    data = _read_body(await request.body())
                else:
                    data = _read_query(request, rule, descriptor)
                json_format.ParseDict(data, message)
                json_format.ParseDict(_read_path(request, descriptor), message)
            except (ValueError, json_format.ParseError) as error:
                raise HTTPException(400, f"not a {name}: {error}") from None
            reply = await rpc.handler(message, request)
            return JSONResponse(
                json_format.MessageToDict(
                    reply,
                    preserving_proto_field_name=True,
                    always_print_fields_with_no_presence=self.IS_PRINTING_DEFAULTS,
                )
            )

        return endpoint


def _read_body(body: bytes) -> dict[str, t.Any]:
    try:
        data = json.loads(body or b"{}")
    except RecursionError:
        raise ValueError("nested too deep") from None
    if not isinstance(data, dict):
        raise ValueError("not an object")
    # protobuf tells a value it refuses whole, in a time of the square of its
    # depth: 100 KB of brackets held the event loop for half a second
    level: list[t.Any] = [data]
    for _ in range(_MAX_DEPTH):
        level = [
            value
            for parent in level
            for value in (parent.values() if isinstance(parent, dict) else parent)
            if isinstance(value, (dict, list))
        ]
        if not level:
            return data
    raise ValueError("nested too deep")


def _read_path(request: "Request", descriptor: "Descriptor") -> dict[str, t.Any]:
    return {
        name: _read_value(descriptor.fields_by_name.get(name), value)
        for name, value in request.path_params.items()
    }


def _read_query(
    request: "Request", rule: HttpRule, descriptor: "Descriptor"
) -> dict[str, t.Any]:
    # a field by its name or that of its JSON, a repeated one given again,
    # a=1&a=2; the variables of the path win
    fields = {field.json_name: field for field in descriptor.fields}
    fields.update(descriptor.fields_by_name)
    query: dict[str, t.Any] = {}
    for key in request.query_params:
        field = fields.get(key)
        if field is not None and field.name in rule.variables:
            continue
        values = [
            _read_value(field, value) for value in request.query_params.getlist(key)
        ]
        is_list = len(values) > 1 or (field is not None and field.is_repeated)
        query[key] = values if is_list else values[0]
    return query


def _read_value(field: FieldDescriptor | None, value: str) -> t.Any:
    # a bool of JSON is a literal, of a URL a string
    if field is not None and field.type == FieldDescriptor.TYPE_BOOL:
        return _BOOLS.get(value, value)
    return value


_MAX_DEPTH: t.Final = 100  # that of the messages json_format takes
_BOOLS: t.Final = {"true": True, "false": False}
