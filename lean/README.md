# Trial of a DSL in Lean (2026-12-25)

Three events of *Inferno* 13 written as facts by hand, to see whether a small DSL in Lean suits the poem. It does: mistakes in names, roles and
contexts do not compile. What comes next is in [`ARCHITECTURE.md`](../ARCHITECTURE.md#order-of-work).

```bash
cd lean
lean -o Dsl.olean Dsl.lean      # Lean 4.37.1 (`lean-toolchain`); prints the relation derived from 13:11
LEAN_PATH=. lean Bad.lean       # has to fail with three errors
```

- `Dsl.lean`: types, notation, facts, a rule with the verse it rests on, a check, and a small proof.
- `Bad.lean`: a misspelt figure, an unknown role, and a context put together wrongly.

A file with all predicates of a canto (149 to 202, arguments as coordinates, negation as the only context) compiled in
about 3 seconds.
