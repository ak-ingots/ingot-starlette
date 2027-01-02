"""The commands of the application: ``python . echo send <text>``."""

__all__ = ("EchoCliUnit",)

import argparse
import typing as t
from dataclasses import dataclass

from ingots.defaults.cli import BaseOperationCommand, CliUnit, CommandsUnit
from ingots.puer import Slot

if t.TYPE_CHECKING:
    from ingots.puer import BoundFactory

    from echo import SendEchoOperation
    from project import EchoProject


@dataclass(frozen=True, slots=True)
class SendEchoCliArgs:
    text: str


class SendEchoCommand(BaseOperationCommand[str, str]):
    """Runs the operation the endpoint runs: nothing here of the telemetry."""

    cli_description = "Echoes a text."
    cli_args: SendEchoCliArgs
    project: "EchoProject"

    @t.override
    @classmethod
    def _cli_prepare_parser(cls, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("text")

    @t.override
    @classmethod
    def _cli_build_args(cls, namespace: argparse.Namespace) -> SendEchoCliArgs:
        return SendEchoCliArgs(namespace.text)

    @t.override
    def _get_operation(self) -> "BoundFactory[SendEchoOperation]":
        return self.project.echo.op_send

    @t.override
    async def _run(self) -> None:
        print(await self.run_operation(self.cli_args.text))


class EchoCommandsUnit(CommandsUnit):
    cli_description = "The echo."

    send = Slot(SendEchoCommand)


class EchoCliUnit(CliUnit):
    echo = Slot(EchoCommandsUnit)
