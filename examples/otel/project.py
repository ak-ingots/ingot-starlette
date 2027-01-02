"""
The projects of the echo over Starlette, one application: that of its
commands pushes the metrics, as a command ends before Prometheus comes; that
of its web server, of ASGI alone, inherits it and gives them to Prometheus by
a route, ``GET /metrics``.
"""

__all__ = ("EchoProject", "EchoWebProject")

from ingot_otel import OTelProject
from ingot_otel.contrib.otlp.grpc import OTelOtlpGrpcUnit
from ingots.puer import Slot

from ingot_starlette import StarletteProject

from echo import EchoUnit
from extensions.cli import EchoCliUnit
from extensions.logging import EchoLoggingUnit
from extensions.otel import EchoWebOTelUnit
from extensions.settings import EchoSettingsUnit
from extensions.starlette import EchoStarletteUnit


class EchoProject(StarletteProject, OTelProject):
    env_configs_prefix = "APP"
    settings = Slot(EchoSettingsUnit)
    logging = Slot(EchoLoggingUnit)
    cli = Slot(EchoCliUnit)
    otel = Slot(OTelOtlpGrpcUnit)
    starlette = Slot(EchoStarletteUnit)
    echo = Slot(EchoUnit)


class EchoWebProject(EchoProject):
    otel = Slot(EchoWebOTelUnit)
