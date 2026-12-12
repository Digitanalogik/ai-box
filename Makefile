PYTHON ?= python3
.DEFAULT_GOAL := test
.PHONY: test lab preflight verify backlog
test:
	$(PYTHON) -B -m unittest discover -s tests -v
lab:
	$(PYTHON) -B -m lab.matrix --repeats 10
verify: test lab
preflight:
	$(PYTHON) -B -m tools.runsc_preflight --expected-sha256 "$(RUNSC_SHA256)"

backlog:
	$(PYTHON) -B -m tools.backlog
