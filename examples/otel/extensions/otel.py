"""OpenTelemetry of the web server: its metrics are pulled, its traces pushed."""

__all__ = ("EchoWebOTelUnit",)

from ingot_otel.contrib.otlp.grpc import OTelOtlpGrpcUnit
from ingot_otel.contrib.prometheus import OTelPrometheusExporter
from ingots.puer import Slot


class EchoWebOTelUnit(OTelOtlpGrpcUnit):
    metrics_exporter = Slot(OTelPrometheusExporter)
