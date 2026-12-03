-include local.mk

PYTHON    ?= python3
CIRCT_BIN ?=
Z3_LIB    ?=

.PHONY: check check-case cex json list doctor test clean fetch-ibex ibex

check:
	$(PYTHON) -m coldstart check --circt-bin "$(CIRCT_BIN)" --z3-lib "$(Z3_LIB)"

check-case:
	@test -n "$(CASE)" || (echo "usage: make check-case CASE=<name>"; exit 1)
	$(PYTHON) -m coldstart check --case "$(CASE)" --circt-bin "$(CIRCT_BIN)" --z3-lib "$(Z3_LIB)"

cex:
	@test -n "$(CASE)" || (echo "usage: make cex CASE=<name>"; exit 1)
	$(PYTHON) -m coldstart check --case "$(CASE)" --show-cex --circt-bin "$(CIRCT_BIN)" --z3-lib "$(Z3_LIB)"

json:
	$(PYTHON) -m coldstart check --json build/report.json --circt-bin "$(CIRCT_BIN)" --z3-lib "$(Z3_LIB)"

list:
	$(PYTHON) -m coldstart list

doctor:
	$(PYTHON) -m coldstart doctor --circt-bin "$(CIRCT_BIN)" --z3-lib "$(Z3_LIB)"

test:
	$(PYTHON) -m unittest discover -s tests -v

fetch-ibex:
	$(PYTHON) tools/fetch_ibex.py

ibex:
	$(PYTHON) -m coldstart check --manifest case_studies/ibex/cases.json --circt-bin "$(CIRCT_BIN)" --z3-lib "$(Z3_LIB)" --show-cex

clean:
	rm -rf build
