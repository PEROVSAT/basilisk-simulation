# PEROVSAT Basilisk toolchain
#
#   make shell
#   make run SCRIPT=experiments/detumble/run.py
#   make plugins
#   make image
#
# Experiments are plain Python scripts. Adding one does not change this file.

IMAGE               ?= perovsat-bsk
DOCKER_ARGS         ?=
CONTAINER_WORKSPACE ?= /workspace/basilisk-simulation
ROOT                := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
PROTOCOL_DIR        ?= $(abspath $(ROOT)/../flatsat-workspace/perovsat-protocol)
CONTAINER_PROTOCOL  ?= /workspace/perovsat-protocol
HAS_PROTOCOL        := $(wildcard $(PROTOCOL_DIR)/pyproject.toml)
PROTOCOL_MOUNT      := $(if $(HAS_PROTOCOL),-v "$(PROTOCOL_DIR):$(CONTAINER_PROTOCOL)")
VENV                := .venv
PLUGINS_STAMP       := $(VENV)/.plugins-stamp
IMAGE_STAMP         := .build/image.id

# -it only when stdin is a TTY so `make run` works from scripts and CI.
TTY_FLAGS := $(shell [ -t 0 ] && echo -it)

# Repo root covers both experiments.* and perovsat.* — no sys.path hacks.
PYTHONPATH_VAL := $(CONTAINER_WORKSPACE)

DOCKER_RUN = docker run --rm $(TTY_FLAGS) $(DOCKER_ARGS) \
	-v "$(ROOT):$(CONTAINER_WORKSPACE)" \
	$(PROTOCOL_MOUNT) \
	-w "$(CONTAINER_WORKSPACE)" \
	-e "PATH=$(CONTAINER_WORKSPACE)/$(VENV)/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" \
	-e "PYTHONPATH=$(PYTHONPATH_VAL)" \
	-e PYTHONUNBUFFERED=1 \
	$(IMAGE)

PLUGIN_SRCS := pyproject.toml CMakeLists.txt
PLUGIN_SRCS += $(shell find ExternalModules messages python -type f 2>/dev/null)
ifneq ($(HAS_PROTOCOL),)
PLUGIN_SRCS += $(PROTOCOL_DIR)/pyproject.toml $(wildcard $(PROTOCOL_DIR)/CMakeLists.txt)
PLUGIN_SRCS += $(shell find "$(PROTOCOL_DIR)/src" "$(PROTOCOL_DIR)/include" "$(PROTOCOL_DIR)/python" -type f 2>/dev/null)
endif

.DEFAULT_GOAL := help

.PHONY: help docker-check require-image image plugins plugins-force run smoke test shell clean image-clean

help:
	@echo "PEROVSAT Basilisk"
	@echo
	@echo "  make shell                                  Container shell (venv on PATH)"
	@echo "  make run SCRIPT=experiments/detumble/run.py Run a Python script in the container"
	@echo "  make plugins                                Compile C++ plugins if sources changed"
	@echo "  make plugins-force                          Recompile C++ plugins"
	@echo "  make smoke                                  Import the compiled plugins"
	@echo "  make test                                   Run the unit tests"
	@echo "  make image                                  Rebuild the Docker toolchain image"
	@echo "  make clean                                  Remove local plugin and venv artifacts"
	@echo "  make image-clean                            Remove the local Docker image"
	@echo
	@echo "Examples:"
	@echo "  make run SCRIPT=experiments/detumble/run.py"
	@echo
	@echo "ARGS is appended to 'make run'."

docker-check:
	@command -v docker >/dev/null 2>&1 || { \
		echo "Docker is not installed. Install Docker Desktop and retry."; exit 1; }
	@docker info >/dev/null 2>&1 || { \
		echo "Docker is installed but not running. Start Docker Desktop and retry."; exit 1; }

require-image: docker-check $(IMAGE_STAMP)
	@docker image inspect $(IMAGE) >/dev/null 2>&1 || $(MAKE) image

$(IMAGE_STAMP): Dockerfile | docker-check
	@mkdir -p .build
	docker build -t $(IMAGE) "$(ROOT)"
	@docker image inspect --format '{{.Id}}' $(IMAGE) > $@

image: docker-check
	@mkdir -p .build
	docker build -t $(IMAGE) "$(ROOT)"
	@docker image inspect --format '{{.Id}}' $(IMAGE) > $(IMAGE_STAMP)

$(VENV)/bin/python: $(IMAGE_STAMP)
	$(DOCKER_RUN) /usr/local/bin/python -m venv --system-site-packages --copies $(VENV)
	@rm -f $(PLUGINS_STAMP)

$(PLUGINS_STAMP): $(PLUGIN_SRCS) $(IMAGE_STAMP) $(VENV)/bin/python
ifneq ($(HAS_PROTOCOL),)
	$(DOCKER_RUN) pip install --no-build-isolation $(CONTAINER_PROTOCOL)
endif
	$(DOCKER_RUN) pip install --no-build-isolation -e .
	@touch $@

plugins: require-image $(PLUGINS_STAMP)

plugins-force: require-image | $(VENV)/bin/python
ifneq ($(HAS_PROTOCOL),)
	$(DOCKER_RUN) pip install --no-build-isolation $(CONTAINER_PROTOCOL)
endif
	$(DOCKER_RUN) pip install --no-build-isolation -e .
	@touch $(PLUGINS_STAMP)

run: plugins
ifndef SCRIPT
	$(error SCRIPT= is required, e.g. make run SCRIPT=experiments/detumble/run.py)
endif
	$(DOCKER_RUN) python $(SCRIPT) $(ARGS)

shell: plugins
	docker run --rm -it \
		-v "$(ROOT):$(CONTAINER_WORKSPACE)" \
		$(PROTOCOL_MOUNT) \
		-w "$(CONTAINER_WORKSPACE)" \
		-e "PATH=$(CONTAINER_WORKSPACE)/$(VENV)/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" \
		-e "PYTHONPATH=$(PYTHONPATH_VAL)" \
		-e PYTHONUNBUFFERED=1 \
		$(IMAGE) \
		/bin/bash

smoke: plugins
	$(DOCKER_RUN) python -c "from perovsat_plugins.permanentMagnet import PermanentMagnet; from perovsat_plugins.hysteresisRods import HysteresisRods; print('plugins ok')"

test: plugins
	$(DOCKER_RUN) python -m unittest discover -s tests -v

clean:
	rm -rf $(VENV) build dist _skbuild .pytest_cache *.egg-info src/*.egg-info

image-clean: clean
	-docker image rm $(IMAGE)
	rm -f $(IMAGE_STAMP)
