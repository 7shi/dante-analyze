# Answer key

What every pronoun and unexpressed subject of *Inferno* 1 and 5 refers to, and who
speaks each quote to whom. It is for scoring only. **No pass may read it.**

One tab-separated file per canto:

| Column | Content |
|---|---|
| `kind` | `pronoun`, `subject` (unexpressed), `phrase` (a noun phrase that names an answer), `speaker`, `addressee` |
| `coord` | the mention as `dante_corpus` writes it: `8.7`, `7.2:subj`, `59.2:0` for a fused pronoun; or the quote ID |
| `word` | the word there |
| `answer` | the right figure. A label joins rows with the same referent and is not an official name |
| `also` | other acceptable answers, separated by `;` |
| `confidence` | `high`; `medium` (more than one answer is fair); `disputed` (commentators differ) |
| `reason` | what in the verse decides it |

- `(clause)`: impersonal, or the referent is what a clause says. `(not a pronoun)`: the
  corpus tags the word wrongly.
- Relative pronouns have no row: they take that of their antecedent.
- All positions are listed, not only those that code leaves open, so the key does not
  depend on how much code settles.
- A position without a `phrase` row for its answer has no noun phrase to choose.

The answers were read from the verse by Claude, who had seen the results of run 5 and
also wrote the link rules. They were then compared with four works transcribed in
`../dante-la-el/texts/`, which the reasons cite by name:

| Name | Work | What it settles |
|---|---|---|
| Serravalle | Latin translation and commentary (1416-17, printed 1891), `la/` | names referents outright (*scilicet Paulus*) |
| Carlyle | English prose and notes (1889), `en/` | |
| Oelsner | the same, revised, with notes (1903), `en-oelsner/` | |
| Musurus | Greek verse (1882), `grc/` | gender and number of a pronoun |

They changed no answer. Seven rows rose in confidence, three fell, and an alternative
was added or dropped where the works differ or agree. Some follow another text (*ti
piace* at 5:94, *si tace* at 5:96). A row that cites none is not necessarily in doubt:
most are obvious. The maintainer has not confirmed the table yet.

```sh
uv run python -m dante_analyze.answer_key    # X3: the link rules against the key
uv run python -m unittest tests.test_answer_key
```

**X3 (2026-12-25)**: of the links with both ends in the key, 35 are right and none is wrong:
25 shared subjects, 8 predicate nouns, 1 apposition, 1 reflexive. The 62 relatives are not
scored, since the key relies on them. Another 15 links have an end outside the key.
