.DEFAULT_GOAL := setup
.PHONY: all setup run build install uninstall test test-js test-python stage release prepare-release help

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
	@set -e; launcher="$$(pipx environment --value PIPX_BIN_DIR)/fusionvrm"; \
	  ime_status=0; "$$launcher" --setup-ime || ime_status=$$?; \
	  if [ "$$ime_status" = 2 ]; then exit 2; fi; \
	  if [ "$$ime_status" != 0 ]; then echo 'IME自動調整未完了: fusionvrm --doctor' >&2; fi; \
	  if [ "$$(uname -s)" = Linux ]; then "$$launcher" --install-desktop; fi

uninstall:
	@set -e; launcher="$$(pipx environment --value PIPX_BIN_DIR)/fusionvrm"; \
	  if [ "$$(uname -s)" = Linux ]; then \
	    if [ -x "$$launcher" ]; then "$$launcher" --uninstall-desktop; \
	    else python3 main.py --uninstall-desktop; fi; \
	  fi
	pipx uninstall fusionvrm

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

# Build and stage without changing the installed application.
prepare-release: build
	$(MAKE) stage

# Sequential even with make -j; never stage after a failed build/install.
release: install
	$(MAKE) stage

help:
	@printf '%s\n' 'make / make setup : 開発環境の構築・更新' \
	  'make run         : 開発版起動' \
	  'make build       : 配布用Wheel生成' \
	  'make install     : ビルド・pipx導入・IME調整・メニュー登録' \
	  'make uninstall   : メニュー解除・pipx削除（設定・素材維持）' \
	  'make test        : JS/Pythonテスト（pytestが必要）' \
	  'make stage       : 成果物検査・Git登録・差分表示' \
	  'make prepare-release : ビルド・Git登録（pipx導入・pushなし）' \
	  'make release     : インストール・Git登録（pushしない）' \
	  'make setup SETUP_ARGS="--cpu --no-vad"' \
	  'make run RUN_ARGS="--no-monitor"'
