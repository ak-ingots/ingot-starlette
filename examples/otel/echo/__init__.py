"""The echo, the domain of the application: an operation, anyone may run it."""

__all__ = ("EchoUnit", "SendEchoOperation")

import typing as t

from ingots.defaults.operations import BaseOperation, OperationMetadata, Permissions
from ingots.puer import Factory, Unit


class SendEchoOperation(BaseOperation[str, str]):
    @t.override
    def _get_permissions(self) -> Permissions:
        return Permissions()

    @t.override
    async def _run(self, parameters: str, metadata: OperationMetadata) -> str:
        return parameters


class EchoUnit(Unit):
    op_send = Factory(SendEchoOperation)
