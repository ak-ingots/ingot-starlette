import asyncio
import pathlib
import time
import typing as t

import httpx
from ingots.testing import ProjectFixture, ProjectTestCase

from .project import ScenariosProject

COMPOSE = pathlib.Path(__file__).parents[1] / "docker-compose.yml"
# a scrape, the batch of the spans, 5 s by default, and some
COUNTED_TIMEOUT = 20.0

OPERATIONS = (
    'ingots_operation_duration_seconds_count{ingots_operation_name="echo.op_send"'
)
COMMANDS = f'{OPERATIONS},job="echo"}}'
SPANS = "otelcol_receiver_accepted_spans"
REQUESTS = 'http_server_request_duration_seconds_count{http_route="/api/echo/{text}"'


class MetricsScenario(ProjectTestCase):
    project = ProjectFixture(ScenariosProject)

    @t.override
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.http = httpx.AsyncClient(base_url="http://127.0.0.1")
        self.addAsyncCleanup(self.http.aclose)

    async def count(self, metric: str) -> int:
        port = self.project.settings.configs.PROMETHEUS_PORT
        response = await self.http.get(
            f"http://127.0.0.1:{port}/api/v1/query", params={"query": f"sum({metric})"}
        )
        result = response.raise_for_status().json()["data"]["result"]
        return int(result[0]["value"][1]) if result else 0

    async def assert_counted(self, metric: str, expected: int) -> None:
        deadline = time.monotonic() + COUNTED_TIMEOUT
        while (got := await self.count(metric)) < expected:
            if time.monotonic() > deadline:
                break
            await asyncio.sleep(0.5)
        self.assertEqual(got, expected, metric)

    async def call(self) -> None:
        port = self.project.settings.configs.APP_PORT
        response = await self.http.get(f"http://127.0.0.1:{port}/api/echo/hi")
        self.assertEqual(response.json(), {"text": "hi"})

    async def run_command(self) -> None:
        # in the container of a server, as an operator does, its environment
        process = await asyncio.create_subprocess_exec(
            *("docker", "compose", "-f", str(COMPOSE), "exec", "-T", "app"),
            *("python", ".", "echo", "send", "hi"),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        self.assertEqual(process.returncode, 0, stderr.decode())
        self.assertIn("hi", stdout.decode())

    async def test_the_commands_are_one_sum(self) -> None:
        # at once, the hardest for the collector: their points come out of order
        before = await self.count(COMMANDS)
        await asyncio.gather(*(self.run_command() for _ in range(20)))
        await self.assert_counted(COMMANDS, before + 20)

    async def test_the_requests_of_the_web_server(self) -> None:
        metrics = [f'{name},job="web"}}' for name in (REQUESTS, OPERATIONS)]
        before = [await self.count(metric) for metric in metrics]
        for _ in range(20):
            await self.call()
        for metric, was in zip(metrics, before, strict=True):
            await self.assert_counted(metric, was + 20)

    async def test_the_spans_of_the_operations(self) -> None:
        # pushed by the commands and by the server, whose metrics are pulled
        await self.run_command()
        await self.call()
        await asyncio.sleep(6)  # the batch of the spans, then a scrape
        await self.assert_counted(SPANS, await self.count(OPERATIONS + "}"))
