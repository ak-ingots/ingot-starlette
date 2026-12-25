import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

from py_bootstrap.discovery import load
from py_bootstrap.errors import (
    BootstrapError,
    InvalidParamError,
    MissingParamsError,
    UnknownParamError,
)
from py_bootstrap.plan import make_plan
from py_bootstrap.testing import BootstrapContractMixin, built

black = __import__("black") if find_spec("black") else None

REF = "ingot-starlette/error-policy"
URL = "https://shop.example.com/problems"
USUAL = {
    "name": "demo-shop",
    "parent": "ingot_shop.orders",
    "exception": "ingot_shop.errors.DemoShopError",
    "problem_url": URL,
}


EP_REF = "ingot-starlette/endpoint"
EP_USUAL = {
    "name": "demo-shop",
    "parent": "ingot_shop.orders",
    "project": "ingot_shop.project.ShopProject",
    "unit": "orders",
}

PJ_REF = "ingot-starlette/project"
PJ_PACKAGE = {"name": "demo-shop", "parent": "shop"}
PJ_FLAT: dict[str, str] = {}
PJ_ONE = {"name": "shop"}
PJ_LONG = {"name": "payment-gateway-adapter", "parent": "ingot_shop.contrib"}


class DomainTestCase(BootstrapContractMixin, unittest.TestCase):
    DOMAIN = "ingot-starlette"
    PARAMS = {REF: USUAL, EP_REF: EP_USUAL, PJ_REF: PJ_PACKAGE}


class ErrorPolicyFilesTestCase(unittest.TestCase):
    def test_the_policy_goes_into_its_parent(self) -> None:
        with built(REF, USUAL) as out:
            self.assertTrue((out / "ingot_shop/orders/demo_shop.py").is_file())

    def test_the_test_mirrors_the_parent(self) -> None:
        with built(REF, USUAL) as out:
            self.assertTrue((out / "tests/orders/test_demo_shop.py").is_file())

    def test_a_parent_of_one_part_puts_the_test_at_the_root_of_the_tests(self) -> None:
        params = {**USUAL, "parent": "ingot_shop"}
        with built(REF, params) as out:
            self.assertTrue((out / "ingot_shop/demo_shop.py").is_file())
            self.assertTrue((out / "tests/test_demo_shop.py").is_file())

    def test_only_the_policy_and_its_test_are_built(self) -> None:
        with built(REF, USUAL) as out:
            files = sorted(
                str(p.relative_to(out)) for p in out.rglob("*") if p.is_file()
            )
        self.assertEqual(
            files,
            ["ingot_shop/orders/demo_shop.py", "tests/orders/test_demo_shop.py"],
        )


