# Overview of v1

> **This is history.** All fifteen passes described here are removed; [below](#what-became-of-v1) is what
> replaced each and up to which commit it is in git. What exists now is in [`README.md`](README.md).

A single-page map of the v1 pipeline: how the analysis flowed from Dante's source text to a
referent-resolved knowledge graph, a per-scene translation context lock, and the digest edition that
proves the lock holds. For usage and per-stage prose see [`README.md`](README.md); for the durable
engineering rules behind every pass see [`ARCHITECTURE.md`](ARCHITECTURE.md).

The pipeline turns the poem into structured data in fifteen numbered passes. Every pass follows one
spine — **the model proposes; code checks, normalizes, joins, and resumes** — so the LLM is called
only on the genuine residual and every output is validated by code. By the *Premise* (see
[`README.md`](README.md)), no external canon (known geography, identities, glossed periphrases) is
ever fed into a pass; the poem's known facts are an evaluation set, never an input, which is what
keeps the method transferable to obscure works.

## The four stages

| Stage | Passes | Produces |
|-------|--------|----------|
| **Segmentation + referent resolution** | 01–04 | scenes, marked mentions, free readings, one identity per tag |
| **Knowledge graph** | 05–08 | canonical nodes, speakers, event edges, assembled JSONL graph |
| **Translation context lock** | 09–14 | location, region, presence, addressee, cohort → the per-scene lock |
| **Consumer / proof** | 15 | bilingual digest, plus the code-only conformance proof of the lock |

All three canticles (100 cantos) were completed through 15-digest.

## Dependency graph

```mermaid
flowchart TD
    corpus([dante-corpus<br/>source text + quote spans])

    subgraph S1["Stage 1 — segmentation + referent resolution"]
        p01["01-scenes"]
        p02["02-markup"]
        p03["03-reading"]
        p04["04-tags"]
        types[("04-tags/types.txt<br/>typing cache")]
        coref[("04-tags/coref.txt<br/>coreference overlay")]
    end

    subgraph S2["Stage 2 — knowledge graph"]
        p05["05-registry"]
        p06["06-speech"]
        p07["07-relations"]
        p08["08-kg"]
    end

    subgraph S3["Stage 3 — translation context lock"]
        p09["09-location"]
        p10["10-topography"]
        p11["11-presence"]
        p12["12-addressee"]
        p13["13-cohort"]
        p14["14-lock"]
    end

    subgraph S4["Stage 4 — consumer / proof"]
        p15["15-digest"]
    end

    corpus --> p01
    corpus --> p02
    p01 --> p02
    p02 --> p03 --> p04
    p04 -- node_types.py --> types
    p04 -- coreference.py --> coref
    p04 --> p05
    types --> p05
    coref --> p05

    p05 --> p06
    p04 --> p06
    corpus --> p06
    p03 --> p07
    p04 --> p07
    p04 --> p08
    p05 --> p08
    p06 --> p08
    p07 --> p08

    p02 --> p09
    p01 --> p09
    p09 --> p10
    p04 --> p11
    p05 --> p11
    p06 -. soft anchors .-> p11
    p08 -. soft anchors .-> p11
    p06 --> p12
    p11 --> p12
    p11 --> p13
    p05 --> p13
    p10 -. rollup .-> p13

    p09 --> p14
    p10 --> p14
    p11 --> p14
    p12 --> p14
    p13 --> p14
    p08 --> p14

    p03 --> p15
    p14 --> p15

    classDef llm fill:#e8f0ff,stroke:#3b6fb6,color:#11305f;
    classDef code fill:#eafaea,stroke:#3b9b4b,color:#14471c;
    classDef hybrid fill:#fff4e0,stroke:#c98a1e,color:#5c3b08;
    classDef store fill:#f3f3f3,stroke:#999,color:#333,stroke-dasharray:3 3;

    class p01,p02,p03,p04,p07,p09,p15 llm;
    class p05,p06,p08,p14 code;
    class p10,p11,p12,p13 hybrid;
    class types,coref store;
```

**Legend:** 🟦 LLM · 🟩 pure code · 🟧 hybrid (code-first / code-named, LLM on the residual) · ⬚ cache/overlay store. Dotted edges are soft anchors / auxiliary inputs, not the primary data path.

## Per-pass reference

Each pass wrote per-canto checkpoint files.

| Pass | Purpose | Reads | Writes | Type | Key check |
|------|---------|-------|--------|------|-----------|
| 01-scenes (removed) | Cut each canto into ordered gap-free scenes | corpus | `NN.json`, `<canticle>.md` | LLM (+CoT plan) | ranges cover canto, no gap/overlap |
| 02-markup (removed) | Mark every person reference inline (not resolve) | corpus, 01 | `NN.txt` | LLM (+CoT) | round-trip: strip marks ⇒ source verbatim |
| 03-reading (removed) | Free prose reading per scene — the source of truth for WHO | 02, 01 | `NN.txt` | LLM (+CoT) | none (free prose; errors accepted as data) |
| 04-tags (removed) | Enumerate the reading's identifications, one `n. Name` per tag | 03, 02 | `NN.txt`; `types.txt`, `coref.txt` | LLM (+CoT) | every tag named once; pronoun ≠ own surface |
| 05-registry (removed) | Fold labels into one canonical node per figure, typed | 04, `types.txt`, `coref.txt`, `aliases.txt` | `<canticle>.txt` | code | every label assigned once; type in vocabulary |
| 06-speech (removed) | Speaker per quote span via first-person referent join | 05, 04, corpus | `NN.txt` | code | round-trip; every span emitted once |
| 07-relations (removed) | Event edges per scene over a closed predicate vocabulary | 03, 04 | `NN.txt` | LLM (+CoT) | cited `[n]` exists; predicate/frame/lines valid |
| 08-kg (removed) | Assemble the graph: join edges + speakers → JSONL | 04, 05, 06, 07 | `nodes/edges/speech_edges.jsonl` | code | geometry: each edge in one scene, `[n]` exists |
| 09-location (removed) | Current physical setting per scene, source place-words | 02, 01 (self-recap) | `NN.txt` | LLM (+CoT) | basis range within scene |
| 10-topography (removed) | Fold settings into canonical regions (positional walk) | 09 | `<canticle>.txt`, `.clusters.txt` | hybrid (LLM boundary, code naming) | every term gets a region |
| 11-presence (removed) | Label roster figures present vs mentioned | 04, 05 (roster); 06, 08 (soft anchors) | `NN.txt` | code + LLM | closed-set roster; basis within scene |
| 12-addressee (removed) | Who each speech span is addressed to | 06, 11 | `NN.txt` | hybrid (code-first, LLM ≥2) | addressee in candidate pool; basis in span |
| 13-cohort (removed) | Resident soul-class per scene, + per-region rollup | 11, 05, 10 (rollup) | `NN.txt`, `<canticle>.txt` | hybrid (code-first, LLM ≥2) | cohort in candidate list; basis within scene |
| 14-lock (removed) | Final join: all five layers + KG → per-scene lock | 09, 10, 11, 12, 13, 08 | `NN.toml` | code | one entry/scene; region totality; basis ranges |
| 15-digest (removed) | Bilingual retelling bounded to the lock vocabulary | 03, 14, 01 | `NN.txt` | LLM (+CoT); code proof | conformance: names/settings ∈ lock vocabulary |

## Code vs LLM split

Code narrows each item to a candidate set before any model call: zero or one candidate is resolved
by code, and only a genuine residual of two-or-more candidates reaches the model — and even then as
a pick from a closed set, not free generation. Joins are by stable ids (tag numbers, canonical
nodes), never by re-reading text. This is why the hybrid lock passes (12/13) resolve a majority of
units in code, and why the pure-code passes (05/06/08/14) carry no LLM at all. The rationale and the
full rule set live in [`ARCHITECTURE.md`](ARCHITECTURE.md).

## Result

The output was complete for all three canticles (100 cantos). The digest stayed within the lock vocabulary 99.5% of the time. That
measured agreement with the lock and not with the poem: where the lock was wrong, as with *San Francesco* for San Pietro in *Par.* 24, so was the digest.

## What became of v1

The v1 pipeline (`01-scenes` to `15-digest`) was completed for all 100 cantos, and each pass was compared with its successor before it was removed:

| Pass | Where its content is now | In git up to |
|---|---|---|
| `01-scenes`: boundaries, titles, summaries | the [scenes](REARCHITECTURE.md#scenes); titles and summaries have no successor yet | `0e00478` |
| `02` to `06`, `12`: who is meant, who speaks to whom | `coref` of `dante-corpus`, reviewed word by word | `40ba9e9` |
| `07-relations`, `08-kg`: who does what | the [graph of figures](REARCHITECTURE.md#events-graph-and-presence) of `dante-corpus`, compared with all 5,756 edges | `51467aa` |
| `09-location`, `10-topography`: setting and region | the [journey](REARCHITECTURE.md#journey) and `interpretations/regions/` | `357e935` |
| `11-presence`: who is there | `presence()` of `dante-corpus` and the view by [scene](REARCHITECTURE.md#scenes) | `40ba9e9` |
| `13-cohort`: which souls are there | `interpretations/regions/` | `40ba9e9` |
| `14-lock`: all of this by scene | the view by [scene](REARCHITECTURE.md#scenes) | `0e00478` |
| `15-digest`: a retelling in English and Japanese | nothing. It repeated the mistakes of the lock, such as *San Francesco* for San Pietro in *Par.* 24, and if one is wanted it is better made anew from the view | `0e00478` |

Of the 298 boundaries inside the cantos, 223 are where `01-scenes` has one and 69 within three verses. In 85 of the 142 places where the
`location` of `14-lock` changes there is no boundary now; most name the same place in other words, or a place that is only spoken of. That list was
looked through and not read against the verse.

`dante-dravidian` read some of these files and is adapted later.

The first redesign, two calls to a model for each scene, came between v1 and the present design. Its results are in
[`interpretations/RESULTS.md`](interpretations/RESULTS.md), its code and the long design document in commit `3020d9b`.
