include ../model.mk
STARTED_AT ?= $(shell date +%s)
export STARTED_AT
.PRECIOUS: %.log
.PHONY: plan run check export-staging x1x2 x1x2-score

CANTICLE ?= inferno
CANTOS ?= 1
LOG ?= tmp/interpretations/$(CANTICLE).log
STAGING ?= tmp/spike-inf01
CANTOS_ARG = $(if $(CANTOS),-c "$(CANTOS)",)
RUN = cd .. && uv run python interpretations/interpret.py $(CANTICLE) $(CANTOS_ARG) -m "$(MODEL)" --started-at $(STARTED_AT) --log "$(LOG)"

plan:
	$(RUN) --dry-run

run:
	$(RUN)

check:
	cd .. && uv run python interpretations/interpret.py $(CANTICLE) $(CANTOS_ARG) --check

export-staging:
	cd .. && uv run python interpretations/interpret.py $(CANTICLE) $(CANTOS_ARG) --check --export-staging "$(STAGING)"

# Experiments X1 and X2 of ../REARCHITECTURE.md. Finished questions are not asked again.
X_OUT ?= tmp/x1x2
X_RUNS ?= 3
ASK = uv run python interpretations/ask.py inferno --runs $(X_RUNS) -m "$(MODEL)"

x1x2:
	cd .. && for cond in base reading session; do \
	  case $$cond in reading) opt="--reading v1";; session) opt="--session";; *) opt="";; esac; \
	  for part in "1 82-99 01-082" "1 121-135 01-121" "5 88-114 05-088"; do \
	    set -- $$part; \
	    $(ASK) -c $$1 --lines $$2 $$opt --out $(X_OUT)/$$cond/$$3 || [ $$? = 3 ] || exit 1; \
	  done; \
	done

x1x2-score:
	cd .. && uv run python interpretations/ask.py --score $(X_OUT)/base $(X_OUT)/reading $(X_OUT)/session --details