class ErrorPolicyContentTestCase(unittest.TestCase):
    def test_the_policy_is_named_after_the_name(self) -> None:
        with built(REF, USUAL) as out:
            policy = (out / "ingot_shop/orders/demo_shop.py").read_text()
        self.assertIn(
            "class DemoShopErrorPolicy(BaseStaticStarletteErrorPolicy):", policy
        )
        self.assertIn('__all__ = ("DemoShopErrorPolicy",)', policy)

    def test_the_policy_takes_the_exception(self) -> None:
        with built(REF, USUAL) as out:
            policy = (out / "ingot_shop/orders/demo_shop.py").read_text()
        self.assertIn("from ingot_shop.errors import DemoShopError\n", policy)
        self.assertIn("EXCEPTION = DemoShopError\n", policy)

    def test_an_exception_of_a_module_of_one_part_is_imported_from_it(self) -> None:
        params = {**USUAL, "exception": "errors.OrderFailed"}
        with built(REF, params) as out:
            policy = (out / "ingot_shop/orders/demo_shop.py").read_text()
        self.assertIn("from errors import OrderFailed\n", policy)

    def test_an_exception_of_a_deep_module_is_imported_from_it(self) -> None:
        params = {**USUAL, "exception": "ingot_shop.errors.orders.deep.Failed"}
        with built(REF, params) as out:
            policy = (out / "ingot_shop/orders/demo_shop.py").read_text()
        self.assertIn("from ingot_shop.errors.orders.deep import Failed\n", policy)
        self.assertIn("EXCEPTION = Failed\n", policy)

    def test_an_exception_named_failed_does_not_clash_with_the_classes(self) -> None:
        params = {**USUAL, "name": "failed", "exception": "ingot_shop.errors.Failed"}
        with built(REF, params) as out:
            policy = (out / "ingot_shop/orders/failed.py").read_text()
            test = (out / "tests/orders/test_failed.py").read_text()
        self.assertIn("class FailedErrorPolicy(", policy)
        self.assertIn("EXCEPTION = Failed\n", policy)
        self.assertIn("class FailedRaised(Failed):", test)
        self.assertIn("class FailedErrorPolicyTestCase(", test)

    def test_the_type_is_the_url_and_the_hyphen_name(self) -> None:
        with built(REF, USUAL) as out:
            policy = (out / "ingot_shop/orders/demo_shop.py").read_text()
        self.assertIn(f'TYPE = "{URL}/demo-shop"\n', policy)

    def test_the_type_of_a_url_with_no_path_is_the_host_and_the_name(self) -> None:
        params = {**USUAL, "problem_url": "http://shop.example.com"}
        with built(REF, params) as out:
            policy = (out / "ingot_shop/orders/demo_shop.py").read_text()
        self.assertIn('TYPE = "http://shop.example.com/demo-shop"\n', policy)

    def test_the_title_is_the_name_in_words(self) -> None:
        with built(REF, USUAL) as out:
            policy = (out / "ingot_shop/orders/demo_shop.py").read_text()
        self.assertIn('TITLE = "Demo Shop"\n', policy)

    def test_the_status_is_409_when_it_is_not_given(self) -> None:
        with built(REF, USUAL) as out:
            policy = (out / "ingot_shop/orders/demo_shop.py").read_text()
            test = (out / "tests/orders/test_demo_shop.py").read_text()
        self.assertIn("STATUS = 409\n", policy)
        self.assertIn("problem.status, 409)", test)

    def test_the_status_is_the_one_given(self) -> None:
        for status in ("404", "503"):
            with self.subTest(status=status):
                with built(REF, {**USUAL, "status": status}) as out:
                    policy = (out / "ingot_shop/orders/demo_shop.py").read_text()
                    test = (out / "tests/orders/test_demo_shop.py").read_text()
                self.assertIn(f"STATUS = {status}\n", policy)
                self.assertIn(f"problem.status, {status})", test)

    def test_the_test_imports_the_policy_and_the_exception(self) -> None:
        with built(REF, USUAL) as out:
            test = (out / "tests/orders/test_demo_shop.py").read_text()
        self.assertIn(
            "from ingot_shop.orders.demo_shop import DemoShopErrorPolicy\n", test
        )
        self.assertIn("from ingot_shop.errors import DemoShopError\n", test)

    def test_the_test_holds_the_policy_in_an_errors_unit(self) -> None:
        with built(REF, USUAL) as out:
            test = (out / "tests/orders/test_demo_shop.py").read_text()
        self.assertIn("class DemoShopErrorsUnit(StarletteErrorsUnit):", test)
        self.assertIn("demo_shop = Slot(DemoShopErrorPolicy)", test)

    def test_the_test_finds_and_encodes_the_policy(self) -> None:
        with built(REF, USUAL) as out:
            test = (out / "tests/orders/test_demo_shop.py").read_text()
        self.assertIn("errors.find_policy(error)", test)
        self.assertIn("policy.encode(error)", test)
        self.assertIn(f'problem.type, "{URL}/demo-shop")', test)
        self.assertIn('problem.title, "Demo Shop")', test)


