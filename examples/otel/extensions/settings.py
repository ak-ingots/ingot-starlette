"""The settings of the application: the configs of both addons and its own."""

__all__ = ("EchoConfigs", "EchoSettingsUnit")

from ingot_otel.settings import OTelConfigs, OTelSettingsUnit
from ingots.puer import Slot

from ingot_starlette.contrib.otel import StarletteOTelConfigs
from ingot_starlette.settings import StarletteSettingsUnit


class EchoConfigs(StarletteOTelConfigs, OTelConfigs):
    pass


class EchoSettingsUnit(StarletteSettingsUnit, OTelSettingsUnit):
    configs = Slot(EchoConfigs)
