"""The bootstraps of the domain: what they build is formatted and runs."""

import subprocess
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

from py_bootstrap.discovery import load
from py_bootstrap.errors import InvalidParamError, MissingParamsError
from py_bootstrap.plan import make_plan
from py_bootstrap.testing import BootstrapContractMixin, built

black = __import__("black") if find_spec("black") else None

ERROR_POLICY = "ingot-starlette/error-policy"
ENDPOINT = "ingot-starlette/endpoint"
PROJECT = "ingot-starlette/project"

CLOSED = {
    "name": "shop-closed",
    "parent": "ingot_shop.orders",
    "exception": "ingot_shop.errors.ShopClosedError",
    "problem_url": "https://shop.example.com/problems",
}
# the exception and the name alike, the status given, the packages at the root
FAILED = {
    "name": "failed",
    "parent": "ingot_shop",
    "exception": "errors.Failed",
    "problem_url": "http://shop.example.com",
    "status": "503",
}
ORDER = {
    "name": "new-order",
    "parent": "ingot_shop.web",
    "project": "ingot_shop.project.ShopProject",
    "unit": "orders",
}
LIST = {**ORDER, "name": "list_orders", "parent": "ingot_shop"}
FLAT: dict[str, str] = {}
PACKAGE = {"name": "demo-shop", "parent": "shop"}


def run_python(root: Path, *argv: str) -> "subprocess.CompletedProcess[str]":
    done = subprocess.run(
        [sys.executable, *argv], cwd=root, capture_output=True, text=True, timeout=60
    )
    if done.returncode:
        raise AssertionError(done.stderr)
    return done


def run_tests(root: Path) -> str:
    """Runs the tests built, in packages as in the repository they go into."""
    for folder in (root / "tests").rglob("*/"):
        (folder / "__init__.py").touch()
    (root / "tests/__init__.py").touch()
    return run_python(root, "-m", "unittest", "discover", "-t", ".", "tests").stderr


class DomainTestCase(BootstrapContractMixin, unittest.TestCase):
    DOMAIN = "ingot-starlette"
    PARAMS = {ERROR_POLICY: CLOSED, ENDPOINT: ORDER, PROJECT: PACKAGE}

    def test_the_files_built_are_formatted(self) -> None:
        for reference, params in (
            (ERROR_POLICY, CLOSED),
            (ERROR_POLICY, FAILED),
            (ENDPOINT, ORDER),
            (ENDPOINT, LIST),
            (PROJECT, FLAT),
            (PROJECT, PACKAGE),
        ):
            with self.subTest(reference, params=params):
                with built(reference, params) as out:
                    for path in sorted(out.rglob("*.py")):
                        text = path.read_text()
                        for number, line in enumerate(text.splitlines(), 1):
                            self.assertLessEqual(len(line), 88, f"{path.name}:{number}")
                        if black is not None:
                            formatted = black.format_str(text, mode=black.Mode())
                            self.assertEqual(text, formatted, path.name)

    def test_a_value_that_would_not_run_is_refused(self) -> None:
        for reference, params, key, values in (
            (
                ERROR_POLICY,
                CLOSED,
                "exception",
                ("ShopError", "errors.shop_error", "errors.Outer.Inner"),
            ),
            (ERROR_POLICY, CLOSED, "status", ("200", "302", "99", "4099")),
            (
                ERROR_POLICY,
                CLOSED,
                "problem_url",
                (
                    "https://a.com/",
                    'https://a.com/a"b',
                    "https://a.com/a\\b",
                    "https://a.com/a b",
                    "ftp://a.com",
                ),
            ),
            (
                ENDPOINT,
                ORDER,
                "project",
                ("ShopProject", "shop.shop_project", "shop.Outer.Inner"),
            ),
            (ENDPOINT, ORDER, "unit", ("Orders", "my-orders", "orders.sub", "1a")),
        ):
            for value in values:
                with self.subTest(reference, key=key, value=value):
                    with self.assertRaisesRegex(InvalidParamError, key):
                        make_plan(
                            load(reference), Path("nowhere"), {**params, key: value}
                        )

    def test_what_has_no_default_is_required(self) -> None:
        for reference, params, keys in (
            (ERROR_POLICY, CLOSED, ("parent", "exception", "problem_url")),
            (ENDPOINT, ORDER, ("parent", "project", "unit")),
        ):
            for key in keys:
                with self.subTest(reference, key=key):
                    left = {name: params[name] for name in params if name != key}
                    with self.assertRaisesRegex(MissingParamsError, key):
                        make_plan(load(reference), Path("nowhere"), left)

    def test_the_next_steps_tell_what_is_left(self) -> None:
        for reference, params, told in (
            (
                ERROR_POLICY,
                CLOSED,
                (
                    "shop_closed = Slot(ShopClosedErrorPolicy)",
                    "`ShopClosedError`",
                    "`ingot_shop.orders`",
                ),
            ),
            (
                ENDPOINT,
                ORDER,
                (
                    "op_new_order = Factory(",
                    "the unit `orders`",
                    "new_order = Slot(NewOrderEndpoint)",
                    "    @t.override\n",
                    "`/new-order`",
                ),
            ),
            (
                PROJECT,
                PACKAGE,
                (
                    "uvicorn shop.demo_shop.asgi:app",
                    "python -m shop.demo_shop",
                    "`DemoShopStarletteUnit`",
                    ENDPOINT,
                    ERROR_POLICY,
                ),
            ),
            (PROJECT, FLAT, ("uvicorn asgi:app", "python .", "`AppStarletteUnit`")),
        ):
            with self.subTest(reference, params=params):
                steps = make_plan(load(reference), Path("nowhere"), params).next_steps
                text = "\n".join(steps)
                self.assertNotRegex(text, r"@[A-Z_]+@")
                for part in told:
                    self.assertIn(part, text)


