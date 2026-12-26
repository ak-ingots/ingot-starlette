import contextlib
import io
import os
import unittest
from unittest import mock

from ingot_starlette.__main__ import main


class ProjectTestCase(unittest.TestCase):
    def run_addon(self, *argv: str, **env: str) -> str:
        """What ``python -m ingot_starlette`` prints, run on its own."""
        out = io.StringIO()
        with (
            mock.patch.dict(os.environ, env, clear=True),
            # the logging is not under test: keep the handlers of the test run
            mock.patch("logging.config.dictConfig"),
            mock.patch("sys.argv", ["ingot_starlette", *argv]),
            contextlib.redirect_stdout(out),
            self.assertRaises(SystemExit) as exit,
        ):
            main()
        self.assertEqual(exit.exception.code, 0)
        return out.getvalue()

    def test_the_configs_are_read_by_the_prefix_of_the_defaults(self) -> None:
        out = self.run_addon("settings", "list", INGOT_STARLETTE_LOGGING_LEVEL="debug")
        self.assertIn("STARLETTE_LOGGING_LEVEL = DEBUG\n", out)

    def test_the_logger_of_the_addon_has_its_level(self) -> None:
        out = self.run_addon("logging", "info", INGOT_STARLETTE_LOGGING_LEVEL="warning")
        self.assertRegex(
            out, r"(?m)^ {8}ingot_starlette:\n(?: {12}.*\n)*? {12}level: 30$"
        )
        self.assertRegex(
            out, r"(?m)^ {8}ingot_starlette:\n(?: {12}.*\n)*? {12}propagate: False$"
        )
