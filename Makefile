PYTHON ?= python3
.DEFAULT_GOAL := check
.PHONY: check test test-docker lab preflight verify backlog wt-list

check: test backlog

test:
	$(PYTHON) -B -m unittest discover -s tests -v

test-docker:
	SANDBOX_RUN_DOCKER_TESTS=1 $(PYTHON) -B -W error::ResourceWarning -m unittest -v tests.test_e2e_docker
lab:
	$(PYTHON) -B -m lab.matrix --repeats 10
verify: test lab
preflight:
	$(PYTHON) -B -m tools.runsc_preflight --expected-sha256 "$(RUNSC_SHA256)"

backlog:
	$(PYTHON) -B -m tools.backlog

wt-list:
	$(PYTHON) -B -m tools.wt list
