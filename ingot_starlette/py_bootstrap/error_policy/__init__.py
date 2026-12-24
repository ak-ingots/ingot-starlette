"""The policy of an exception of the domain, the problem it answers with."""

__all__ = ("DESCRIPTION", "NEXT_STEPS", "Params")

from ingots.py_bootstrap import DOTTED
from ingots.py_bootstrap import Params as PartParams
from py_bootstrap.params import Param, computed

DESCRIPTION = "The policy of an exception, the problem it answers with, and a test"

NEXT_STEPS = """
Put it in a slot of the errors unit of the application, a subclass of
`StarletteErrorsUnit`, with a name that is not `internal` nor `http`:

    @PYTHON_NAME@ = Slot(@CLASS_NAME@ErrorPolicy)

An exception class has one policy: a second one for `@EXCEPTION_CLASS@` in
that unit raises a `TypeError` when the class is created.

The unit is the slot `errors` of the subclass of `StarletteUnit` of the
application:

    errors = Slot(<the errors unit>)

A new package `@PARENT@` needs an `__init__.py` too.

Each new folder of tests up to `tests/` needs an `__init__.py`, or
`unittest discover` does not find the test.
"""


class Params(PartParams):
    exception = Param(
        pattern=rf"{DOTTED}\.[A-Z]\w*",
        cli_help="the exception it encodes, as `ingot_shop.errors.OrderFailedError`",
    )
    status = Param(
        "409", pattern=r"[45]\d\d", cli_help="the status of HTTP the problem has"
    )
    problem_url = Param(
        pattern=r'https?://[^\s/"\\]+(/[^\s"\\]*[^\s/"\\])?',
        cli_help="the base of the types of the problems, `https://shop.example.com/p`",
    )

    @computed
    def exception_module(self) -> str:
        return self.exception.rpartition(".")[0]

    @computed
    def exception_class(self) -> str:
        return self.exception.rpartition(".")[2]
