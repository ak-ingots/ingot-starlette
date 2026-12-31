"""
The requests measured by OpenTelemetry, by the extra ``otel``: the Starlette
unit with the duration of each, of the semantic conventions of HTTP, and the
config of its buckets.
"""

__all__ = (
    "StarletteOTelConfigs",
    "StarletteOTelUnit",
    "StarletteRequestOTelAttrs",
)

import typing as t

from ingot_otel import OTelHistogramSlot
from opentelemetry.semconv.metrics.http_metrics import HTTP_SERVER_REQUEST_DURATION
from starlette.middleware import Middleware

from ingot_starlette.starlette import StarletteUnit

from .attrs import StarletteRequestOTelAttrs
from .middleware import StarletteDurationMiddleware
from .settings import StarletteOTelConfigs

if t.TYPE_CHECKING:
    from collections.abc import Iterator


class StarletteOTelUnit(StarletteUnit):
    """
    The Starlette unit telling the duration of each request, by the outermost
    middleware of those of :meth:`_iter_middleware`: a subclass adding its
    own yields those of its base first. A WebSocket is not told. The project
    joins ``OTelProject``, its configs :class:`StarletteOTelConfigs`.
    """

    mt_request_duration = OTelHistogramSlot(
        HTTP_SERVER_REQUEST_DURATION,
        StarletteRequestOTelAttrs,
        buckets=StarletteOTelConfigs.STARLETTE_OTEL_DURATION_BUCKETS,
        unit="s",
        description="Duration of HTTP server requests.",
    )

    @t.override
    def _iter_middleware(self) -> "Iterator[Middleware]":
        yield Middleware(StarletteDurationMiddleware, duration=self.mt_request_duration)
        yield from super()._iter_middleware()
