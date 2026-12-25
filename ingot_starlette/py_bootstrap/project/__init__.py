"""A project that runs Starlette: the settings, the logging, the Starlette
unit and the project of an application or a package, over `ingots/project`."""

__all__ = ("DESCRIPTION", "INCLUDES", "NEXT_STEPS", "Params")

from py_bootstrap import params

DESCRIPTION = (
    "A project that serves HTTP over Starlette: its settings, logging and "
    "Starlette units, the project, an ASGI application, an entry point and a "
    "test; with no name, a flat application"
)

INCLUDES = ["ingots/project"]

NEXT_STEPS = """
The application of the project is `app` of `asgi.py`, beside `project.py`;
serve it from the root of the destination (`uvicorn` is yours to install), as
`uvicorn asgi:app` of a flat application, and of a package with its path,
`uvicorn shop.demo_shop.asgi:app`; `@RUN_COMMAND@` runs the commands of the
project instead.

The api subtree of `@CLASS_NAME@StarletteUnit` serves nothing yet: it answers
every path of `/api` with 404, and the pages and the WebSockets are those of
the addon. Add the endpoints (see `ingot-starlette/endpoint`, into a package
of its own) and the policies of the errors (`ingot-starlette/error-policy`) to
it and to `@CLASS_NAME@StarletteErrorsUnit`.
"""


class Params(params.Params):
    """Everything comes from `ingots/project`."""
