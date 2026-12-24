import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

from py_bootstrap.discovery import load
from py_bootstrap.errors import InvalidParamError, MissingParamsError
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


class DomainTestCase(BootstrapContractMixin, unittest.TestCase):
    DOMAIN = "ingot-starlette"
    PARAMS = {REF: USUAL}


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
