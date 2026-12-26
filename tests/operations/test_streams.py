"""The operations giving a stream: read, failed, left before its end."""

import logging
import typing as t

from ingots.defaults import Project
from ingots.defaults.operations import Caller, OperationMetadata, Permissions
from ingots.defaults.operations.runner import CALLER_UID, RUN_UID
from ingots.puer import Factory, Slot, Unit
from ingots.testing import ProjectFixture, ProjectTestCase

from ingot_starlette.operations import BaseStreamOperation, OperationStream

if t.TYPE_CHECKING:
    from collections.abc import AsyncGenerator

logger = logging.getLogger(__name__)


class CountOperation(BaseStreamOperation[int, int]):
    """The numbers up to its parameter, then a failure."""

    @t.override
    def _get_permissions(self) -> Permissions:
        return Permissions()

    @t.override
    async def _stream(
        self, parameters: int, metadata: OperationMetadata
    ) -> "AsyncGenerator[int]":
        try:
            for number in range(parameters):
                logger.info("item")
                yield number
            raise ValueError("no more")
        finally:
            logger.info("closed")


class CountUnit(Unit):
    op_count = Factory(CountOperation)


class CountProject(Project):
    numbers = Slot(CountUnit)


class ContextHandler(logging.Handler):
    """Keeps what is logged and for whom: the context is of the moment."""

    def __init__(self) -> None:
        super().__init__()
        self.lines: list[tuple[str, str | None, str | None]] = []

    @t.override
    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append((record.getMessage(), RUN_UID.get(), CALLER_UID.get()))


class StreamTestCase(ProjectTestCase):
    project = ProjectFixture(CountProject)

    @t.override
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.handler = ContextHandler()
        for name in (__name__, "ingot_starlette.operations.streams"):
            target = logging.getLogger(name)
            self.addCleanup(target.setLevel, target.level)
            self.addCleanup(target.removeHandler, self.handler)
            target.setLevel(logging.INFO)
            target.addHandler(self.handler)

    async def run_count(self, count: int) -> OperationStream[int]:
        operations = self.project.operations
        metadata = operations.create_metadata(caller=Caller(uid="ann"), run_uid="run")
        return await operations.runner.run(
            self.project.numbers.op_count, count, metadata
        )

    async def test_a_stream_runs_as_it_is_read_and_logs_as_its_run(self) -> None:
        stream = await self.run_count(2)
        self.assertEqual(self.handler.lines, [])  # not started
        numbers = []
        with self.assertRaisesRegex(ValueError, "no more"):
            async with stream:
                async for number in stream:
                    numbers.append(number)
        self.assertEqual(numbers, [0, 1])
        self.assertEqual(
            self.handler.lines,
            [
                ("item", "run", "ann"),
                ("item", "run", "ann"),
                ("closed", "run", "ann"),
                ("<CountOperation>: failed: ValueError('no more')", "run", "ann"),
            ],
        )

    async def test_a_stream_left_before_its_end_is_closed(self) -> None:
        async with await self.run_count(2) as stream:
            self.assertEqual(await anext(stream), 0)
        self.assertEqual(
            self.handler.lines, [("item", "run", "ann"), ("closed", "run", "ann")]
        )
