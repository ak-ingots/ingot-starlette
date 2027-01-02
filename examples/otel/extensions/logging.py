"""The logging of the application: the loggers of both addons and its own."""

__all__ = ("EchoLoggingUnit",)

import typing as t

from ingot_otel.logging import OTelLoggingUnit

from ingot_starlette.logging import StarletteLoggingUnit

if t.TYPE_CHECKING:
    from project import EchoProject


class EchoLoggingUnit(StarletteLoggingUnit, OTelLoggingUnit):
    project: "EchoProject"
