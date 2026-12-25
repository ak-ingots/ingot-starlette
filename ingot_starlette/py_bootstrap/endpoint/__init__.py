"""The endpoint of a resource, its route and the operation it runs."""

__all__ = ("DESCRIPTION", "NEXT_STEPS", "Params")

from ingots.py_bootstrap import DOTTED
from ingots.py_bootstrap import Params as PartParams
from py_bootstrap.params import Param, computed

DESCRIPTION = (
    "The endpoint of a resource, a POST route running its operation, and a test"
)

NEXT_STEPS = """
The module does not pass `mypy` yet: it runs `op_@PYTHON_NAME@` of the unit
`@UNIT@` of `@PROJECT@`, and the project has none. What is left:

- the operation `op_@PYTHON_NAME@ = Factory(...)` in the unit `@UNIT@`. The
  body and the result are `t.Any` here: the JSON decoded is its parameters
  as it is and its result is the JSON answered. Narrow them, map the body to
  the parameters of the operation, and its result to the answer. The
  operation `operation` builds gives `None`: `mypy` reports
  `func-returns-value` and the endpoint answers 200 `null`. Give the
  operation a result type, or answer 204 and drop `result`;
- the slot of the endpoint in the api subtree of the application, and its
  routes in `_iter_routes` of that subtree:

      @PYTHON_NAME@ = Slot(@CLASS_NAME@Endpoint)

      @@t.override
      def _iter_routes(self) -> "Iterator[BaseRoute]":
          yield from self.@PYTHON_NAME@.get_routes()

- the path `/@HYPHEN_NAME@` and its methods, as the resource needs them: the
  subtree mounts the routes at its own path, `/api`.

The endpoint goes into a package of its own (`web`, `extensions.starlette.api`),
never that of its operation: with the same name and parent `operation` and
`endpoint` write the same path, and the tool skips the second.

The settings unit of the project must be a `StarletteSettingsUnit`
(`ingot_starlette.settings`), or the project lacks the Starlette configs:
`ingot-starlette/project` writes a project that has it.

A new package `@PARENT@` needs an `__init__.py` too.

Each new folder of tests up to `tests/` needs an `__init__.py`, or
`unittest discover` does not find the test.
"""


class Params(PartParams):
    parent = Param(
        pattern=DOTTED,
        cli_help="the package the endpoint goes into, dotted, a package of its "
        "own, never that of its operation: `extensions.starlette.api`",
    )
    project = Param(
        pattern=rf"{DOTTED}\.[A-Z][A-Za-z0-9]*",
        cli_help="the dotted path of the project class, "
        "as `ingot_shop.project.ShopProject`",
    )
    unit = Param(
        pattern=r"[a-z_][a-z0-9_]*",
        cli_help="the attribute of the project holding the operations of the resource",
    )

    @computed
    def project_module(self) -> str:
        module, _, _ = self.project.rpartition(".")
        return module

    @computed
    def project_class(self) -> str:
        _, _, class_name = self.project.rpartition(".")
        return class_name
