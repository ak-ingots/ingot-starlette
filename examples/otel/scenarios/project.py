"""The project of the scenarios: a client of the servers and of Prometheus."""

from ingots.defaults.settings import SettingsUnit
from ingots.defaults.settings.configs import Configs, IntConfig
from ingots.puer import Slot
from ingots.testing import TestingProject


class ScenariosConfigs(Configs):
    # as compose publishes them
    APP_PORT = IntConfig(8072)
    PROMETHEUS_PORT = IntConfig(8074)


class ScenariosSettingsUnit(SettingsUnit):
    configs = Slot(ScenariosConfigs)


class ScenariosProject(TestingProject):
    env_configs_prefix = "OTEL_TEST"
    settings = Slot(ScenariosSettingsUnit)
