"""The middleware telling the duration of each request."""

__all__ = ("StarletteDurationMiddleware",)

import time
import typing as t

from opentelemetry.semconv.attributes.error_attributes import ERROR_TYPE
from opentelemetry.semconv.attributes.http_attributes import (
    HTTP_REQUEST_METHOD,
    HTTP_RESPONSE_STATUS_CODE,
    HTTP_ROUTE,
)
from opentelemetry.semconv.attributes.url_attributes import URL_SCHEME
from starlette.routing import Host, Mount, Route

from .attrs import HttpMethod, StarletteRequestOTelAttrs

if t.TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from ingot_otel.metrics import OTelHistogram
    from starlette.routing import BaseRoute
    from starlette.types import ASGIApp, Message, Receive, Scope, Send

_METHODS: t.Final[frozenset[str]] = frozenset(t.get_args(HttpMethod.__value__))


class StarletteDurationMiddleware:
    """
    Tells ``duration`` the seconds of each request of HTTP, from its start to
    the end of its response, what runs in the background after it left out.
    """

    def __init__(
        self,
        app: "ASGIApp",
        duration: "OTelHistogram[StarletteRequestOTelAttrs]",
    ) -> None:
        self._app = app
        self._duration = duration
        self._templates: dict[int, str] = {}

    async def __call__(self, scope: "Scope", receive: "Receive", send: "Send") -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        started = time.perf_counter()
        if not self._templates:
            # before the call: a mounted application takes the place of ``app``
            self._templates = dict(_iter_templates(scope["app"].routes))
        status: int | None = None
        is_told = False

        def tell(error_type: str | None = None) -> None:
            nonlocal is_told
            is_told = True
            attrs = self._get_attrs(scope, status, error_type)
            self._duration.record(time.perf_counter() - started, attrs)

        async def send_observed(message: "Message") -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)
            if message["type"] == "http.response.pathsend" or (
                message["type"] == "http.response.body" and not message.get("more_body")
            ):
                tell()

        try:
            await self._app(scope, receive, send_observed)
        except Exception as error:
            if not is_told:
                # Starlette answers it, outside this middleware, if none began
                status = status or 500
                tell(type(error).__qualname__)
            raise
        finally:
            if not is_told:  # the call is cancelled
                tell()

    def _get_attrs(
        self, scope: "Scope", status: int | None, error_type: str | None
    ) -> StarletteRequestOTelAttrs:
        method = scope["method"]
        attrs: StarletteRequestOTelAttrs = {
            HTTP_REQUEST_METHOD: method if method in _METHODS else "_OTHER",
            URL_SCHEME: "https" if scope["scheme"] == "https" else "http",
        }
        if (template := self._get_template(scope)) is not None:
            attrs[HTTP_ROUTE] = template
        if status is not None:
            attrs[HTTP_RESPONSE_STATUS_CODE] = status
            if error_type is None and status >= 500:
                error_type = str(status)
        if error_type is not None:
            attrs[ERROR_TYPE] = error_type
        return attrs

    def _get_template(self, scope: "Scope") -> str | None:
        # none for a path no route takes: the route is the mount then
        return self._templates.get(id(scope.get("route")))


def _iter_templates(
    routes: "Iterable[BaseRoute]", prefix: str = ""
) -> "Iterator[tuple[int, str]]":
    # A route knows the part of its own alone, and the path of its mounts is
    # told filled in, ``/shops/1``. By the id: a route has no hash.
    for route in routes:
        if isinstance(route, Mount):
            yield from _iter_templates(route.routes, prefix + route.path)
        elif isinstance(route, Host):
            yield from _iter_templates(route.routes, prefix)
        elif isinstance(route, Route):
            yield id(route), prefix + route.path