class ErrorPolicyFormatTestCase(unittest.TestCase):
    def test_the_generated_files_compile(self) -> None:
        with built(REF, USUAL) as out:
            for path in sorted(out.rglob("*.py")):
                with self.subTest(path=path.name):
                    compile(path.read_text(), str(path), "exec")

    def test_the_generated_files_are_within_88_columns(self) -> None:
        with built(REF, USUAL) as out:
            for path in sorted(out.rglob("*.py")):
                for number, line in enumerate(path.read_text().splitlines(), 1):
                    with self.subTest(path=path.name, line=number):
                        self.assertLessEqual(len(line), 88)

    @unittest.skipIf(black is None, "black is not installed")
    def test_the_generated_files_are_what_black_makes_of_them(self) -> None:
        assert black is not None
        cases = (
            USUAL,
            {**USUAL, "name": "shop", "parent": "ingot_shop", "status": "404"},
            {**USUAL, "exception": "ingot_shop.errors.Failed"},
        )
        for params in cases:
            with self.subTest(params=params), built(REF, params) as out:
                for path in sorted(out.rglob("*.py")):
                    text = path.read_text()
                    formatted = black.format_str(text, mode=black.Mode())
                    self.assertEqual(text, formatted, path.name)


class ErrorPolicyNextStepsTestCase(unittest.TestCase):
    def steps(self, params: dict[str, str]) -> str:
        with tempfile.TemporaryDirectory() as name:
            plan = make_plan(load(REF), Path(name), params)
        self.assertTrue(plan.next_steps)
        return "\n".join(plan.next_steps)

    def test_the_next_steps_are_told_filled_in(self) -> None:
        self.assertNotIn("@", self.steps(USUAL))

    def test_the_next_steps_name_the_slot_and_the_policy(self) -> None:
        text = self.steps(USUAL)
        self.assertIn("demo_shop = Slot(DemoShopErrorPolicy)", text)

    def test_the_next_steps_name_the_exception_class_and_the_package(self) -> None:
        text = self.steps(USUAL)
        self.assertIn("`DemoShopError`", text)
        self.assertIn("`ingot_shop.orders`", text)

    def test_the_class_the_steps_name_is_the_one_built(self) -> None:
        with built(REF, USUAL) as out:
            sources = "".join(p.read_text() for p in out.rglob("*.py"))
        self.assertIn("class DemoShopErrorPolicy", sources)


class ErrorPolicyParamsTestCase(unittest.TestCase):
    def assert_refused(self, **bad: str) -> None:
        with self.assertRaises(InvalidParamError):
            with built(REF, {**USUAL, **bad}):
                pass

    def test_an_exception_is_required(self) -> None:
        params = {k: v for k, v in USUAL.items() if k != "exception"}
        with self.assertRaisesRegex(MissingParamsError, "exception"):
            with built(REF, params):
                pass

    def test_a_problem_url_is_required(self) -> None:
        params = {k: v for k, v in USUAL.items() if k != "problem_url"}
        with self.assertRaisesRegex(MissingParamsError, "problem_url"):
            with built(REF, params):
                pass

    def test_a_parent_is_required(self) -> None:
        params = {k: v for k, v in USUAL.items() if k != "parent"}
        with self.assertRaisesRegex(MissingParamsError, "parent"):
            with built(REF, params):
                pass

    def test_an_exception_with_no_module_is_refused(self) -> None:
        self.assert_refused(exception="DemoShopError")

    def test_an_exception_that_is_not_a_class_name_is_refused(self) -> None:
        self.assert_refused(exception="ingot_shop.errors.demo_shop_error")

    def test_an_exception_that_is_nested_in_a_class_is_refused(self) -> None:
        self.assert_refused(exception="ingot_shop.errors.Outer.Inner")

    def test_a_status_that_is_not_an_error_is_refused(self) -> None:
        for status in ("200", "99", "4099", "302"):
            with self.subTest(status=status):
                self.assert_refused(status=status)

    def test_a_url_with_a_trailing_slash_is_refused(self) -> None:
        self.assert_refused(problem_url=URL + "/")

    def test_a_url_with_a_quote_is_refused(self) -> None:
        self.assert_refused(problem_url='https://shop.example.com/a"b')

    def test_a_url_with_a_backslash_is_refused(self) -> None:
        self.assert_refused(problem_url="https://shop.example.com/a\\b")

    def test_a_url_of_another_scheme_is_refused(self) -> None:
        self.assert_refused(problem_url="ftp://shop.example.com/problems")

    def test_a_url_with_a_space_is_refused(self) -> None:
        self.assert_refused(problem_url="https://shop.example.com/a b")


