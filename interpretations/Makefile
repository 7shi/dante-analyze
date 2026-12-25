include ../model.mk
STARTED_AT ?= $(shell date +%s)
export STARTED_AT
.PRECIOUS: %.log
.PHONY: plan run check export-staging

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
