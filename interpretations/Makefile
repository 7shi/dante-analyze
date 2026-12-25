include ../model.mk
STARTED_AT ?= $(shell date +%s)
export STARTED_AT
.PRECIOUS: %.log
.PHONY: plan run check export-staging x1x2 x1x2-score

CANTICLE ?= inferno
CANTO ?= 1
LOG ?= tmp/interpretations/$(CANTICLE).log
STAGING ?= tmp/spike-inf01
CANTO_ARG = $(if $(CANTO),-c "$(CANTO)",)
RUN = cd .. && uv run python interpretations/interpret.py $(CANTICLE) $(CANTO_ARG) -m "$(MODEL)" --started-at $(STARTED_AT) --log "$(LOG)"

plan:
	$(RUN) --dry-run

run:
	$(RUN)

check:
	cd .. && uv run python interpretations/interpret.py $(CANTICLE) $(CANTO_ARG) --check

export-staging:
	cd .. && uv run python interpretations/interpret.py $(CANTICLE) $(CANTO_ARG) --check --export-staging "$(STAGING)"

# Experiments X1 and X2 of ../REARCHITECTURE.md, on Inferno 1 or 5 (CANTO). Finished questions are not
# asked again. Run each canto in a terminal of its own.
OUT ?= tmp/x1x2
RUNS ?= 3
CONDS ?= base reading
PARTS_1 = 82-99:01-082 121-135:01-121
PARTS_5 = 88-114:05-088
PARTS = $(PARTS_$(CANTO))
STEPS = $(words $(foreach c,$(CONDS),$(PARTS)))
ASK = uv run python interpretations/ask.py inferno -c $(CANTO) --runs $(RUNS) -m "$(MODEL)"

x1x2:
	@test -n "$(PARTS)" || { echo "usage: make x1x2 CANTO=1|5 [CONDS='base reading'] [RUNS=3] [MODEL=...]"; exit 2; }
	cd .. && step=0 && for cond in $(CONDS); do \
	  case $$cond in base) opt="";; reading) opt="--reading v1";; session) opt="--session";; \
	    *) echo "unknown condition: $$cond"; exit 2;; esac; \
	  for part in $(PARTS); do \
	    step=$$((step + 1)); \
	    $(ASK) --step $$step/$(STEPS) --lines $${part%:*} $$opt --out $(OUT)/$$cond/$${part#*:} || [ $$? = 3 ] || exit 1; \
	  done; \
	done

x1x2-score:
	cd .. && uv run python interpretations/ask.py --score $(foreach c,$(CONDS),$(OUT)/$(c)) --details