class EndpointFilesTestCase(unittest.TestCase):
    def test_the_endpoint_goes_into_its_parent(self) -> None:
        with built(EP_REF, EP_USUAL) as out:
            self.assertTrue((out / "ingot_shop/orders/demo_shop.py").is_file())

    def test_the_test_mirrors_the_parent(self) -> None:
        with built(EP_REF, EP_USUAL) as out:
            self.assertTrue((out / "tests/orders/test_demo_shop.py").is_file())

    def test_a_parent_of_one_part_puts_the_test_at_the_root_of_the_tests(self) -> None:
        params = {**EP_USUAL, "parent": "ingot_shop"}
        with built(EP_REF, params) as out:
            self.assertTrue((out / "ingot_shop/demo_shop.py").is_file())
            self.assertTrue((out / "tests/test_demo_shop.py").is_file())

    def test_only_the_endpoint_and_its_test_are_built(self) -> None:
        with built(EP_REF, EP_USUAL) as out:
            files = sorted(
                str(p.relative_to(out)) for p in out.rglob("*") if p.is_file()
            )
        self.assertEqual(
            files,
            ["ingot_shop/orders/demo_shop.py", "tests/orders/test_demo_shop.py"],
        )


class EndpointContentTestCase(unittest.TestCase):
    def source(self, params: dict[str, str] = EP_USUAL) -> str:
        with built(EP_REF, params) as out:
            return (out / "ingot_shop/orders/demo_shop.py").read_text()

    def test_the_endpoint_is_named_after_the_name(self) -> None:
        text = self.source()
        self.assertIn("class DemoShopEndpoint(StarletteEndpoint):", text)
        self.assertIn('__all__ = ("DemoShopEndpoint",)', text)

    def test_the_route_is_a_post_at_the_hyphen_name(self) -> None:
        text = self.source()
        self.assertIn('Route("/demo-shop", self.post, methods=["POST"])', text)
        self.assertIn("async def post(self, request: Request)", text)

    def test_the_route_is_yielded_by_iter_routes(self) -> None:
        text = self.source()
        self.assertIn("@t.override\n    def _iter_routes(self)", text)

    def test_the_operation_is_run_by_the_starlette_unit(self) -> None:
        text = self.source()
        self.assertIn("self.project.orders.op_demo_shop", text)
        self.assertIn("self.project.starlette.run_operation(", text)

    def test_the_operation_is_named_after_the_python_name_of_a_snake_name(
        self,
    ) -> None:
        params = {**EP_USUAL, "name": "list_orders"}
        with built(EP_REF, params) as out:
            text = (out / "ingot_shop/orders/list_orders.py").read_text()
        self.assertIn("class ListOrdersEndpoint(", text)
        self.assertIn(".op_list_orders", text)
        self.assertIn('Route("/list-orders"', text)

    def test_the_project_is_annotated_under_type_checking(self) -> None:
        text = self.source()
        self.assertIn("if t.TYPE_CHECKING:\n", text)
        self.assertIn("    from ingot_shop.project import ShopProject\n", text)
        self.assertIn('project: "ShopProject"', text)

    def test_the_endpoint_imports_what_it_uses(self) -> None:
        text = self.source()
        self.assertIn("from ingot_starlette.starlette import StarletteEndpoint\n", text)
        self.assertIn("from starlette.routing import Route\n", text)

    def test_the_test_imports_the_endpoint(self) -> None:
        with built(EP_REF, EP_USUAL) as out:
            test = (out / "tests/orders/test_demo_shop.py").read_text()
        self.assertIn(
            "from ingot_shop.orders.demo_shop import DemoShopEndpoint\n", test
        )

    def test_the_test_builds_a_tiny_project_with_the_unit_given(self) -> None:
        with built(EP_REF, EP_USUAL) as out:
            test = (out / "tests/orders/test_demo_shop.py").read_text()
        self.assertIn("op_demo_shop = Factory(", test)
        self.assertIn("orders = Slot(", test)
        self.assertIn("demo_shop = Slot(DemoShopEndpoint)", test)
        self.assertNotIn("ingot_shop.project", test)

    def test_the_test_calls_the_route_through_the_api_subtree(self) -> None:
        with built(EP_REF, EP_USUAL) as out:
            test = (out / "tests/orders/test_demo_shop.py").read_text()
        self.assertIn('"/api/demo-shop"', test)
        self.assertIn("TestClient", test)
        self.assertIn("405", test)


