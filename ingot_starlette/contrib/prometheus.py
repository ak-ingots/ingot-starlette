"""
The metrics for Prometheus by a route of the application, of the extra
``prometheus``: an endpoint giving those of ingot-otel.
"""

__all__ = ("StarlettePrometheusEndpoint", "StarlettePrometheusPagesUnit")

import typing as t

from ingot_otel.contrib.prometheus import OTelPrometheusExporter
from ingots.puer import Slot
from prometheus_client.exposition import choose_encoder
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from ingot_starlette.starlette import StarletteEndpoint, StarlettePagesUnit

if t.TYPE_CHECKING:
    from collections.abc import Iterator

    from ingot_otel import OTelProject
    from starlette.routing import BaseRoute


class StarlettePrometheusEndpoint(StarletteEndpoint):
    """
    ``GET /metrics``, under the path of the unit that routes to it: the
    metrics of the :class:`~ingot_otel.contrib.prometheus.OTelPrometheusExporter`
    of the project, which fails to start with another exporter. Open to
    whoever reaches the application: close the path in the proxy in front of
    it. For one worker: of several, each answers by its own metrics.
    """

    project: "OTelProject"

    async def get(self, request: Request) -> Response:
        encode, content_type = choose_encoder(request.headers.get("accept", ""))
        registry = OTelPrometheusExporter.get_from(self.project).registry
        # the more series, the longer: not in the loop of the requests
        content = await run_in_threadpool(encode, registry)
        return Response(content, headers={"content-type": content_type})

    @t.override
    def _iter_routes(self) -> "Iterator[BaseRoute]":
        OTelPrometheusExporter.get_from(self.project)  # fails now, not at a scrape
        yield Route("/metrics", self.get)


class StarlettePrometheusPagesUnit(StarlettePagesUnit):
    """
    The pages with ``GET /metrics``, :class:`StarlettePrometheusEndpoint` in
    their slot :attr:`metrics`. A subclass adds its own routes after those of
    ``super()._iter_routes()``, so that none of them takes the path.
    """

    metrics = Slot(StarlettePrometheusEndpoint)

    @t.override
    def _iter_routes(self) -> "Iterator[BaseRoute]":
        yield from self.metrics.get_routes()
        yield from super()._iter_routes()
