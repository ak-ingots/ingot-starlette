"""
Starlette in the application: the API with the echo, the requests measured,
and the pages with ``GET /metrics``. The commands build no routes.
"""

__all__ = ("EchoStarletteUnit",)

import typing as t

from ingots.puer import Slot
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from ingot_starlette.contrib.otel import StarletteOTelUnit
from ingot_starlette.contrib.prometheus import StarlettePrometheusPagesUnit
from ingot_starlette.starlette import (
    StarletteApiUnit,
    StarletteEndpoint,
)

if t.TYPE_CHECKING:
    from collections.abc import Iterator

    from starlette.routing import BaseRoute

    from project import EchoProject


class EchoEndpoint(StarletteEndpoint):
    """``GET /echo/{text}``, ``{"text": ...}``."""

    project: "EchoProject"

    async def send(self, request: Request) -> Response:
        starlette, echo = self.project.starlette, self.project.echo
        text = request.path_params["text"]
        text = await starlette.run_operation(echo.op_send, text, request)
        return JSONResponse({"text": text})

    @t.override
    def _iter_routes(self) -> "Iterator[BaseRoute]":
        yield Route("/echo/{text}", self.send)


class EchoApiUnit(StarletteApiUnit):
    echo = Slot(EchoEndpoint)

    @t.override
    def _iter_routes(self) -> "Iterator[BaseRoute]":
        yield from self.echo.get_routes()


class EchoStarletteUnit(StarletteOTelUnit):
    api = Slot(EchoApiUnit)
    pages = Slot(StarlettePrometheusPagesUnit)