class EndpointFormatTestCase(unittest.TestCase):
    def test_the_generated_files_compile(self) -> None:
        with built(EP_REF, EP_USUAL) as out:
            for path in sorted(out.rglob("*.py")):
                with self.subTest(path=path.name):
                    compile(path.read_text(), str(path), "exec")

    def test_the_generated_files_are_within_88_columns(self) -> None:
        with built(EP_REF, EP_USUAL) as out:
            for path in sorted(out.rglob("*.py")):
                for number, line in enumerate(path.read_text().splitlines(), 1):
                    with self.subTest(path=path.name, line=number):
                        self.assertLessEqual(len(line), 88)

    @unittest.skipIf(black is None, "black is not installed")
    def test_the_generated_files_are_what_black_makes_of_them(self) -> None:
        assert black is not None
        cases = (
            EP_USUAL,
            {**EP_USUAL, "name": "shop", "parent": "ingot_shop"},
            {**EP_USUAL, "name": "list_orders"},
        )
        for params in cases:
            with self.subTest(params=params), built(EP_REF, params) as out:
                for path in sorted(out.rglob("*.py")):
                    text = path.read_text()
                    formatted = black.format_str(text, mode=black.Mode())
                    self.assertEqual(text, formatted, path.name)


class EndpointNextStepsTestCase(unittest.TestCase):
    def steps(self, params: dict[str, str] = EP_USUAL) -> str:
        with tempfile.TemporaryDirectory() as name:
            plan = make_plan(load(EP_REF), Path(name), params)
        self.assertTrue(plan.next_steps)
        return "\n".join(plan.next_steps)

    def test_the_next_steps_are_told_filled_in(self) -> None:
        text = self.steps()
        self.assertNotRegex(text, r"@[A-Z_]+@")
        self.assertIn("    @t.override\n", text)

    def test_the_next_steps_name_the_operation_and_its_unit(self) -> None:
        text = self.steps()
        self.assertIn("op_demo_shop", text)
        self.assertIn("`orders`", text)
        self.assertIn("`ingot_shop.project.ShopProject`", text)

    def test_the_next_steps_name_the_slot_and_the_routes_hook(self) -> None:
        text = self.steps()
        self.assertIn("demo_shop = Slot(DemoShopEndpoint)", text)
        self.assertIn("_iter_routes", text)

    def test_the_next_steps_name_the_path(self) -> None:
        self.assertIn("/demo-shop", self.steps())

    def test_the_next_steps_tell_an_operation_giving_none(self) -> None:
        self.assertIn("none", self.steps())

    def test_the_class_the_steps_name_is_the_one_built(self) -> None:
        with built(EP_REF, EP_USUAL) as out:
            sources = "".join(p.read_text() for p in out.rglob("*.py"))
        self.assertIn("class DemoShopEndpoint", sources)