class PartsTestCase(unittest.TestCase):
    """The parts of an application pass the test they come with."""

    def test_an_error_policy_answers_by_its_problem(self) -> None:
        for params, module, policy, problem in (
            (
                CLOSED,
                "ingot_shop.orders.shop_closed",
                "ShopClosedErrorPolicy",
                "409 https://shop.example.com/problems/shop-closed Shop Closed",
            ),
            (
                FAILED,
                "ingot_shop.failed",
                "FailedErrorPolicy",
                "503 http://shop.example.com/failed Failed",
            ),
        ):
            with self.subTest(module), built(ERROR_POLICY, params) as out:
                errors, _, name = params["exception"].rpartition(".")
                source = out / (errors.replace(".", "/") + ".py")
                source.write_text(f"class {name}(Exception):\n    pass\n")
                self.assertRegex(run_tests(out), r"Ran 1 test")
                show = (
                    f"from {module} import {policy} as policy; "
                    "print(policy.STATUS, policy.TYPE, policy.TITLE)"
                )
                self.assertEqual(run_python(out, "-c", show).stdout.strip(), problem)

    def test_an_endpoint_runs_its_operation(self) -> None:
        for params, module, name in (
            (ORDER, "ingot_shop.web.new_order", "NewOrderEndpoint"),
            (LIST, "ingot_shop.list_orders", "ListOrdersEndpoint"),
        ):
            with self.subTest(module), built(ENDPOINT, params) as out:
                self.assertRegex(run_tests(out), r"Ran 2 tests")
                run_python(out, "-c", f"from {module} import {name}")


class ProjectTestCase(unittest.TestCase):
    def test_the_application_built_serves_with_its_own_units(self) -> None:
        for params, module, name, prefix, logger in (
            (FLAT, "asgi", "App", "APP", "extensions"),
            (PACKAGE, "shop.demo_shop.asgi", "DemoShop", "INGOT", "shop.demo_shop"),
        ):
            with self.subTest(module), built(PROJECT, params) as out:
                self.assertRegex(run_tests(out), r"Ran [1-9]")
                (out / "show.py").write_text(
                    f"from {module} import app\n"
                    "from starlette.testclient import TestClient\n"
                    "with TestClient(app) as client:\n"
                    "    project = app.project\n"
                    "    response = client.get('/api/')\n"
                    "    kind = response.headers['content-type']\n"
                    "print(response.status_code, kind)\n"
                    "starlette = project.starlette\n"
                    "for part in (project, starlette, starlette.api,\n"
                    "             starlette.errors, project.settings.configs):\n"
                    "    print(type(part).__name__)\n"
                    "print(project.env_configs_prefix)\n"
                    "print(project.settings.configs.STARLETTE_LOGGING_LEVEL)\n"
                    f"print({logger!r} in project.logging.build_loggers())\n"
                )
                shown = run_python(out, "show.py").stdout
                self.assertEqual(
                    shown.splitlines(),
                    [
                        "404 application/problem+json",
                        f"{name}Project",
                        f"{name}StarletteUnit",
                        f"{name}ApiUnit",
                        f"{name}StarletteErrorsUnit",
                        f"{name}Configs",
                        prefix,
                        "20",
                        "True",
                    ],
                )
