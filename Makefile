# Corpus inputs (canto text, tokens, coreference) come from dante-corpus via its API.
# Build it first:  make -C ../dante-corpus
#
# These are the v1 passes that can still run; each skips what is complete. The other numbered
# directories hold output whose inputs are gone, so it cannot be made again.
# Per-pass options (targets, model, etc.) live in each subdir's Makefile.

all: scenes location topography cohort digest

scenes:
	$(MAKE) -C 01-scenes

location:
	$(MAKE) -C 09-location

topography:
	$(MAKE) -C 10-topography

cohort:
	$(MAKE) -C 13-cohort

digest:
	$(MAKE) -C 15-digest

.PHONY: all scenes location topography cohort digest
