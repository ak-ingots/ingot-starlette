# ingot-starlette Changelog

<!-- towncrier release notes start -->

## [0.11.0] - 2026-12-31
### Added
- The extra `otel`: `ingot_starlette.contrib.otel` tells the duration of the
  requests, by their route and status, to OpenTelemetry by ingot-otel.

## [0.10.0] - 2026-12-31
### Changed
- An operation refused to its caller, `OperationPermissionsError`, is answered by 403, no more 500. A policy of an application for this exception goes to the slot `permissions` of its errors unit: in another slot the class is refused.
- Moved on to ingots 0.43.

## [0.9.0] - 2026-12-26
### Changed
- **Breaking:** the errors have the slot `client_gone`, the policy of Starlette's
  `ClientDisconnect`: a policy of your own for it takes this name, one of another name
  fails with a `TypeError`.
- Moved on to ingots 0.42.

### Fixed
- A client gone is no fault of the server: a WebSocket ends with no error in the log,
  a request whose body it did not send whole is logged at `INFO`, by the new
  `ClientGoneStarletteErrorPolicy`, the slot `client_gone` of the errors.
- A start that fails building the routes or the middleware is logged and shuts the
  project down. At a shutdown the WebSockets the server cancelled close before their
  project does, up to 5 seconds.
- The transcoding of protobuf takes a repeated field given once in the query, a field
  by its name in JSON (`?isOn=true`) and a bool in the path.
- What a client sends unfit is refused, no longer a 500 with a traceback in the log:
  JSON nested too deep and a WebSocket message of bytes by 400, an `Origin` that is
  no URL by 403.
- `STARLETTE_IS_DEBUG` answers with the traceback under `/api` and the pages too.

## [0.8.0] - 2026-12-25
### Added
- Added `ingot-starlette/endpoint` to the bootstraps of the domain `ingot-starlette`: the endpoint of a resource, its `POST` route running an operation, and its test.
- Added the bootstrap `ingot-starlette/project`, a project that serves HTTP over Starlette: its settings, logging and Starlette units, the project, an ASGI application, an entry point and a test, flat or as a package.
- Added the domain `ingot-starlette` of `bootstrap` with `ingot-starlette/error-policy`, the policy of an exception of the application and its test.

### Changed
- On ingots 0.41.

## [0.7.0] - 2026-12-24
### Changed
- On ingots 0.40.

## [0.6.0] - 2026-12-05
### Changed
- On ingots 0.39: a request or a WebSocket is of `ANONYMOUS` of the
  operations by default, a caller with no permissions, in place of the
  anonymous caller of `operations.callers`; the demo opens its echo by
  operations requiring nothing.

## [0.5.0] - 2026-11-27
### Changed
- On ingots 0.38: the command line a domain of the defaults, its runner
  imported from `ingots.defaults.cli`; the configs printed on configuring
  only when `IS_PRINT_CONFIGS` is on, to the standard error.

## [0.4.0] - 2026-11-24
### Changed
- Moved on to ingots 0.37.
- `examples/demo` is laid out as an application is: at its root `project.py`,
  collecting `extensions/`, a module each for what it extends, the settings,
  the logging, the operations and Starlette, beside the domain `echo/`, run
  as `uvicorn asgi:app` from it, its Docker files beside it.

## [0.3.1] - 2026-11-21
### Fixed
- `StarletteEndpoint` takes any project, `Project` of the defaults, not
  `StarletteProject` alone, so that an endpoint mixing in the RPCs of an
  addon takes the project of the addon.

## [0.3.0] - 2026-11-21
### Added
- Added the transcoding of the services of protobuf to HTTP, by the extra
  `protobuf` (protobuf and googleapis-common-protos, no grpcio):
  `BaseStarletteProtobufEndpoint` routes each method of
  `StarletteProtobufRpc` its addon gives by the annotation `google.api.http`
  of its contract (AIP-127), the request and the reply the canonical JSON of
  proto3 of their messages, the body `*`, the variables of the path and the
  query; a request not of its message is refused by 400, a rule it does not
  transcode, a stream or a method of no rule fail the start. `get_http_status`
  gives the status of HTTP of a code of `google.rpc` (AIP-193).

## [0.2.0] - 2026-11-21
### Added
- Added the subtree of the WebSockets, `ws` of `StarletteUnit`, a
  `StarletteWebSocketsUnit` at `/ws`: a resource of a state of its own for
  each connection, `BaseStarletteWebSocketResource`, by a factory and a
  `StarletteWebSocketRoute`; its caller told once, at the handshake, its
  operations run for it; `_open` may refuse it before the accept, each
  message of JSON goes to `_receive`, a failure closes it by `4000 + status`,
  `send_problem` tells one keeping it, a shutdown closes it by 1001. A
  request of HTTP is refused by 426, a WebSocket of another origin than the
  `Host` by 403 unless `_iter_origins` allows it. The API refuses a
  WebSocket by 404.

### Changed
- `StarletteUnit` mounts subtrees of its own, each a mount of its own
  middleware and errors, `ws` of the WebSockets beside: `api`, a `StarletteApiUnit` at `/api`, of JSON alone,
  refusing an `Accept` of no JSON by 406 and a body not of JSON by 415, its
  errors problems of `application/problem+json`; `pages`, a
  `StarlettePagesUnit` at the root, of HTML, its errors pages of HTML. The
  error policies are shared and tell the problem; a renderer of each subtree,
  `StarletteJsonProblemRenderer` or `StarletteHtmlProblemRenderer`, its form.
  Its own routes are those of the subtrees; the handlers given by
  `add_exception_handler` answer outside them.

## [0.1.0] - 2026-11-21
### Added
- Started ingot-starlette, an addon of Ingots for Starlette, for `ingots`
  0.36. `StarletteProject` takes the addon's `StarletteSettingsUnit`, whose
  `StarletteConfigs` add `STARLETTE_LOGGING_LEVEL`, `StarletteLoggingUnit`,
  which adds the logger `ingot_starlette`, and `StarletteUnit`.
  `python -m ingot_starlette` runs it on its own.
- Added `StarletteRunner`, the application of Starlette an ASGI server
  imports with the project inside: the lifespan configures the project and
  shuts it down, and the configured project gives the application its routes,
  middleware and exception handlers through `StarletteUnit`, the root endpoint.
  Endpoints are the entities of `StarletteEndpoint` in slots, each with the
  routes to its methods; one that is a unit too mounts those of its own, a
  tree. Operations run for the caller `StarletteCallers` tells, anonymous by
  default, by `StarletteUnit.run_operation`. Exceptions answer by the policies of
  `StarletteErrorsUnit`, problems of RFC 9457, handled by Starlette's
  exception handlers, `HTTPException` and internal faults among them. What
  the application is given the Starlette way before its first startup stays
  beside the project's: `add_route` and `mount` routes, `add_middleware`,
  `add_exception_handler` over the policies, `debug`. `STARLETTE_IS_DEBUG`
  turns on Starlette's debug mode too. `BaseStreamOperation`
  of `ingot_starlette.operations` is an operation giving a stream, read in
  the log context of its run, a draft for `ingots`.
