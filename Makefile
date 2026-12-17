PYTHON ?= python3

.PHONY: help lint lint-agents verify

help:
	@printf '%s\n' \
		'Targets:' \
		'  make lint     Check AGENTS.md line/character limits' \
		'  make verify   Compile code, run lint, and smoke-test eval CLI' \
		'  make help     Show this help'

lint: lint-agents
lint-agents:
	$(PYTHON) scripts/check_agents_md.py

verify:
	$(PYTHON) -m compileall -q env control eval
	$(PYTHON) scripts/check_agents_md.py
	$(PYTHON) -m eval.run --help >/dev/null
