PY ?= python3

.PHONY: setup data test eval eval-holdout noise export build demo dev

setup data test eval eval-holdout noise export build demo dev:
	$(PY) tasks.py $@
