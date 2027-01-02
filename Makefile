PYTHON ?= python3
NODE ?= node
REQUIREMENTS_OUTPUT ?= requirements/output

.PHONY: requirements requirements-check
requirements:
	$(PYTHON) build_tools/requirements.py --output "$(REQUIREMENTS_OUTPUT)"

requirements-check:
	$(PYTHON) build_tools/requirements.py --check

test-llt:
	$(PYTHON) -m unittest discover -s tests/terminal/LLT -t .

.PHONY: test-assistant
test-assistant:
	$(PYTHON) -m unittest discover -s tests -t . -p "test_astrid*.py"
	$(PYTHON) -m unittest tests.test_kei_live tests.test_radio

test-hlt:
	$(PYTHON) -m unittest discover -s tests/terminal/HLT -t .

test-hlt-display:
	$(PYTHON) build_tools/run_display_hlt.py

test-adhoc:
	$(PYTHON) -m unittest discover -s tests/adhoc -t .

lint:
	$(PYTHON) -m ruff check .

package:
	$(PYTHON) build_tools/linux/package-terminal.py

leaflets:
	$(PYTHON) build_tools/leaflet/generate.py --language all --bundle