class EndpointParamsTestCase(unittest.TestCase):
    def assert_refused(self, **bad: str) -> None:
        with self.assertRaises(InvalidParamError):
            with built(EP_REF, {**EP_USUAL, **bad}):
                pass

    def assert_required(self, key: str) -> None:
        params = {k: v for k, v in EP_USUAL.items() if k != key}
        with self.assertRaisesRegex(MissingParamsError, key):
            with built(EP_REF, params):
                pass

    def test_a_project_is_required(self) -> None:
        self.assert_required("project")

    def test_a_unit_is_required(self) -> None:
        self.assert_required("unit")

    def test_a_parent_is_required(self) -> None:
        self.assert_required("parent")

    def test_a_project_with_no_module_is_refused(self) -> None:
        self.assert_refused(project="ShopProject")

    def test_a_project_that_is_not_a_class_name_is_refused(self) -> None:
        self.assert_refused(project="ingot_shop.project.shop_project")

    def test_a_project_nested_in_a_class_is_refused(self) -> None:
        self.assert_refused(project="ingot_shop.project.Outer.Inner")

    def test_a_unit_that_is_not_an_attribute_name_is_refused(self) -> None:
        for unit in ("Orders", "my-orders", "orders.sub", "1orders", "a b"):
            with self.subTest(unit=unit):
                self.assert_refused(unit=unit)


class ProjectFilesTestCase(unittest.TestCase):
    def test_a_package_has_the_files_of_the_project_in_its_parent(self) -> None:
        with built(PJ_REF, PJ_PACKAGE) as out:
            package = out / "shop/demo_shop"
            for name in (
                "project.py",
                "asgi.py",
                "settings.py",
                "logging.py",
                "starlette.py",
            ):
                self.assertTrue((package / name).is_file(), name)
            self.assertTrue((out / "tests/demo_shop/test_project.py").is_file())

    def test_a_flat_application_has_its_units_in_extensions(self) -> None:
        with built(PJ_REF, PJ_FLAT) as out:
            self.assertTrue((out / "project.py").is_file())
            self.assertTrue((out / "asgi.py").is_file())
            for name in ("settings.py", "logging.py", "starlette.py"):
                self.assertTrue((out / "extensions" / name).is_file(), name)
            self.assertFalse((out / "__init__.py").exists())

    def test_the_files_of_ingots_project_are_there_too(self) -> None:
        with built(PJ_REF, PJ_PACKAGE) as out:
            self.assertTrue((out / "shop/demo_shop/__main__.py").is_file())
            self.assertTrue((out / "shop/demo_shop/__init__.py").is_file())

    def test_the_starlette_files_are_the_ones_of_this_bootstrap_not_the_include(
        self,
    ) -> None:
        with built(PJ_REF, PJ_PACKAGE) as out:
            package = out / "shop/demo_shop"
            for name in ("project.py", "settings.py", "logging.py"):
                self.assertIn("ingot_starlette", (package / name).read_text(), name)
            main = (package / "__main__.py").read_text()
            self.assertNotIn("ingot_starlette", main)


