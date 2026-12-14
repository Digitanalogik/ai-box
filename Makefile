PYTHON ?= python3
.DEFAULT_GOAL := check
.PHONY: check test lab preflight verify backlog wt-list review compare-history

check: test backlog

test:
	$(PYTHON) -B -m unittest discover -s tests -v
lab:
	$(PYTHON) -B -m lab.matrix --repeats 10
verify: test lab
preflight:
	$(PYTHON) -B -m tools.runsc_preflight --expected-sha256 "$(RUNSC_SHA256)"

backlog:
	$(PYTHON) -B -m tools.backlog

wt-list:
	$(PYTHON) -B -m tools.wt list

review: test
	$(PYTHON) -B -m unittest -v tools.test_worktrees
	PYTHONPATH=. $(PYTHON) -B reviews/4846e9c/receiver_review_0884d58.py
	PYTHONPATH=. $(PYTHON) -B reviews/4846e9c/receiver_review_4846e9c.py
	PYTHONPATH=. $(PYTHON) -B reviews/4846e9c/durability_review.py
	PYTHONPATH=. $(PYTHON) -B reviews/d44ef6a/q1_followup.py
	PYTHONPATH=. $(PYTHON) -B reviews/d44ef6a/q2_admission.py
	PYTHONPATH=. $(PYTHON) -B reviews/2e5c258/q2_review.py
	PYTHONPATH=. $(PYTHON) -B reviews/2e5c258/receiver_extra.py

compare-history:
	$(PYTHON) -B -m tools.compare_history
