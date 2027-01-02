# ingot-starlette

[![PyPI](https://img.shields.io/pypi/v/ingot-starlette.svg)](https://pypi.org/project/ingot-starlette/)
[![Python](https://img.shields.io/pypi/pyversions/ingot-starlette.svg)](https://pypi.org/project/ingot-starlette/)
[![ci](https://github.com/ak-ingots/ingot-starlette/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ak-ingots/ingot-starlette/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](https://github.com/ak-ingots/ingot-starlette/blob/main/LICENSE)

<!-- Links must be absolute: this README also renders on PyPI. -->

Integration of Starlette, the ASGI framework, into Ingots applications. An
addon of [Ingots](https://github.com/ak-ingots/ingots).

**Status:** pre-alpha: the skeleton of the addon, its project, settings and
logging; the application of Starlette comes next, on ingot-asgi.

## For Consumers

### Install

```sh
uv add ingot-starlette
```

### Integrate

An application of Ingots has its own configs, settings, logging and project;
each takes the class of the addon among its bases:

```python
# app/project.py
import typing as t

from ingot_starlette import StarletteProject
from ingot_starlette.logging import StarletteLoggingUnit
from ingot_starlette.settings import StarletteSettingsUnit
from ingot_starlette.settings.configs import StarletteConfigs
from ingots.puer import Slot


class AppConfigs(StarletteConfigs):
    pass


class AppSettingsUnit(StarletteSettingsUnit):
    configs = Slot(AppConfigs)


class AppLoggingUnit(StarletteLoggingUnit):
    project: "AppProject"


class AppProject(StarletteProject):
    env_configs_prefix = "APP"
    settings = Slot(AppSettingsUnit)
    logging = Slot(AppLoggingUnit)
```

With other addons, their classes join the same bases:
`class AppConfigs(RedisConfigs, StarletteConfigs)`, and so on, as the
[addon guide](https://github.com/ak-ingots/ingots/blob/main/docs/defaults/addon.md)
of Ingots shows. An application with this addon alone may inherit
`StarletteProject` and nothing more.

The application runs through its own `__main__.py`:

```python
# app/__main__.py
import sys

from ingots.defaults.logging import configure_startup_logging
from ingots.defaults.cli import CommandRunner

from .project import AppProject

configure_startup_logging()
sys.exit(CommandRunner(AppProject).run())
```

```sh
uv run python -m app settings list  # the configs, STARLETTE_* among them
uv run python -m app logging info   # the loggers, ingot_starlette among them
```

### Configs

Set as environment variables with the prefix of the project
(`APP_STARLETTE_LOGGING_LEVEL`), in a `--configs-file` or with `--config`.

| Name | Default | Meaning |
|---|---|---|
| `STARLETTE_LOGGING_LEVEL` | `INFO` | the level of the logger of the addon, `ingot_starlette` |
| `STARLETTE_IS_DEBUG` | `False` | whether a request failed by a fault of the server answers with its traceback, in place of its problem; never in production |

The size of a body is not limited here: set the limit of the proxy in front of
the server.

### Measure the requests

The extra `otel` (`uv add "ingot-starlette[otel]"`) tells the duration of the requests to
OpenTelemetry by [ingot-otel](https://github.com/ak-ingots/ingot-otel), the
application joining `OTelProject` and its units with those of this addon:

```python
class AppConfigs(StarletteOTelConfigs, OTelConfigs):
    pass


class AppSettingsUnit(StarletteSettingsUnit, OTelSettingsUnit):
    configs = Slot(AppConfigs)


class AppLoggingUnit(StarletteLoggingUnit, OTelLoggingUnit):
    project: "AppProject"


class AppStarletteUnit(StarletteOTelUnit):
    api = Slot(AppApiUnit)


class AppProject(StarletteProject, OTelProject):
    settings = Slot(AppSettingsUnit)
    logging = Slot(AppLoggingUnit)
    starlette = Slot(AppStarletteUnit)
```

The histogram is `http.server.request.duration` of the semantic conventions,
by the method, the scheme, the status and the route: its template,
`/api/orders/{uid}`, never the path, and none where no route takes the path.
`error.type` is told of a status from 500 and of a response torn by an
exception; a request cancelled has no status, one its client left may have
any, as the server handles it. What runs in the background after the response
is not timed; a WebSocket is not told.
A subclass with middleware of its own yields those of
`super()._iter_middleware()` first, or their time and their answers are lost, as are those of
`app.add_middleware`, outside them all.

`STARLETTE_OTEL_DURATION_BUCKETS`, a config of `StarletteOTelConfigs`, sets the bounds of its
buckets in seconds: `APP_STARLETTE_OTEL_DURATION_BUCKETS=0.1,1`.

### Metrics for Prometheus

The extra `prometheus` (`uv add "ingot-starlette[prometheus]"`) gives the metrics
of [ingot-otel](https://github.com/ak-ingots/ingot-otel) at `GET /metrics`, by
the pages of the application. The commands push theirs, as they end before
Prometheus comes; the web server is of a project of its own, inheriting that of
the commands:

```python
from ingot_otel.contrib.otlp.grpc import OTelOtlpGrpcUnit
from ingot_otel.contrib.prometheus import OTelPrometheusExporter
from ingot_starlette.contrib.prometheus import StarlettePrometheusPagesUnit


class AppStarletteUnit(StarletteOTelUnit):
    pages = Slot(StarlettePrometheusPagesUnit)


class AppProject(StarletteProject, OTelProject):  # CommandRunner(AppProject)
    settings = Slot(AppSettingsUnit)
    logging = Slot(AppLoggingUnit)
    otel = Slot(OTelOtlpGrpcUnit)
    starlette = Slot(AppStarletteUnit)


class AppWebOTelUnit(OTelOtlpGrpcUnit):  # the traces pushed still
    metrics_exporter = Slot(OTelPrometheusExporter)


class AppWebProject(AppProject):  # StarletteRunner(AppWebProject)
    otel = Slot(AppWebOTelUnit)
```

- Pages of your own extend `StarlettePrometheusPagesUnit` and add their routes
  after those of `super()._iter_routes()`. For another path,
  `StarlettePrometheusEndpoint` goes into the slot of any unit that routes.
- Whoever reaches the application reads the metrics: close the path in the proxy
  in front of it.
- One worker: of several, each answers by its own metrics. Scale by containers.
- A project whose metrics go elsewhere fails to start under `StarletteRunner`.

[examples/otel](https://github.com/ak-ingots/ingot-starlette/tree/main/examples/otel)
is such an application, with a collector and a Prometheus.

### Bootstraps

The addon ships the bootstraps of what an application writes once for each
endpoint and each exception, of the domain `ingot-starlette` of
[ak-py-bootstrap](https://ak-py-bootstrap.readthedocs.io/en/stable/);
the tool needs `ingot-starlette` next to it:

```sh
uvx --from ak-py-bootstrap --with ingot-starlette bootstrap describe ingot-starlette/error-policy
uvx --from ak-py-bootstrap --with ingot-starlette bootstrap build ingot-starlette/error-policy \
    --name order-failed --parent ingot_shop.errors \
    --exception ingot_shop.errors.OrderFailedError \
    --problem-url https://shop.example.com/problems
```

`ingot-starlette/error-policy` writes `OrderFailedErrorPolicy`, the problem
(`--status`, `409` by default, its type `<problem-url>/order-failed`) a
request raising the exception answers with, and a test of it. The slot of
the policy in the errors unit of the application is yours, `build` says
how; run `black` on the result.

```sh
uvx --from ak-py-bootstrap --with ingot-starlette bootstrap build ingot-starlette/endpoint \
    --name order --parent ingot_shop.extensions.starlette.api \
    --project ingot_shop.project.ShopProject --unit orders
```

`ingot-starlette/endpoint` writes `OrderEndpoint` (into a package of its own,
never that of the operation of the same name), its route `POST /order`
decoding the JSON body and running `op_order` of the unit `orders` of the
project, and a test serving a tiny project by `TestClient`. The module fails
`mypy` until the unit has `op_order`: the slot of the endpoint in the api
subtree, the paths and the types of the body and the result are yours,
`build` lists them.

`ingot-starlette/project` writes the project of an application over
Starlette, over `ingots/project` (which it includes, with its `--name` and
`--parent`): the settings, logging and Starlette units over those of the
addon, the api subtree with no endpoint yet, `asgi.py` with the application
for an ASGI server (`uvicorn asgi:app`), an entry point and a test. With no
name it is a flat application; with one, a package:

```sh
uvx --from ak-py-bootstrap --with ingot-starlette bootstrap build ingot-starlette/project \
    --name demo-shop --parent shop
```

## Development

Requires [uv](https://docs.astral.sh/uv/) and `make`; uv fetches the
interpreters it needs.

```sh
make                 # the target list
make check           # everything CI runs: lint, test, coverage, wheel-test, cl-check
make format          # black
make all             # build the sdist and the wheel into dist/
make perf-smoke      # the scenarios of the load, dry, against the demo in Docker
```

- Every change users should know about adds a news fragment to `changelog.d/`
  (see [its README](https://github.com/ak-ingots/ingot-starlette/blob/main/changelog.d/README.md)).
- A release is a pull request setting the version (`uv version X.Y.Z`) and
  collating the changelog (`make cl-build VERSION=X.Y.Z`), then the tag
  `vX.Y.Z` on `main`: the `release` workflow publishes the tested build to
  TestPyPI, tests it as installed from there, then
  publishes it to PyPI. Run by hand, it rehearses on TestPyPI only.
