.DEFAULT_GOAL := setup
.PHONY: all setup run build install test test-js test-python stage release help

PYTHON = .venv/bin/python
VERSION := $(strip $(shell cat VERSION))
WHEEL := dist/fusionvrm-$(VERSION)-py3-none-any.whl
SETUP_ARGS ?=
RUN_ARGS ?=

all: setup

setup:
	./setup.sh $(SETUP_ARGS)

run:
	$(PYTHON) main.py $(RUN_ARGS)

build:
	./build.sh

install: build
	pipx install --force "$(WHEEL)"

test: test-js test-python

test-js:
	node --test tests/*.mjs

test-python:
	PYTHONPATH=src $(PYTHON) -m pytest -q tests

stage:
	test -f package-lock.json
	test -f src/fusionvrm/resources/dist/build-manifest.json
	$(PYTHON) tools/renderer_manifest.py --check
	git add -A
	git add -f package-lock.json src/fusionvrm/resources/dist/
	git status
	git diff --cached --stat

# Sequential even with make -j; never stage after a failed build/install.
release: install
	$(MAKE) stage

help:
	@printf '%s\n' 'make / make setup : 開発環境の構築・更新' \
	  'make run         : 開発版起動' \
	  'make build       : 配布用Wheel生成' \
	  'make install     : ビルド・pipx導入' \
	  'make test        : JS/Pythonテスト（pytestが必要）' \
	  'make stage       : 成果物検査・Git登録・差分表示' \
	  'make release     : ビルド・pipx導入・Git登録（pushしない）' \
	  'make setup SETUP_ARGS="--cpu --no-vad"' \
	  'make run RUN_ARGS="--no-monitor"'
