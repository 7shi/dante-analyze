# Trial of a DSL in Lean (2026-12-25)

Three events of *Inferno* 13 written as facts, to see whether Lean suits the design in
[`REARCHITECTURE.md`](../../REARCHITECTURE.md#lean-is-put-off). At the review of 2026-12-30 Lean was
put off; the trial is kept for when the rules call for it. Figures and contexts were written by hand.

```bash
cd experiments/lean
lean -o Dsl.olean Dsl.lean      # Lean 4.37.1 (`lean-toolchain`); prints the relation derived from 13:11
LEAN_PATH=. lean Bad.lean       # has to fail with three errors
```

- `Dsl.lean`: types, notation, facts, a rule with the verse it rests on, a check, and a small proof.
- `Bad.lean`: a misspelt figure, an unknown role, and a context put together wrongly.

A file with all predicates of a canto (149 to 202, arguments as coordinates, negation as the only context) compiled in
about 3 seconds.
