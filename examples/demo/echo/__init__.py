"""
The echo, the domain of the application: its operations, anyone may run
them, of no transport; Starlette, gRPC or a command run them alike.
"""

__all__ = ("EchoUnit",)

from ingots.puer import Factory, Unit

from .operations import FailEchoOperation, SendEchoOperation, TicksOperation


class EchoUnit(Unit):
    op_send = Factory(SendEchoOperation)
    op_fail = Factory(FailEchoOperation)
    op_ticks = Factory(TicksOperation)
