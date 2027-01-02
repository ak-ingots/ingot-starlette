SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help
.DELETE_ON_ERROR:

SRC := ingot_starlette tests examples perf

# The tests run the application of examples/demo too, its modules at its root.
export PYTHONPATH := examples/demo

PYTHONS ?= 3.14 3.15

AGAINST ?= origin/main


##@ Checks

.PHONY: check
check: lint test coverage wheel-test example-test cl-check  ## Every check: lint, test, coverage, wheel-test, example-test, cl-check

.PHONY: lint
lint:  ## black --check, isort --check, flake8, mypy --strict
	uv run black --check --diff $(SRC)
	uv run isort --check-only --diff $(SRC)
	uv run flake8 $(SRC)
	uv run mypy --exclude '^examples/otel/' $(SRC)
	# an application of its own, its modules of the names of the demo's
	cd $(OTEL_EXAMPLE) && PYTHONPATH= uv run mypy .

.PHONY: test
test:  ## unittest on the working tree
	uv run python -m unittest discover -s tests -t .

.PHONY: coverage
coverage:  ## unittest on the working tree under coverage; fails below 99%
	uv run coverage run -m unittest discover -s tests -t .
	uv run coverage report

.PHONY: wheel-test
wheel-test: all  ## unittest on the built wheel, once per interpreter in PYTHONS
	@$(MAKE) --no-print-directory installed-test WHEEL="$$(echo dist/*.whl)"

# The extras of the wheel the tests take, and what they need beside it: the
# client of Starlette's TestClient, and a server.
EXTRAS ?= protobuf,otel,prometheus
TOOLS ?= httpx uvicorn

# What the tests of the bootstraps import, beside the wheel: the same range as
# the dev group of pyproject.toml.
TEST_DEPS ?= ak-py-bootstrap>=0.14.0,<0.15

# The tests of tests/ on WHEEL, with TOOLS, once per interpreter in PYTHONS: for `wheel-test`
# and for the workflow `index-test` of the meta repository, which the `release`
# workflow calls between TestPyPI and PyPI, on the files it has just published.
.PHONY: installed-test
installed-test:
	@test -n "$(WHEEL)" || { echo "WHEEL=path/to.whl is required"; exit 1; }
	@for py in $(PYTHONS); do \
		echo "== $(notdir $(WHEEL)) on Python $$py"; \
		tmp=$$(mktemp -d); \
		uv venv --quiet --python $$py "$$tmp/venv"; \
		uv pip install --quiet --python "$$tmp/venv/bin/python" "$(WHEEL)[$(EXTRAS)]" $(TOOLS) "$(TEST_DEPS)"; \
		cp -r tests examples README.md "$$tmp/"; \
		(cd "$$tmp" && INGOT_STARLETTE_WHEEL_TEST=1 venv/bin/python -m unittest discover -s tests -t .) \
			|| { rm -rf "$$tmp"; exit 1; }; \
		rm -rf "$$tmp"; \
	done


# The application of examples/otel as one runs it, beside a collector and a
# Prometheus (ADR 0016 of ingots-libs): its scenarios call it from here.
# OTEL_TEST_* configure them and the ports compose publishes alike.
OTEL_EXAMPLE := examples/otel
export OTEL_EXAMPLE_PYTHON := $(lastword $(PYTHONS))
export OTEL_TEST_IS_STRICT_CONFIGS ?= on
.PHONY: example-build
example-build: all  ## The distributions of examples/otel, what its image takes
	uv export --quiet --no-dev --group otel-example --no-emit-project --no-hashes \
		--output-file dist/otel-requirements.txt

.PHONY: example-test
example-test: example-build  ## The scenarios of examples/otel against it in Docker
	@trap 'docker compose -f $(OTEL_EXAMPLE)/docker-compose.yml down --volumes --timeout 1' EXIT; \
	docker compose -f $(OTEL_EXAMPLE)/docker-compose.yml up --build --detach --wait --quiet-pull; \
	(cd $(OTEL_EXAMPLE) && PYTHONPATH= uv run python -m scenarios testing run -v)


##@ Code

# The protos of google.api, of googleapis-common-protos, beside its code
GOOGLEAPIS = $(shell uv run python -c "import google.api.annotations_pb2 as m, pathlib; print(pathlib.Path(m.__file__).parents[2])")

.PHONY: proto
proto:  ## Generate the code of the .proto files of the tests
	uv run python -m grpc_tools.protoc -I . -I $(GOOGLEAPIS) \
		--python_out=. --mypy_out=. tests/proto/*.proto

.PHONY: format
format:  ## Format code with isort and black
	uv run isort $(SRC)
	uv run black $(SRC)


##@ Build

.PHONY: all
all:  ## Build the sdist and the wheel into dist/
	rm -rf dist
	uv build --quiet


##@ Load

DEMO_COMPOSE := STAND_DIR=$(CURDIR)/perf/demo docker compose \
	-f examples/demo/docker-compose.yml -f perf/demo/docker-compose.bare.yml
export DEMO_PYTHON := $(lastword $(PYTHONS))

.PHONY: perf-build
perf-build: all  ## The distributions of the example, what a stand builds a role by
	uv export --quiet --no-dev --group demo --no-emit-project --no-hashes \
		--output-file dist/demo-requirements.txt

PERF_PYTHON ?= uv run python

.PHONY: perf-smoke
perf-smoke: perf-build  ## The scenarios of the stands of perf/, dry, against the demo in Docker
	@trap '$(DEMO_COMPOSE) down --volumes --timeout 1' EXIT; \
	$(DEMO_COMPOSE) up --build --detach --wait --quiet-pull; \
	(cd examples/demo && for scenario in ../../perf/demo/scenarios/*.py; do \
		PYTHONPATH= $(PERF_PYTHON) -m ingots.perf $$scenario \
			--config IS_PRINT_CONFIGS=off perf smoke; \
	done)


##@ Changelog

.PHONY: cl-check
cl-check:  ## Fail if the branch adds no news fragment [AGAINST=origin/main]
	uv run --group changelog towncrier check --compare-with $(AGAINST)

.PHONY: cl-preview
cl-preview:  ## Preview the collated changelog [VERSION=X.Y.Z]
	uv run --group changelog towncrier build --draft --version $(or $(VERSION),UNRELEASED)

.PHONY: cl-build
cl-build:  ## Collate changelog.d/ into CHANGELOG.md (VERSION=X.Y.Z)
	@test -n "$(VERSION)" || { echo "VERSION=X.Y.Z is required"; exit 1; }
	uv run --group changelog towncrier build --version $(VERSION) --yes


##@ Housekeeping

.PHONY: clean
clean:  ## Remove build artefacts and caches (keeps the virtualenv)
	rm -rf build dist .mypy_cache .coverage
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +

.PHONY: help
help:  ## Show this help
	@echo "ingot-starlette - make targets:"
	@awk 'BEGIN {FS = ":.*## "} \
		/^##@ / {printf "\n%s\n", substr($$0, 5); next} \
		/^[a-z][a-zA-Z0-9_-]*:.*## / {printf "  %-12s %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@echo
	@echo "Variables: PYTHONS, AGAINST, VERSION"