class ProjectContentTestCase(unittest.TestCase):
    def source(self, params: dict[str, str], path: str) -> str:
        with built(PJ_REF, params) as out:
            return (out / path).read_text()

    def test_the_project_is_the_starlette_project_of_the_name(self) -> None:
        cases = (
            (PJ_PACKAGE, "shop/demo_shop/project.py", "DemoShop"),
            (PJ_FLAT, "project.py", "App"),
            (PJ_LONG, "ingot_shop/contrib/payment_gateway_adapter/project.py", None),
        )
        for params, path, prefix in cases:
            with self.subTest(params=params):
                text = self.source(params, path)
                self.assertIn("from ingot_starlette import StarletteProject", text)
                if prefix is not None:
                    self.assertIn(f"class {prefix}Project(StarletteProject):", text)
                else:
                    self.assertIn("class PaymentGatewayAdapterProject(", text)

    def test_the_project_has_the_slots_of_its_three_units(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/project.py")
        self.assertIn("settings = Slot(DemoShopSettingsUnit)", text)
        self.assertIn("logging = Slot(DemoShopLoggingUnit)", text)
        self.assertIn("starlette = Slot(DemoShopStarletteUnit)", text)

    def test_a_package_imports_its_units_relatively(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/project.py")
        self.assertIn("from .starlette import DemoShopStarletteUnit", text)
        self.assertIn("from .settings import DemoShopSettingsUnit", text)

    def test_the_env_prefix_is_set_in_a_flat_application_only(self) -> None:
        flat = self.source(PJ_FLAT, "project.py")
        self.assertIn('env_configs_prefix = "APP"', flat)
        package = self.source(PJ_PACKAGE, "shop/demo_shop/project.py")
        self.assertNotIn("env_configs_prefix =", package)

    def test_the_configs_extend_the_starlette_configs(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/settings.py")
        self.assertIn("class DemoShopConfigs(StarletteConfigs):", text)
        self.assertIn(
            "from ingot_starlette.settings.configs import StarletteConfigs", text
        )
        self.assertIn("configs = Slot(DemoShopConfigs)", text)

    def test_the_settings_unit_extends_the_starlette_settings_unit(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/settings.py")
        self.assertIn("class DemoShopSettingsUnit(StarletteSettingsUnit):", text)
        self.assertIn(
            "from ingot_starlette.settings import StarletteSettingsUnit", text
        )

    def test_the_logging_unit_extends_the_starlette_logging_unit(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/logging.py")
        self.assertIn("class DemoShopLoggingUnit(StarletteLoggingUnit):", text)
        self.assertIn("from ingot_starlette.logging import StarletteLoggingUnit", text)
        self.assertIn("@t.override", text)

    def test_the_starlette_unit_holds_the_errors_and_the_api(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/starlette.py")
        self.assertIn("class DemoShopStarletteUnit(StarletteUnit):", text)
        self.assertIn("errors = Slot(DemoShopStarletteErrorsUnit)", text)
        self.assertIn("api = Slot(DemoShopApiUnit)", text)
        self.assertIn("class DemoShopStarletteErrorsUnit(StarletteErrorsUnit):", text)
        self.assertIn("class DemoShopApiUnit(StarletteApiUnit):", text)

    def test_the_application_is_the_runner_of_the_project(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/asgi.py")
        self.assertIn("from ingot_starlette.runner import StarletteRunner", text)
        self.assertIn("from .project import DemoShopProject", text)
        self.assertIn("app = StarletteRunner(DemoShopProject)", text)

    def test_the_flat_application_imports_its_project_from_the_root(self) -> None:
        text = self.source(PJ_FLAT, "asgi.py")
        self.assertIn("from project import AppProject", text)
        self.assertIn("app = StarletteRunner(AppProject)", text)

    def test_the_flat_application_names_its_classes_after_app(self) -> None:
        text = self.source(PJ_FLAT, "extensions/starlette.py")
        self.assertIn("class AppStarletteUnit(StarletteUnit):", text)
        self.assertIn("class AppApiUnit(StarletteApiUnit):", text)

    def test_the_test_is_the_one_of_the_project(self) -> None:
        text = self.source(PJ_PACKAGE, "tests/demo_shop/test_project.py")
        self.assertIn("from shop.demo_shop import DemoShopProject", text)

    def test_the_classes_of_a_long_name_are_all_made(self) -> None:
        text = self.source(
            PJ_LONG, "ingot_shop/contrib/payment_gateway_adapter/starlette.py"
        )
        self.assertIn("class PaymentGatewayAdapterStarletteUnit(StarletteUnit):", text)
        self.assertIn("class PaymentGatewayAdapterApiUnit(", text)


class ProjectNextStepsTestCase(unittest.TestCase):
    def steps(self, params: dict[str, str]) -> str:
        with tempfile.TemporaryDirectory() as name:
            plan = make_plan(load(PJ_REF), Path(name), params)
        self.assertTrue(plan.next_steps)
        return "\n".join(plan.next_steps)

    def test_the_next_steps_are_told_filled_in(self) -> None:
        for params in (PJ_PACKAGE, PJ_FLAT, PJ_ONE, PJ_LONG):
            with self.subTest(params=params):
                self.assertNotRegex(self.steps(params), r"@[A-Z_]+@")

    def test_the_next_steps_name_the_uvicorn_command_of_each_layout(self) -> None:
        text = self.steps(PJ_PACKAGE)
        self.assertIn("uvicorn asgi:app", text)
        self.assertIn("uvicorn shop.demo_shop.asgi:app", text)

    def test_the_next_steps_name_the_api_unit_and_the_siblings(self) -> None:
        text = self.steps(PJ_PACKAGE)
        self.assertIn("DemoShopStarletteUnit", text)
        self.assertIn("DemoShopStarletteErrorsUnit", text)
        self.assertIn("ingot-starlette/endpoint", text)
        self.assertIn("ingot-starlette/error-policy", text)

    def test_the_steps_of_this_bootstrap_come_before_the_ones_of_the_include(
        self,
    ) -> None:
        text = self.steps(PJ_PACKAGE)
        ours = text.index("uvicorn")
        theirs = text.index("Add the units of the application")
        self.assertLess(ours, theirs)

    def test_the_command_to_run_is_the_one_of_the_name(self) -> None:
        cases = (
            (PJ_PACKAGE, "python -m shop.demo_shop"),
            (PJ_FLAT, "python ."),
            (PJ_ONE, "python -m shop"),
        )
        for params, command in cases:
            with self.subTest(params=params):
                self.assertIn(command, self.steps(params))


class ProjectParamsTestCase(unittest.TestCase):
    def test_only_the_name_and_the_parent_are_params(self) -> None:
        for key in ("rpc", "contract", "unit", "project"):
            with self.subTest(key=key):
                with self.assertRaises(UnknownParamError):
                    with built(PJ_REF, {**PJ_PACKAGE, key: "x"}):
                        pass

    def test_no_param_is_required(self) -> None:
        with built(PJ_REF, PJ_FLAT):
            pass

    def test_a_name_that_is_not_kebab_or_snake_case_is_refused(self) -> None:
        for name in ("Demo", "demo shop", "1demo", "demo--shop", "-demo"):
            with self.subTest(name=name):
                with self.assertRaises(InvalidParamError):
                    with built(PJ_REF, {"name": name}):
                        pass

    def test_a_name_that_cannot_be_a_package_is_refused(self) -> None:
        for name in ("for", "ingots"):
            with self.subTest(name=name):
                with self.assertRaises(BootstrapError):
                    with built(PJ_REF, {"name": name}):
                        pass

    def test_a_parent_needs_a_name(self) -> None:
        with self.assertRaisesRegex(BootstrapError, "needs a `name`"):
            with built(PJ_REF, {"parent": "shop"}):
                pass


class ProjectFormatTestCase(unittest.TestCase):
    def test_the_generated_files_are_valid(self) -> None:
        for params in (PJ_FLAT, PJ_ONE, PJ_PACKAGE, PJ_LONG):
            with self.subTest(params=params), built(PJ_REF, params) as out:
                for path in sorted(out.rglob("*.py")):
                    compile(path.read_text(), str(path), "exec")

    def test_the_generated_files_of_usual_names_are_formatted(self) -> None:
        for params in (PJ_FLAT, PJ_ONE, PJ_PACKAGE):
            with self.subTest(params=params), built(PJ_REF, params) as out:
                for path in sorted(out.rglob("*.py")):
                    text = path.read_text()
                    for number, line in enumerate(text.splitlines(), 1):
                        self.assertLessEqual(len(line), 88, f"{path.name}:{number}")
                    if black is not None:
                        formatted = black.format_str(text, mode=black.Mode())
                        self.assertEqual(text, formatted, path.name)
