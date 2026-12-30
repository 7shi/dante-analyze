# interpretations — readings of the redesign over `dante-corpus`

The design is in [`REARCHITECTURE.md`](../REARCHITECTURE.md). Who is meant by a word, and
who does what to whom, is in `dante-corpus` ([coreference](../../dante-corpus/docs/COREFERENCE.md),
[events](../../dante-corpus/docs/EVENTS.md)), with the relation labels of verbs that were here.

- [`journey/`](journey/): exceptions to the rules of `dante_analyze/journey.py`, one table per canticle. The journey and the scenes are
  computed from both and not stored. The kinds of exception are described at the head of the module.
- [`regions/`](regions/): from which verse on the travellers are in a circle or the like (`region`), which souls are punished there (`cohort`), and the
  verses that say so (`basis`). Written by hand, read by `dante_analyze/view.py`.
- [`RESULTS.md`](RESULTS.md): measurements of the first redesign, which asked a model for whole scenes and is removed.

## How far the rules go

Each canto from *Inf.* 9 on was read after the rules had been run on it, and rules were mended before exceptions were written. The table sets what the
rules alone gave, on cantos not used before, against the boundaries adopted in the end (without the beginning of the canto):

| Cantos | Adopted | Given by the rules | Not given | Given but dropped |
|---|---|---|---|---|
| *Inf.* 9–13 | 16 | 6 | 10 | 3 |
| *Inf.* 14–17 | 15 | 9 | 6 | 3 |
| *Inf.* 18–21 | 18 | 9 | 9 | 3 |
| *Inf.* 22–25 | 16 | 13 | 3 | 9 |
| *Inf.* 26–29 | 12 | 10 | 2 | 2 |
| *Inf.* 30–34 | 24 | 17 | 7 | 2 |
| *Purg.* 1–4 | 19 | 16 | 3 | 2 |
| *Purg.* 5–8 | 11 | 5 | 6 | 6 |
| *Purg.* 10–13 | 11 | 8 | 3 | 8 |
| *Purg.* 14–17 | 13 | 7 | 6 | 5 |
| *Purg.* 18–21 | 10 | 7 | 3 | 4 |
| *Purg.* 22–25 | 11 | 6 | 5 | 7 |
| *Purg.* 26–29 | 13 | 7 | 6 | 7 |
| *Purg.* 30–33 | 14 | 5 | 9 | 6 |
| *Par.* 1–6 | 8 | 5 | 3 | 3 |
| *Par.* 7–12 | 10 | 4 | 6 | 2 |
| *Par.* 13–18 | 10 | 3 | 7 | 2 |
| *Par.* 19–24, without 22 | 6 | 3 | 3 | 3 |
| *Par.* 25–29 | 6 | 2 | 4 | 5 |
| *Par.* 30–33 | 10 | 7 | 3 | 4 |

So the rules leave to a reader, who has to go through every canto, 37 of 101 boundaries in the *Inferno*, 41 of 102 in the *Purgatorio* and 26 of 50 in
the *Paradiso*. In the *Purgatorio* they miss what has no verb of coming to a place: stairs between the terraces, dreams and visions; and they add figures that
are carved, voices that fly past and members of a crowd. In the *Paradiso* Dante does not notice his own rising, so only Mercurio, the Gemelli and the
Empireo are found; the other heavens are exceptions, and so are the souls who come as lights and do not speak. The adopted boundaries are one reading of the verse, not a key:
the table shows how far the rules agree with it, not how good it is, and no commentary was consulted.

## The view against the lock of v1

Of 1,168 entries of `cast` in the *Inferno* that are present and begin with a capital letter, 75 are not on stage in the view (names compared by their
first letters). 26 of them are there as mentioned, mostly rightly (Bonifacio VIII), and the other 49 are mostly other spellings (*Nimrod*, Nembrot) or
slips of `14-lock` (*Caronte* in *Inf.* 9). In the *Purgatorio* it is 72 of 1,031, 19 of them mentioned, and in the *Paradiso* 73 of 746, 34 of them mentioned; most of the rest are slips of
`14-lock`, such as *Sibilla Cumana* for Carlo Martello in *Par.* 8 and *San Francesco* for San Pietro in *Par.* 24.
