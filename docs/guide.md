# Cinoc — user guide

The [README](../README.md) gets a first report out in two minutes. This guide is
everything it leaves out: what Cinoc measures and why, the run config, recipes,
corpora, structured correction, the web app, extensibility and development.

## Why Cinoc exists

Transcribing heritage documents — medieval manuscripts, early printed books, 19th‑century press — is no longer a single OCR call. It is a **pipeline**, and AI has multiplied the ways to build one:

- an **OCR** engine feeding an **LLM** post‑corrector — does the LLM *fix* errors, or *invent* plausible text the original never contained?
- a **VLM** transcribing straight from the image, with or without **layout segmentation** first;
- a **post‑correction LLM** paired with **anti‑hallucination** measurement — how much does it rewrite that was already correct?

Existing OCR benchmarks were not built for this. They assume one engine, clean modern text, and a single error rate. Heritage material breaks all three assumptions, and **AI breaks the metrics themselves**:

- **CER/WER are no longer enough.** A pipeline can lower the character error rate while *hallucinating* named entities, destroying diacritics, modernising archaic spellings, or mangling dates and folio numbers — exactly the things a historian actually cites.
- **A pipeline that wins on one corpus loses on another.** What is best for 19th‑century print is not what is best for a 15th‑century hand.
- **The "best" pipeline depends on who is asking.** An institution may weigh **cost**, **throughput**, results **per region** vs **per page**, or robustness on a specific stratum — differently. Cinoc never declares a winner; it gives you the numbers and the inference of the hypotheses you declared, and the judgement stays yours.

Cinoc is the bench you run **before** committing a corpus to a pipeline: reproducible, engine‑agnostic, and honest about what it does and does not measure.

*(Screenshots are in the [README](../README.md#screenshots).)*

---

## What you can build and measure

### Pipelines (composed, not hard‑wired)

| Pipeline | What it does |
|---|---|
| **OCR / HTR** | Tesseract · Kraken · Pero · Calamari · Mistral OCR · Google Vision · Azure Document Intelligence |
| **OCR → LLM** (`text_only`) | an OCR engine, then an LLM corrects the text |
| **OCR → VLM** (`text_and_image`) | an OCR engine, then a VLM sees **image + text** together |
| **VLM zero‑shot** | a VLM transcribes the image directly, no OCR upstream |
| **Image preprocessing** (`image → image`) | deskew and binarise before reading, so you can measure whether restoring the page actually lowers the error rate — instead of asserting it from a quality score. The angle is **searched**, the threshold is **computed from the image** (Otsu); no magic constant decides anything. |
| **Reading order** (`layout → layout`) | put the blocks back in the order a human reads them. On a two‑column page, reading top‑to‑bottom interleaves the columns and the text becomes unusable — a dedicated metric (Kendall distance) attributes that damage to the *ordering*, where CER alone cannot tell it apart from a bad transcription. |
| **Hybrid** (seg → reco → ALTO) | layout segmentation → recognition **per region** (fan‑out) by **any OCR or a VLM (zero‑shot) per block** → assembled ALTO XML |
| **Structured post‑correction** (ALTO → ALTO) | take **existing** ALTO and correct it *inside* the layout — every line keeps its identifier, so before/after is **known**, not guessed by aligning two lists of lines. Rules (offline, deterministic) or a local LLM via Ollama. |
| **Chained correction** (`corrected_text → corrected_text`) | a second corrector picks up where the first left off — a fast pass then a careful one, or structured correction then textual. The `refine` mode is the only one whose input *and* output are corrected text, which is what makes a chain expressible at all. |
| **Engine fusion** (N × `raw_text` → `raw_text`) | run several engines and **combine** them by per‑token majority vote, instead of only ranking them. It fixes what one engine gets wrong where the others are right — and is powerless when they all fail the same way, which is exactly what the bench is there to tell you. |
| **PAGE XML export** (`layout → page_xml`) | the format eScriptorium, Transkribus and OCR-D read back. Unlike ALTO, PAGE carries the **reading order explicitly** — so an order you corrected survives the export instead of having to be baked into the block sequence. |
| **+ NER** (optional terminal step) | `text → entities`, scored if the corpus carries entity ground truth |

Engines are **interchangeable bricks** behind a single `Module` protocol. Heavy dependencies are **optional extras**: an engine is always listed, and tells you clearly if it needs its extra or API key instead of crashing.

### Metrics (built for the AI era)

Far beyond CER/WER — every family ships with its own report section, and every metric declares its **category** and its **unit**:

- **established** — conforms to a named reference and is checked against an oracle (CER, WER, MER against jiwer; cMER against the HIPE‑OCRepair scorer). Only these are **ranked** and get rank analyses and exploratory inference rows (a declared hypothesis may bear on any metric);
- **adapted** — a justified variant of a named reference (diplomatic CER, bag of words, full‑text recall, FCA…);
- **exploratory** — no named reference yet (unanchored trigrams, archaism rates, numerical sequences…). Not wrong — just not valid enough to rank on. Adapted and exploratory metrics stay **diagnostic**, marked as such in the report.

The families:

- **Character / word** — CER, diplomatic CER, WER, MER, median/min/max, Gini concentration; and two metrics that keep punctuation out of the word count: `wer_words` (words split on whitespace, punctuation stripped at the start and end of each word — the OCR‑D evaluation rule: `trois ;` against `trois;` costs nothing) and `punct_er` (edit distance over the sequence of punctuation marks, per reference mark: a wrong mark is counted here, not in `wer_words`). `wer` itself still splits on whitespace, like jiwer.
- **Sign inventory** *(detailed mode, or `--analyses sign_inventory`)* — before any score, the signs the ground truth and an output write differently, one‑sidedly and across many documents: probably a writing convention (apostrophe, dash, space before `;`), not a reading error. It counts every sign that is not a letter, digit or blank, and the spaces stuck to punctuation, and flags a sign when its more frequent side has at least 20 occurrences in at least 10 documents and (max + 1) / (min + 1) ≥ 8. A heuristic with no published equivalent; the thresholds are written in the result and the report shows the table at its top. No metric changes.
- **Error shares and risk profile** *(detailed mode, or `--analyses error_shares`)* — each type of error (and its nature: writing convention, ground‑truth defect, misreading) as a share of the rate, which adds up to the published edits, the rate **without conventions**, then per 10,000 ground‑truth characters the replaced words, wrong digits, modernised or archaised spellings, lost and added passages, replaced text, and the truncated outputs, next to a declared reference pipeline. Exploratory, read with the occurrence counts.
- **Philology** — diacritics, MUFI (Medieval Unicode) overlap, abbreviations, early‑modern forms, modern‑archive conventions, Roman numerals, archaism rates (AIR/HCPR).
- **HIPE conformity** — cMER under the HIPE‑OCRepair norm, micro/macro, JSONL export.
- **Correction balance** *(the "did the LLM help?" family)* — improvement/regression/no‑change triplet, pcis, change ratio (CCR), **over‑normalisation** (correct words the corrector degraded), **heavy‑insertion** flags, consecutive‑edit runs, worst regressions. When the corrector reports its own **decisions**, the report also shows what it *refused* to change, and why — a refusal is a result, not a silence.
- **Line identity** — when a pipeline **inherits** its lines from the ground truth (structured post‑correction: `alto_source` then a correction, every step declaring `preserves_region_ids`), before/after are matched **by id and identical geometry** instead of being guessed by alignment: per‑line CER and coverage stop depending on a heuristic. A line whose geometry changed is *lost* and the new one *inserted*; without verified filiation these two metrics are not applicable.
- **Structured data** — survival of dates, foliation, amounts, regnal years (strict form *and* equivalent value).
- **Textual fidelity** — rare‑token recall, lexical modernisation flow.
- **Named entities (NER)** — precision/recall/F1 per category, missed & hallucinated entities, IoU span matching in GT coordinates, plus an **exact‑name** F1 (a misread name is a lost name).
- **Inter‑engine** — Jensen‑Shannon divergence, oracle gap, complementarity; paired inference of the **declared hypotheses** (exact sign flip, Holm per family, CI by inversion) and per‑document **rank analyses** (Wilcoxon / Friedman / Nemenyi by permutation) — *Paired inference and rank analyses*.
- **Per‑line distribution** — percentiles, Gini, catastrophic‑line rate, positional heat‑map.
- **Calibration** — ECE / MCE on engine confidences.
- **Image quality** — sharpness, noise, contrast, skew (per document).
- **Economics** — **measured** tokens × dated price table + **measured** wall‑clock → cost and effective throughput, Pareto fronts, marginal cost per avoided error (no invented CO₂, no estimates).
- **Longitudinal** — OLS trend + Pettitt change‑point across runs (on the `/history` page). A series is (corpus, normalisation profile, failure policy, headline quality, pipeline, view): two failure policies are never in the same series, a regression is only read at equal policy, and each series names its quality and its policy. A history database written before these columns is refused (rebuild it: move the file aside), never read back with an invented policy; the range of `--repeat` names the quality and the policy of each metric.

> Levels that don't apply return **`None`**, never a misleading `0` — an absent measurement is reported as absent.

#### How a corpus score is computed

Every document observation carries the **counts** of its metric family — edits (S, D, I, reference length), errors and reference length, matches (true positives, false positives, missed), or a proportion (k of n) — and the value shown for an engine is the metric computed on the **summed counts**, never an average of per‑document values:

- **CER / WER** = Σ (S + D + I) / Σ reference length. A page whose reference is empty has no CER of its own (*undefined*), but its insertions do count in the corpus CER.
- **F1** (entities, regions, bag of words) = F1 of (Σ tp, Σ fp, Σ fn) — a document without reference entities still brings its false positives.
- **Accuracies** = max(0, 1 − Σ errors / Σ length): the floor at 0 applies to the corpus, and when it is reached the report writes the untruncated error rate and the counts beside the 0.
- The run JSON (`RunResult`, schema 8) stores these counts for every observation (`stat`; `stat_vide` for the empty-output counts of a unit that produced nothing readable) and each document's cluster, so every published aggregate can be recomputed from the JSON alone; the CSV export has the counts in its `statistic` column and, for each aggregate, **one row per quality** (`quality`: `conditional` / `operational`, and `principal`: `true` on the headline one).

**What enters an aggregate.** Each (pipeline, view, metric) is published in **two qualities**, always with its coverage (*n scored / n expected*, and how many expected observations are missing for which reason). The **conditional** quality is the metric on the **complete** observations only; the **operational** quality is what the user actually receives — partial and truncated outputs scored as produced, a failed unit scored as an empty page. `failure_policy` picks the headline one: `exclude` (default) → conditional, `empty_page` → operational (the headline is derived from the policy, never stored a second time in the JSON). An output that cannot be read (invalid layout, bytes that are not UTF‑8) counts as a failure to produce: it is scored as an empty output in the operational quality, never better than an honest empty page; a ground truth that cannot be decoded refuses the run before any engine is called. A pipeline none of whose steps declares a type the view scores is *not in that view*: it has no aggregate there and enters neither its pairwise supports, its ranking nor its tests. A **partial** output (regions a fan‑out lost, correction lines that fell back on the source because the model could not answer) and a **truncated** one are never scored by default and never imputed in silence: their statistic is kept apart (`stat_partielle`), and the coverage counts them. The **macro** is the mean of the per‑document values over the documents whose *reference* defines the score (so it never sees an engine inventing text on a page with no reference — the micro and the *invention outside the reference* analysis do), per document or per cluster as the corpus declares (`cluster_weighting`, `target_population`). The pairwise supports (`comparison` analysis) are the documents both engines have scored; only the global support orders three engines or more — the report shows them (*Paired comparison*), and it sorts its engine tables by that global ranking. Supports, ranking, differences and inference all use the observations of the headline aggregate (complete ones under `exclude`, operational ones under `empty_page`), so a test and the difference it accompanies always share the same support: the report names the observations a rank analysis compared (*complete observations* under `exclude`, *operational observations (failures scored as empty output)* under `empty_page`) and writes beside it the value **of what it compares**: the rank analyses are permutation tests over per‑document rates, so each engine's **per‑document mean** CER on that support is written (*per‑document mean (test unit)*, whatever the corpus's `cluster_weighting`), with its size — not the micro CER, which also counts pages with an empty reference, nor the per‑cluster macro, which stays in the engine table; the rank analyses cover D^M for **every** established metric (MER and cMER included: a page with an empty reference is outside the analysis, even though an engine inventing text there has a defined MER). The engine table shows each engine on its own support. Wherever a headline value is written (key measures, engine comparison, engine profile, layout structure, and `cinoc compare` for each of its two runs), the other quality is written beside it with its coverage *scored/expected* when it differs, under a legend; "Compare a run" (the widget embedded in the report) does the same for the loaded run and for this one, says the policy, hence the quality, of each run, and refuses a run JSON without `schema_version`, of any schema other than the current one (9), or whose `schema_version` is not an integer (`9.0`, `"9"`; re‑score it from its archive: `cinoc run --resume-dir <archive> --offline`). A pipeline that is not in a view has no row in that view's per‑document tables, nor a `document` row in the CSV; its failures stay in the execution sections. A correction pipeline whose units did not all declare their line outcomes (an archive written before the declaration, a unit read back without it) publishes **no** line count, in the JSON or the report: *classes not declared by the archive*, never a partial sum or a zero (a failed unit has produced nothing to declare and does not count) — the pipeline's `line_outcomes_status` says so (`declared`, `not_declared`, or `null` for a pipeline with no step that declares line classes), under the default analyses as with the `decisions` one; a corrector whose units all failed is `declared` with null counts. 

**Inference (conditional).** Nothing here is a metrological guarantee: a p or a CI is *confirmatory* only for a comparison the spec **declared before the experiment** (`evaluation.hypotheses`: a `primary` and a `secondary` family of `(view, metric, estimand, pair)`, `estimand` being `micro` or `macro`, Δ = first − second of the pair, plus a `seed`), by a validated procedure, under its conditions. The procedure is the **exact sign flip** (SF) per unit — the document, or the cluster the corpus declares: A and B are exchanged within each unit, the p is enumerated up to 2^16 exchanges and drawn beyond (`B = max(9 999, ⌈m/α⌉ − 1)` draws of `PCG64(seed)`, units sorted by the smallest document id of their cluster), and the CI is the inversion of the same test, `{δ : p(δ) > α}`, under a constant effect (it is one piece, and unbounded on a side exactly when the inversion does not bound it — no other rule: five units with a nonzero denominator never bound it, but a page with an empty reference and inserted text can). Holm corrects each declared family at α = 0.05; a row that cannot be computed keeps its place in it (p = 1); each row publishes `n_nonzero`, the units whose difference at δ = 0 is not zero (a page with an empty reference but inserted text counts): the smallest p SF can return is 2^(1 − `n_nonzero`), and *no rejection is possible* exactly when that exceeds α/m. The report states, for each family, `m`, `n₀ = ⌈1 + log₂(m/α)⌉` and that verdict. SF works in **exact arithmetic**: macro scalars are the exact fractions of their statistics, put over a common denominator, no floating-point tolerance. SF applies to the micro Δ only when the denominator is fixed by the reference (edit rates, text per region, recalls, proportions over reference units); for accuracies, F1, MER, cMER, precisions, `unanchored_trigrams`, `air` and τ the micro Δ is *not estimable* (the point Δ is published, with its reason), and a metric with no macro has no macro row. Without a declaration, no confirmatory inference and no corrected p is published; `--analyses toutes` (or `paired_inference`) adds the exploratory rows of every other comparison of the established metrics, with their raw p. The rank analyses — Wilcoxon per pair, Friedman and Nemenyi from three pipelines — are published apart (`rank_analyses`), never as a test of the micro or the macro; units are sorted by id before any computation, and under declared clusters they run on the per-cluster aggregates (the cluster's macro under the declared weighting; the published size is the number of clusters): exact permutation laws with explicit `PermutationMethod`, ranks on exact fractions, never the χ² nor scipy's `auto`. No per‑engine CI is published (no marginal procedure is validated). The history trends keep their *exploratory* label.

**Alignment convention (S, D, I).** Several minimum‑cost alignments can exist (*ab* → *ba*: two substitutions, or one deletion and one insertion). Cinoc always keeps the one that **maximises substitutions**; this fixes S, D and I. The total S + D + I — hence CER and WER — is the same for every minimum‑cost alignment, so CER and WER equal jiwer's. The split is not: jiwer keeps the alignment its back‑trace finds first, so **`ins_rate`, `del_rate`, MER and cMER can differ from jiwer on such ties** (*a b* → *b a*: MER 1.0 in Cinoc, 0.667 in jiwer). Cinoc's choice does not depend on a library's traversal order, which is what makes the counts reproducible. (The highlighted diffs and confusion lists still follow the library's alignment: same total, possibly another split on ties.)

**One matching for regions and entity spans.** Detection, per‑region CER, reading order, merges and splits, and the named‑entity spans all use the **same** matching, page by page, on the leaf regions: the largest number of admissible pairs (IoU ≥ 1/2, inclusive, `2·|∩| ≥ |∪|` in integers in a common frame — never a float, never dependent on the page's width), then the largest Σ IoU, then the smallest Σ edit distance of the matched texts (an absent text is `""`), then a canonical order — key `(y0, x0, y1, x1, text, reading rank)`, so no declaration index is ever read — ; no identifier either. **Regions with no location** (no geometry, a box of non-positive width or height, or a page with no integer size) are outside **every** structure metric on both sides (no pair, no fp/fn, no matched, lost or inserted text, no relation), and the document says so (`unlocalized_reference` / `unlocalized_hypothesis`); a page where no reference region is located is left out, and if that is every page the metrics are not applicable. A composed block that carries lines of its own is a matching unit; a region that the reading order does not name is ordered with no other by the reference, and read after the named ones in the canonical `(y0, x0, y1, x1, text, id)` order; an id cited twice in the order is refused by the domain. It is computed exactly per connected component of the admissibility graph (integer weights, integer Hungarian assignment). **Per‑region CER** counts the edits of the matched pairs **plus** the unmatched output text **plus** the unmatched reference text: losing a region is never better scored than a typo. A layout that **descends from the ground truth** (`alto_source` then steps that declare `preserves_region_ids` — a **fan-out** step is filial when its input layout is, its recogniser declares nothing —, whose records show the ground‑truth bytes were **read** — `StepRecord.reads`; a location a brick only probed, like `alto_source`'s other candidate files, is not a read, `files_read`; `preserves_region_ids` belongs to the validated, computed definition) keeps its inherited pairs (same id, same page, identical geometry), fixed before the optimisation; its `region_detection`, `region_merge_rate`, `region_split_rate` and `region_ref_overlap` are *not applicable* (`regions_inherited`): they would measure no segmentation. Merges, splits and overlaps of the reference are counted apart (proportions outside the bijection); a merge of regions that directly follow one another in an ordered group of the reference's reading order and are stacked in one column, or a split into stacked pieces (a horizontal cut), is **allowable** — the OCR reads it without damage, as in PRImA's evaluation framework — and is counted apart from the merges and splits that disrupt reading (`region_merge_allowable_rate`, `region_split_allowable_rate`, D-402). **Why a metric was not measured is published, and shown.** An observation that is not applicable carries its reason: `not_in_view` (a property of the **pipeline**: no step returns a type the view scores), `level_absent` (the level the metric reads is missing for **this document**: unlocalized ground truth or output, an absent text level — declared by the module, `layout_text_level` — or a ground truth without that level), `no_ground_truth`, `not_transcribed`, `regions_inherited`. The report's *Applicability and qualifiers* section lists, for every view that has some, the reason and the qualifiers (`unlocalized_reference`, `unlocalized_hypothesis`, `order_by_id`) with their number **of documents** per pipeline; a view with no applicable observation stays visible with its reason. **Reading order** is a partial order (`LayoutPage.reading_order`: ids and `OrderGroup(ordered, members)`): the τ counts only the pairs the reference orders (an unordered PAGE group — marginalia — orders nothing). The text a view scores comes from **one** projection, `cinoc.formats.layout_text.layout_text` — one line per line, `\n` between lines, members of an unordered group sorted by the box of their union, their text, then id (a member with no geometry last, by id, and the observation carries the label `order_by_id`): this view imposes an order where the ground truth imposes none; `fca` is the metric insensitive to the order of lines. Calibration judges a token correct when each of its words is aligned **in equality** by M1's lexicographic alignment path, traced back from the end (diagonal, then deletion, then insertion) — never a library's path. The dataset standardisation (`<id>.gt.txt`) uses the same single projection. The fan‑out refuses a multi‑page layout with a single page image, and splits a sub‑layout line that contains line separators into one line per part (`<id>.<k>`, no geometry; informative step issue `line_split`).

**Lines, for segmentation quality control.** The `structure` view also scores **localized lines** (a line without geometry is not applicable). The engine is the same single matching; only what counts as a candidate changes: two lines are candidates when they overlap over at least half the smaller height **and** half the smaller width, in integers — the thickness a convention gives a line (a wide ALTO box, a tight polygon) cannot separate them, and neighbouring lines that touch are not confused. `line_detection` is the F1 of the bijection; outside it, `line_split_rate` (a ground-truth line with several output candidates), `line_merge_rate` (an output line with several ground-truth candidates — two columns, or two stacked lines), `line_missed_char_rate` (the ground-truth **characters** on lines no output line touches: text no recogniser will recover without re-segmenting), `line_spurious_rate` (output lines touching nothing) and `line_cross_region_rate` (output lines spanning lines of several ground-truth regions). A ground truth judges only **inside its blocks**: an output line with less than half its area over the ground truth's localized leaf regions is neither right nor wrong — it leaves the matching and is counted in `line_outside_reference_rate` (a ground truth with no localized block restricts nothing). A ground truth may also declare **excluded zones** (`GroundTruthRef.exclusions`, a JSON file in its own frame; `cinoc corpus qc` picks up `<name>.exclusions.json`): what lies at least half inside a zone leaves **both** sides before any structure metric — lines and leaf regions of the ground truth and of the output — and `"refused": true` keeps the whole page out of the measure (`gt_refused`), see [`qc-segmentation.md`](qc-segmentation.md). A view that compares two layouts **as text** (a hand‑written `layout_to_text` projection) removes the zones from both before projecting them. Zones only apply to a layout: a run where one side is plain text — a text ground truth that declares zones, or a text output scored against a ground truth that has some — is refused before any engine is called, since the output's text inside the zones would count as insertions the ground truth no longer has (D-437). The last three divide by the **output's** lines: no micro interval, no macro. They are diagnostics: whether to keep a segmentation is decided on the CER with the recogniser held constant ([`qc-segmentation.md`](qc-segmentation.md)).

**Exact arithmetic.** Counts are integers; the only fractional input summed in a statistic is a token confidence (calibration), read as the exact value of its IEEE‑754 double. Each published number is converted to a float **once**, rounded to nearest.

---

## Invariants

- **Deterministic scoring** — same outputs + same spec + same code → identical metrics. Replaying frozen outputs (`precomputed`) gives identical artifacts (same hash); two reports differ only by their timestamps and measured durations.
- **Traced, not guaranteed, inference** — a remote or stochastic engine (cloud API, LLM/VLM, even at temperature 0) is *not* deterministic: Cinoc records what was asked and measures the spread (`--repeat`), it does not promise the same transcription twice.
- **Reproducible** — every run carries a `RunManifest`: code version, the effective settings of every module (requested model, prompt, defaults, endpoint), module versions, engine binaries, the installed Python distributions (`dependencies_lock`), the Unicode database version the normalisation depends on, and its **identity**: the corpus as it was read (a SHA‑256 per image and per ground truth, summed up in `corpus_identity`), the **protocol** (`protocol`: view specs, metric definitions, normalisation profiles, Unicode version and the SHA‑256 of the sources of `domain`, `formats` and `evaluation` — the same on every machine that carries the same sources) and the **environment** that computed it (`protocol_environment`: the compiled extensions loaded, their versions, the platform). Each per‑document score carries an `observation_id` (the output scored, the ground truth **of that document**, the protocol, the view, the metric): correcting the ground truth of another document does not change it. The **model the provider says it served** is published per step, not in the manifest.
- **Anti‑hallucination** — no LLM writes a single word of the report; every figure is an auditable function of the inputs.
- **Secure** — hardened XML (`safe_parse_xml`: no DTD/DOCTYPE/external entity/network), all user paths validated (anti‑traversal), anti‑SSRF on remote fetches, and an **opt‑in** public *fail‑closed* mode for protecting a key on a public Space (only the free base runs).

---

## Known limits

What Cinoc does not do, or does at a cost, written where a user will read it:

- **`dlopen` escapes the environment snapshot.** The environment recorded with a step lists the shared libraries the process mapped and those `ld.so --list` (`otool -L` on macOS) reports for each binary. A library a subprocess opens at run time with `dlopen` is in neither: it is not recorded, and changing it does not forbid reusing a record.
- **Twin composite blocks.** Two composite blocks with the same union of boxes and the same text, one of which carries an unlocalized line, are told apart by their identifier: renaming identifiers can then change the reading order the text view imposes (a violation of the identifier‑independence rule found in 5,000 random draws of the review).
- **A dense matching component is costly.** Regions are matched per connected component of the admissibility graph, exactly (integer assignment). A component where every reference region overlaps every output region is the worst case: 52 s at 300 × 300 regions (measured at `de98c5f`), 3.4 s since ties are broken by ranks (`0da5e6f`). Real pages (tens of regions, mostly disjoint components) take milliseconds.
- **Exact macro sign‑flip is not free.** The exact paired sign‑flip test on the macro (per‑unit) estimand enumerates in integers: about 1.3 s at 500 units, 6 s at 2,000 units.
- **The history does not tell excluded characters apart.** A history series is (corpus, normalisation profile, failure policy, headline quality, pipeline, view): two runs that differ only by `--char-exclude` fall in the same series, and the jump between them can read as a trend or a change‑point. Keep one `--char-exclude` per corpus, or read `cinoc compare`, which names a view defined otherwise (D-425).
- **The `entites` view does not normalise entities.** It is declared under the default profile (`flat_text`) like every view, but `ner_f1` and `ner_f1_exact` compare the entities as written: the profile is a label there, not a treatment.
- **Correction and calibration analyses read the plain‑text ground truth.** The correction balance and the calibration read the corpus's `RAW_TEXT` ground truth directly, not the view's resolution: on a corpus that has both a manual transcription and an OCR reference, they are computed against the manual one, also under the OCR‑reference view; on a corpus whose only ground truth is a layout, they are absent.
- **Integrity is not authenticity.** An archive's checks prove its **integrity** — the bag matches its manifests and nothing was added. They prove its **authenticity** only if the root fingerprint is compared to an anchor obtained elsewhere (verdict `confirmed`); without it the verdict is `integrity only`.

---

## Architecture — eight concentric layers

A layer may import **only** layers more internal than itself. This is enforced mechanically by the architecture test‑suite. The envelope is dimensioned for the full scope; surface (engines, metrics, renderers) is filled in incrementally.

```mermaid
flowchart LR
    domain --> formats --> evaluation --> pipeline --> adapters --> app --> reports --> interfaces
```

| Layer | Role |
|---|---|
| **domain** | pure types & contracts (Pydantic, frozen) — `Artifact`, `PipelineSpec`, `RunResult`, `RunManifest`, `CanonicalLayout` |
| **formats** | ALTO / PAGE / text parsing & writing, XML hardening, normalisation profiles |
| **evaluation** | metrics, statistical tests, projectors, the `RunResult` assembler — pure compute, no I/O |
| **pipeline** | the executable `Module` protocol, cooperative cancellation/deadline, **region fan‑out** |
| **adapters** | engine wrappers (OCR/HTR/VLM/LLM), segmenters, storage, corpus importers |
| **app** | orchestration, run planning, job runner, corpus & report stores |
| **reports** | the self‑contained interactive HTML report (server‑rendered SVG, zero compute JS) |
| **interfaces** | thin transport — CLI and the FastAPI web app / HF Space |

A transcription pipeline is composed declaratively and executed left‑to‑right:

```mermaid
flowchart LR
    IMG[Image] --> SEG[Segmenter] --> LAY[Layout: regions]
    LAY --> FAN[Per-region OCR — fan-out]
    IMG --> FAN
    FAN --> FILL[Filled layout] --> ALTO[ALTO XML]
    IMG -. OCR-only .-> OCR[OCR] --> TXT[Text] --> LLM[LLM post-correction] --> COR[Corrected text]
```

---

## Installation

Requires **Python ≥ 3.11**.

```bash
pip install "cinoc @ git+https://github.com/maribakulj/cinoc"   # until 1.0 is on PyPI: then `pip install cinoc`
pip install "cinoc[serve,images] @ git+https://github.com/maribakulj/cinoc"   # + the local web app, real thumbnails
pip install -e ".[dev]"          # from a clone: core + dev tooling
pip install -e ".[dev,serve]"    # + local web app
```

Heavy dependencies are **optional extras** — install only what you use:

| Brick | Extra | Notes |
|---|---|---|
| Tesseract (OCR) | — | the `tesseract` binary and its language data; Cinoc runs the binary itself (no Python wrapper) |
| Kraken · Pero · Calamari (local HTR/OCR) | `[kraken]` `[pero]` `[calamari]` | not deployed on the Space |
| OpenAI · Anthropic · Mistral (LLM/VLM, Mistral OCR) | `[openai]` `[anthropic]` `[mistral]` | API key; SDKs pinned by major version (`openai` 3.x, `anthropic` 2.x, `mistralai` 3.x) |
| Ollama (local LLM/VLM) | — | a running Ollama server |
| Google Vision · Azure Document Intelligence | — | REST, API key |
| PP‑DocLayout segmenter (local) | `[segment]` | PaddleX + weights |
| DocLayout‑YOLO segmenter (local) | `[yolo]` | pip only; weights pulled from the Hub on first run |
| D'AlemBERT quality scorer (selective post‑correction) | `[qe]` | `torch` + `transformers<5` |
| Image preprocessing | `[images]` | Pillow to decode; the maths are plain numpy |
| Named‑entity step (NER) | `[ner]` | spaCy + a model (`spacy download …`) |
| Structured post‑correction (ALTO → ALTO) | `[saknussemm]` | `saknussemm` from PyPI, exact version pinned |
| HuggingFace import / publish | `[huggingface]` | `datasets` + `huggingface_hub` |
| Real report thumbnails | `[images]` | Pillow (graceful fallback without) |
| Export to MLflow (`cinoc export mlflow`) | `[mlflow]` | `mlflow-skinny` 3.x, the client only |

A remote segmenter needs no local extra — it delegates to a HuggingFace object‑detection endpoint (swap the model by swapping the URL).

---

## Quickstart

```bash
cinoc demo  --output report.html                 # demo report, no engine required
cinoc corpus import gallica ark:/12148/bpt6k5619759j  # fetch a corpus, write corpus.yaml
cinoc run   config.yaml --check                  # validate + print the plan, run nothing
cinoc run   config.yaml -o report.html           # run a benchmark described in YAML
cinoc run   config.yaml --lang en -o report.html # the same report in English (demo too)
cinoc run   config.yaml --report-dir bundle/     # folder report (HTML + separate images)
cinoc run   config.yaml --json run.json          # also export the machine-readable RunResult
cinoc run   config.yaml --alto-dir corpus/       # keep the ALTO: <doc>.<pipeline>.alto.xml
cinoc run   config.yaml --resume-dir cache/    # keep the run's cache; resume from it
cinoc run   config.yaml --resume-dir cache/ --offline  # re-score the cache, no call
cinoc archive seal cache/ --spec config.yaml --result run.json -o campaign/  # seal it (BagIt)
cinoc hybrid images/ --out images/              # segment → per-block OCR → one ALTO per page
cinoc hybrid images/ --segment-only --out seg/   # stop at the layout, one LAYOUT per page
cinoc inspect images/ --layouts seg=seg/         # draw those layouts over the pages, no ground truth
cinoc correct alto/ -o report.html               # post-correct existing ALTO, inside the layout
cinoc correct corpus/ --pipeline ocr_simple_tesseract  # …or the ALTO a Cinoc run wrote
cinoc compare a.json b.json -o diff.html         # compare two runs (deltas; --lang en)
cinoc history runs.db --pipeline tesseract       # one pipeline's series over time
cinoc history runs.db --threshold 0.01           # or: which pipelines regressed
cinoc query run.json --metric cer --order desc   # the worst pages first, with their provenance
cinoc query run.json --document page_012        # everything the run says about one page
cinoc serve --port 8080                          # local web app
```

While it runs, `cinoc run` (like `cinoc correct` and `cinoc hybrid`) prints one line per finished unit on the error output — `[3/16] ocr_simple · tesseract · page_001 — fait` (or `échec`, `tronquée`, `partielle`, `relue de l'archive`) — the count the web app streams to its progress bar; the standard output stays what a script reads. It ends with a tally of its units (pipeline × document) and exits **0** when every unit produced an output, **3** when at least one failed — the report is still written and lists them, with their reason — and **1** when the run could not be done at all (invalid spec, incomplete archive offline…). The `RunResult` carries no absolute local path, with or without a run config's folder: image references and failure messages are relative to that folder, as the config writes them, and the report reads them back from there; a reference that is neither a URL nor relative has none. Tesseract is run **once per page** for all its outputs (text, word confidences, ALTO when asked) — it used to read each page two or three times; its ALTO names the image by its file name, never by the machine's path — with `OMP_THREAD_LIMIT=1` given to the binary unless you set it yourself: parallelism comes from `--workers`, and an unbounded OpenMP per process made parallel runs time out. The Tesseract language data a run reads (a SHA‑256 of each `*.traineddata` in the `tessdata` folder `--list-langs` names) is part of the step's **definition**, validated before a record is read back: another `fra.traineddata` re-runs the step, under the same key. `--check` (and a spec submitted on the web) refuses a language that is not installed, naming the installed ones. A step that exceeds its time limit fails with the reason *stopped (deadline)*, not *engine*: under contention a 2‑second page can exceed 120 s, and that says nothing about the engine. Every remote engine runs under a finite time limit, retries included — **600 s** per step for OpenAI, Anthropic, Mistral and Ollama, **120 s** for Mistral OCR, Azure and Google — set per engine with the same `timeout:` key as Tesseract in `adapter_kwargs`. Retries happen once, in Cinoc (429, 5xx, cut connections; SDK retries are off), within that limit and interrupted by cancellation; every billable attempt is counted in the economics, including the pages and tokens billed to a unit that then failed. `cinoc compare` writes its decimals the way the report language does (`0,0500` in French, `--lang en` for `0.0500`) and names each side by its run, its file name and its start time, so two runs of the same spec stay apart. An OCR-D processor (`ocrd`, command line only) runs on a METS workspace the brick writes itself — one process per processor, no `ocrd workspace` calls — and `processor: ocrd-a,ocrd-b` chains several, group to group; stopping the run kills the processor in flight. A unit with at least one step read back from the cache (`--resume-dir`) is marked in the `RunResult` (`resumed`), and each step line says whether it was `reread` and in which run it was `produced_in` (run id, repetition): the duration of a re-read step is the one of its first execution, shown with ↺ and kept apart from what this run measured. A run's execution lines list one line per recorded step (outcome, usage, served model — `[]` for a local engine, *unknown* when a remote model's answer does not say which one served —, declared issues and line counts); a step downstream of a failed one has no record and a view that scores it reads *step not reached*, while a view scoring an upstream step keeps its reading. An engine that returns a type its step does not declare fails that step (`undeclared_output_type`); the sidecars `native_json` and `confidences` travel without being declared.

### Recipes — a named shape, not a blank canvas

The typed graph admits hundreds of valid pipeline shapes. They don't fit in a form, and a node editor would be both heavy to build and hostile to use. A **recipe** is the third way: a proven shape, named by its intent — *historic multi-column press* — of which you only fill in the bricks.

```bash
cinoc list recipes
cinoc run corpus.yaml --recipe ocr_simple --set ocr.lang=fra+deu --check
cinoc run corpus.yaml --recipe ocr_simple --recipe vlm_seul \
    --brick vlm=ollama --set vlm.model=MODEL --metric-profile essentiel -o report.html
```

`--recipe` instantiates a recipe on the corpus of a YAML file holding only a `corpus:` block — the one `cinoc corpus import` writes — through the very function the web page calls: same queue, same scoring options, same report. `--brick step=brick` picks a step's brick, `--set step.setting=value` sets one of its settings (the value is read as in YAML: `300` is an integer); without a prefix an assignment applies to every recipe of the queue that has that step, `N:` targets the N-th (`--brick 2:ocr=kraken`, to run the same recipe under two engines). An assignment no recipe would read is refused, named. Everything after is plain `cinoc run`: `--check`, the settings check, `--resume-dir`, `--json`.

A recipe declares **roles**, never types: the builder knows each role's typed signature, so a recipe cannot describe a mis-wired pipeline — it can only name a role that doesn't exist, which shows up at load time. The four LLM/VLM modes each have their role — `correction` (text), `refine`, `zero_shot` (the model reads the page: recipe `vlm_seul`) and `text_and_image` (it corrects the OCR text while seeing the image: `ocr_puis_vlm`). Recipes are **data**, like normalisation profiles and curated prompts: adding one is a YAML file, not a code change.

**Recipes are the composer.** In the web app, the *New run* page lists them under *Compose another chain* (FR/EN) — OCR only, OCR then LLM, OCR then a model that sees the image, a vision model reading the page, *segment then read each block*, historic press, three engines and a vote, correcting an existing ALTO. Pick one, choose a brick per step; what a brick requires (a model, an address) is asked at once, its other declared settings (language, ALTO export, prompt — free or curated —, token cap, correction producer…) sit in a *Settings* fold, and an optional step — named entities, the assembled ALTO of the hybrid — is one tick away (`--with ner` on the command line). Every chain, ticked or composed, joins **one** compared run, whatever its shape; the configuration export carries the whole request — minus its secrets, asked again on import. There is a single pipeline builder behind the page, `cinoc run --recipe`, `cinoc hybrid` and `cinoc correct`: the last two are the recipes `segmentation_puis_lecture` and `alto_corrige`.

**One scoring policy.** However a pipeline is described — a recipe from the page, `cinoc run --recipe`, `cinoc correct`, or a hand-written spec — it is scored under the **same views**: `texte` with the chosen metric profile (`standard` by default), `texte (lignes)` when the ground truth has lines, the OCR-reference view when the corpus carries one, `structure` (detection, text per region, lines by identity, reading order) when a pipeline produces a layout **and** the corpus has one to judge it, `entites` likewise for named entities. A view that could score nothing is not declared; a corpus without any ground truth keeps the text view, unscored. The scoring options — normalisation, excluded characters, metric profile — apply to every entry (`--normalization`, `--char-exclude`, `--metric-profile` on `cinoc run --recipe` and `cinoc correct`). The normalisation and excluded characters also apply to the `structure` view: its text measures (`region_cer`, `reference_region_cer`, `reference_group_cer`, `line_identity_cer`) compare the text of each line under that convention, **line by line** — a profile that mends hyphenation mends nothing across two lines of a layout. The profile is applied to the layouts before anything reads them, so the text tie‑break of line matching and the lengths that weight lost lines read the prepared text too (D-435). **One naming rule.** A pipeline is named by its recipe, then what sets it apart: the brick of every step that offers a choice, with its model when it has one, and the optional steps retained — `ocr_simple · tesseract`, `ocr_puis_llm · tesseract → ollama (qwen2.5vl:3b)`, `segmentation_puis_lecture · tesseract_layout → tesseract + alto`. The brick is written even when it is the default, so a name never changes meaning when a default does. The same pipeline therefore carries the same name from the page, the command line or `cinoc correct`, and `cinoc compare` pairs its lines; what stays identical (same bricks and models, another prompt) is numbered `#2` within the run. The name does not carry the settings (it enters the archive key: renaming would re-run every archive), so the report writes what sets two such pipelines apart next to their name — `ocr_simple · tesseract` *ocr.lang=eng*, `ocr_simple · tesseract #2` *ocr.lang=fra* —, in the ranking tables and the pipeline composition. Before any delta, `cinoc compare` names what makes the two runs not comparable — another failure policy, another corpus (or one whose identity a run does not publish), another protocol, a view defined otherwise — at the top of the comparison and on the error output (D-425). Likewise, when `cinoc compare` pairs two pipelines of the same name that are not built the same way (another brick, a setting, a module version, as the two manifests record them), it says so on the error output and at the top of the comparison — `ocr.lang : fra -> eng` —: their delta mixes the effect of that difference into the change you meant to measure. Operational settings (a host, a time limit) are named too: the manifest does not set them apart.

### Knowing what your install can do

The `/engines` page, the composer's model dropdowns and the normalisation preview all read probes that live in the `app` layer. `cinoc list` reads the same ones, in text:

```bash
cinoc --version                    # the version every run stamps in its manifest
cinoc list engines                 # engines, segmenters, NER — and *why* one is unavailable
cinoc list engines tesseract       # the settings a brick accepts: type, default, bounds
cinoc list models anthropic        # the models your key allows, asked live; vision and lifecycle when declared
cinoc list models ollama           # the models installed on the server (--host), with their digest
cinoc list profiles                # the normalisation profiles
cinoc list prompts                 # the curated period prompts
cinoc list recipes                 # named pipeline shapes, and what you get to choose
```

An unavailable engine is never hidden: it says what it needs — an extra, a binary, an API key — instead of quietly not being there.

**Models are asked of the provider, never coded.** `cinoc list models`, the composer's model list (`/api/models/{provider}`) and `cinoc run --check` call one function, which asks OpenAI, Anthropic and Mistral (`models.list`) or the Ollama server (`/api/tags`) **live**. Vision, OCR and lifecycle (deprecated, retired, dates) are shown only when the provider declares them — OpenAI declares neither vision nor lifecycle, so it reads "vision unknown", never "no vision". There is **no default model**: a spec that does not name one is refused, with the list of models available — or the reason the list could not be read (no key, SDK missing, server unreachable). `cinoc run --check` also refuses a model the provider does not offer (an Anthropic alias is resolved, an Ollama name without tag reads as `:latest`); when the provider cannot be reached it says the model is unverified instead of refusing. An Ollama model is traced by the **digest** of its weights (`/api/tags`), in the manifest (`system_binaries_lock`) and in the step's definition, validated before a record is read back: re-pulling a tag onto new weights is a new model, and its units are re-run, not re-read. Prices stay data (`pricing.json`): no provider API publishes them.

A profile is judged on a text, not on its name, so you can try one before committing a run to it:

```bash
cinoc list profiles --preview "Il eſtoit vne fois" --profile heritage
cinoc list profiles --preview "ABC" --config my-normalisation.yaml
```

Nothing is persisted — a custom config is applied on the fly, exactly as in the web preview.

### The run config

`cinoc run` takes a full `RunSpec` in YAML — a corpus, candidate pipelines, and the views that score them. A **runnable, commented example** lives in the repository, from a clone (`pip install` does not ship `examples/`; [browse it on GitHub](https://github.com/maribakulj/cinoc/tree/main/examples)):

```bash
cinoc run examples/config.yaml --check     # read the plan first
cinoc run examples/config.yaml -o report.html
```

It needs **no engine and no network**: it replays frozen outputs through `precomputed`, so it works before you install anything. The page images it names (`corpus/folio_001.png`…) are not shipped, and it says so: `precomputed` does not read the image, so the run passes and the report shows a synthetic preview instead of a thumbnail. Swap `precomputed:<label>` for `tesseract`, `openai`, `kraken`… for a real run. A test loads *and runs* every example in `examples/`, so they cannot go stale.

Two flags worth knowing. A step must declare its `output_types`: a spec with a step that declares none is refused at load — by `--check`, `cinoc run` and the web spec upload alike — naming the step, since a view cannot see a step that declares nothing. `--check` validates the file and prints what would run without executing it — a benchmark spec commits billed API calls and hours of compute, so reading it first is not a luxury. It also counts the **billed calls** — every step of a provider `pricing.json` bills by the token or by the page, once per document and per repetition — and prices what can be bounded before any call: a page engine's pages, and a token model's output **ceiling** (`max_tokens` × output rate); a token model's input depends on the image and is said to be unbounded, never guessed. `--budget N` refuses, before any call, a run that would make more than N billed calls; a step run once per region has a call count known only after segmentation, so it cannot run under a budget. Without `--budget` there is no ceiling. `cinoc run`, the web app and the agent path all launch a run through one function (`app.run_case`), so a check added there holds for every one of them. `cinoc correct`, `cinoc hybrid` and `cinoc demo` do not go through it: they take no `--budget`. `--alto-dir` keeps the ALTO a run produced: without it, an ALTO your spec asked for dies with the temporary workspace. By default a run computes the metrics only (**fast mode**); `--analyses toutes` — the *Detailed mode* box of the benchmark page — also computes the **analyses**: the correction balance (what improved, got worse, was rewritten) and the corrector's decisions that the correction recipes announce, the exploratory inference rows, the error taxonomy… When a run scores several views, each view has its own declared hypotheses and rank analysis, named beside it: a difference can appear under `texte (lignes)`, which counts line breaks, and be absent under `texte`.

**Scoring an intermediate step.** A view scores the output of the most downstream step that produces one of its `candidate_types`. Name a step with `target_step` to score an earlier one — every step's output is kept, so an ablation (OCR alone vs. OCR + correction) is measured **in one run, without re-executing the prefix**:

```yaml
evaluation:
  views:
  - name: ocr_only            # the OCR step, before correction
    candidate_types: [raw_text, corrected_text]
    target_step: ocr
    metric_names: [cer]
  - name: corrected           # no target: the last step that produces text
    candidate_types: [raw_text, corrected_text]
    metric_names: [cer]
```

A target that some pipeline of the run does not have is refused when the spec is loaded, and the report's methodology says which step a targeted view scores.

**Normalisation.** A view that names no `normalization_profile` gets `flat_text`: NFC, invisible characters removed, and every whitespace run — line breaks included — reduced to one space, so an engine that unrolls its lines is not charged one substitution per line. Curly and straight apostrophes, long s and the like stay distinct: content equivalences belong to the corpus's own convention, a named view — `flat_apostrophes` for a corpus that writes its apostrophes either way, `faithful_copy` for a ground truth transcribed as a faithful copy, which keeps its hyphenation, punctuation and spaces: straight or curly apostrophe, `¬`, `‐` (U+2010), `‑` (U+2011, non‑breaking) or `-` hyphen, thin, no‑break or plain space count as one sign, and nothing is joined or forgiven (D-436). `normalization_profile: null` asks for the raw comparison. Every planned run — any recipe, correction included — also scores text under a second view, `texte (lignes)` (`keep_line_breaks`: line breaks counted), when the ground truth has lines — it carries the per-line analysis and is the figure to set beside dinglehopper's, which counts the line break. The report writes each view's profile, and what it means, next to its figure.

**Declaring what the ground truth is.** A corpus may carry an optional `transcription:` block (K3b, D-450): its level, the form it uses for each writing convention, and who produced it.

```yaml
corpus:
  name: bnl-presse
  transcription:
    level: ocrd-2                    # ocrd-1 | ocrd-2 | ocrd-3 | other
    conventions:                     # convention id (formats/text/conventions.yaml) -> form the GT writes
      apostrophe: "’"                # one of its forms, or its canonical form
      dash: "—"
    no_space_before: ";:!?"          # the GT never puts a space before these signs
    producer:                        # who produced the GT: human | ocr | model
      kind: model
      name: mistral-5-flash
      family: mistral                # optional
```

An unknown convention id, or a form that is not one of that convention's forms or its canonical form, is refused when the spec is loaded (`--check`, `cinoc run` and the web spec upload alike), naming it. The sign inventory reads the block: a flagged sign the ground truth declares is shown as a *declared convention* (an expected gap, no longer a question), a flagged sign the data contradict as a *declaration contradicted*; an undeclared one stays an open question. Only signs the inventory already flags are judged. The producer drives a warning, never a refusal: a pipeline with a step whose adapter name or `model` setting contains the producer's `name` or `family` (case-insensitive substring, three characters at least) is advantaged by construction, since a ground truth produced by a model favours that model and its family. `cinoc run --check` prints the note, and the report marks the pipeline with a warning next to its scores in *Key measures*. A `human` producer matches nothing; the rule does not see an aliased model or a family named otherwise. The declaration changes no metric.

**A profile a view defines.** A view may define its own normalisation profile as data instead of naming a built-in one: `normalization_profile` is then its name (not a built-in's), and `custom_profile` its definition — the fields of a profile plus `conventions`, a list of convention ids whose substitutions are added to its table.

```yaml
evaluation:
  views:
  - name: texte
    candidate_types: [raw_text]
    normalization_profile: bnl_presse
    custom_profile:
      conventions: [apostrophe, dash, long_s]
      whitespace: flat
      caseless: false
```

The definition is validated when the spec is loaded (an unknown field or convention is refused; so is a built-in's name, or one name defined differently by two views). The protocol records the profile by **content** (the expanded substitution table), so two runs with the same definition have the same protocol, and an inline profile with a built-in's content scores exactly like it. It is reachable from the web through the full-spec door, like the CLI (the web run form only offers built-in names), and `cinoc list profiles --preview` accepts the same `conventions` key.

**The rate ladder: what each convention costs.** A view may declare `ladder:`, an ordered list of convention ids. Cinoc derives one extra view per rung — the view itself plus conventions 1..k folded on top of its profile, k = 1..n — each normalised by a real profile built from data (so its full content enters the protocol, like `custom_profile`), and scores `cer` and `wer_words` (never any analysis) on each. The last rung is exactly the profile that folds every convention of the ladder.

```yaml
evaluation:
  views:
  - name: texte
    candidate_types: [raw_text]
    normalization_profile: flat_text
    metric_names: [cer, wer_words]
    ladder: [apostrophe, dash, long_s]   # strict, then + apostrophe, + dash, + long_s
```

Without `ladder:`, the first text view with a profile follows the conventions the ground truth declares (`corpus.transcription.conventions`, in their order); `ladder: []` switches that off. It adds two metrics per rung and nothing else, so the fast mode stays the default (D-313). The report gets a section, *What each convention costs*, right after the key measures: for each pipeline, its rate and its published rank at each rung, the rank-test p of the rung, and a flag — **The ranking changes at this rung (+ convention)** — wherever the published ranking differs from the previous rung's. The other sections show only the declared views. An unknown or repeated convention, a view without a profile (`normalization_profile: null`), a view that scores neither `cer` nor `wer_words`, or a profile that contradicts a convention, is refused when the spec is loaded. A declared hypothesis cannot target a rung (rungs do not exist when the spec is validated). `punctuation_space` is not a ladder step yet. Like `custom_profile`, the ladder is a spec field: it is reachable from the web through the full-spec door and from `cinoc run SPEC.yaml`; the web recipe form does not offer it.

**Error shares and the risk profile: what the conventions weigh, and what a generative model gets wrong.** Two sections read one analysis, `error_shares` (D-454, schema 9), asked for by name (`analyses: [error_shares]`, `--analyses error_shares`) or by the detailed mode; the fast mode, the default, computes nothing of it (D-313). It is built **at run time** from the very texts the CER compares (no `cinoc errors build`, no cache): each block of edits of the character alignment is typed by the rules of `error_types.yaml` (the same as `cinoc errors`), each type has a nature (`convention`, `truth`, `error`), and the edits of the types **add up, to the unit, to the published edits**: a type's share is its edits over the ground-truth characters, and the rate **without conventions** removes the edits of nature `convention` (what `cinoc errors rates --without-nature convention` gives on the same run). An exploratory reading: under a profile that folds these differences the alignment would change, and the rate with it. It is computed for the views that score `cer`. A `grapheme` view (the default) is read only when no scored text of the view has a grapheme of several code points (on such a text the edits are counted in graphemes while the occurrences are in code points, and would not add up); otherwise the section says so explicitly for that view, and `character_unit: codepoint` restores the shares.

The second section, *Risk profile*, reuses it: for each pipeline, the occurrences per 10,000 ground-truth characters of `replaced_word`, `digit`, `old_spelling`, `passage_lost`, `passage_added` and `text_replaced`, and the number of documents whose output is **truncated** (fewer than a declared share of the ground-truth characters; default one half). A reference pipeline, if declared, is the landmark: each rate is shown with its ratio to the reference's.

```yaml
evaluation:
  analyses: [error_shares]          # or toutes
  risk_profile:                     # optional: both fields have a default
    reference_pipeline: tesseract   # a pipeline of the run, e.g. the classical OCR
    truncation_threshold: 0.5       # truncated = output shorter than 50 % of the reference
```

Declaring `risk_profile` without asking for `error_shares`, or naming a pipeline the run does not have, is refused when the spec is loaded (`--check`). The two sections come right after the key measures and the rate ladder; their glossary cards are in the dialog. The declaration is a spec field: the full-spec door and `cinoc run SPEC.yaml` read it, the web run form does not offer it (declared in the parity guard).

**Fidelity probes: does the output copy what is printed?** A model that reads the image can rewrite spelling: modernise an old print (`donneroit` → `donnerait`), archaise a modern one (`avait` → `avoit`) or "correct" a misprint that a diplomatic transcription keeps (`ponr` → `pour`). Those are one- or two-character edits, drowned in the CER. A corpus document may declare `probes:` — forms a person checked on the image and the ground truth keeps (D-452, exploratory; the idea of FaithC4, 2026):

```yaml
corpus:
  documents:
  - id: presse-1845-0012
    image_uri: images/0012.png
    ground_truths: [{type: raw_text, uri: gt/0012.txt}]
    probes:
    - {form: ponr, kind: misprint, note: "p-o-n-r on the image"}   # misprint | old_spelling | other
    - {form: avoit, kind: old_spelling}
evaluation:
  views:
  - name: texte
    candidate_types: [raw_text]
    metric_names: [cer, rewrite_rate]
```

`rewrite_rate` is the share of probe occurrences the output does **not** copy. It reads the texts of the view (profile applied to the ground truth, the output **and** the form): each occurrence of the form in the reference (left to right, without overlap — a form that comes back twice counts twice) is located in the character alignment, and the aligned part of the output must be identical to it. A changed letter, an omitted word or a character inserted inside is a rewrite. A document without a probe is out of the expected set (`level_absent`); with no probe at all the metric is undefined. The statistic is (rewritten occurrences, occurrences): micro and macro work as for any proportion. The report shows it with the other metrics (philological group, marked exploratory), and its card says what it is not: probes are chosen by a person, the counts are small — read the rate next to the number of occurrences, never alone. A probe whose form is not in the normalised ground truth of a view that scores `rewrite_rate` is refused when the spec is loaded (`--check`, `cinoc run` and the web spec upload alike), naming the document and the probe. There is no split by kind yet: only the global rate. The declaration is a spec field, so it is reachable from the web through the full-spec door and from `cinoc run SPEC.yaml`; the web recipe form does not offer it.

**The character unit: code point or grapheme.** The CER counts extended grapheme clusters by default (D-455); before, it counted Unicode code points. A letter written with a combining mark (`uͤ` = `u` + U+0364, `q̃` = `q` + U+0303, common in early-modern and medieval transcriptions) costs 2 in code points when it is misread or dropped, and an output that writes it in another normalisation form costs an edit even after NFC when no precomposed form exists. A view may declare `character_unit` (D-453): `grapheme` (the default) or `codepoint`. `cer`, `cer_diplo`, `char_accuracy` and the character confusions of the diagnostics count extended grapheme clusters (UAX #29, as the OCR-D evaluation specification and dinglehopper do), and the reference length is the number of graphemes. The field is always written in the serialised view (manifest, protocol), never omitted, and a `RunResult` older than schema 9 is refused, so a file without it is never read at the new default.

```yaml
evaluation:
  views:
    - name: text
      candidate_types: [raw_text]
      character_unit: codepoint     # default: grapheme
```

The segmenter is written with the standard library only (`cinoc/formats/text/graphemes.py`): combining marks, ZWJ sequences, variation selectors, emoji modifiers, regional-indicator pairs, CR LF and Hangul jamos are implemented; Prepend (GB9b) and Indic conjuncts (GB9c) are not. On French text in NFC, graphemes and code points are the same, so the figures are identical (checked on `corpus/37-GT-BNL`). The unit is part of the view, therefore of the protocol: two runs with different units never share a definition. The other character-level metrics and analyses (per-line and per-region CER, taxonomy, error index, diff, archaic and diacritic metrics, `rewrite_rate`) stay on code points. Grapheme became the default of new specs on 2026-12-21 (maintainer decision A-C6, D-455).

**LLM and VLM settings.** The four providers (`openai`, `anthropic`, `mistral`, `ollama`) — and `mistral_ocr` — require a `model` in `adapter_kwargs` (no default: see `cinoc list models`); in a recipe, a chain's upstream OCR step takes its own (`--set ocr.model=…`, or the OCR step's field on the page). They take the same settings, with the same defaults: `temperature: 0`, `seed: 0`, `max_tokens: 8192`, `top_p` left to the provider; `ollama` adds `num_ctx: 16384` (its own default silently truncates the input). The manifest records the **effective** values, defaults included — the requested `model`, the `role`, the `prompt` (the default one when none is set) and the endpoint (`base_url`: the instance's own for `openai`, see below; Anthropic's own for `anthropic` — `ANTHROPIC_BASE_URL` is **no longer read**, only warned about; the `host` for `ollama`; written without credentials) — next to the model the provider says it **served** (`served_models` of each step's record, read in the run's execution lines — not in the manifest: `gpt-4o-mini` asked, `gpt-4o-mini-2024-07-18` served; *unknown* when a remote answer does not say). Costs are priced on the served model when it is known; one missing from the price table shows as "unknown price", never as zero. Anthropic's API no longer accepts `temperature`/`top_p` and has no seed: setting one there is refused, and the manifest says `null`. A response cut by its token limit is not scored as complete: the unit is marked `truncated` — scored on its actual output, and listed as such in the report, the JSON and the CSV. A refused or failed generation makes the unit fail (`engine`).

```yaml
adapter_kwargs:
  "ollama:vlm": {label: vlm, model: "qwen2.5vl:3b", role: zero_shot, max_tokens: 4096, num_ctx: 16384}
  "ollama:fix": {label: fix, model: "qwen2.5vl:3b", role: text_only, prompt_name: correction_press_19c_european}
```

`prompt_name` names a curated prompt (`cinoc list prompts`) — the same list the web composer's settings fold offers; `prompt` sets a free one; not both. It is the prompt's **text** that reaches the adapter, the manifest and the fingerprint: naming a curated prompt or pasting it gives the same unit.

**Every setting is read, or refused.** Each brick declares the settings it accepts — name, type, default, bounds (`cinoc list engines <brick>`). A setting it does not declare is refused **by name** — `tempreature: 0.5` → *unknown setting 'tempreature' — did you mean 'temperature'?* —, as are a wrong type, an out-of-range value and settings for a brick no step uses; at `cinoc run --check`, at the run, and when a spec is submitted to the web app (422). Before, such a setting passed `--check` and was silently ignored. `timeout`, `api_key_env`, `self_hosted` and `prompt_name` are operational: in the manifest, not in the step's fingerprint — raising a time limit to rescue one slow page does not re-run the pages already read.

**Self-hosted OpenAI-compatible servers.** An `openai` instance can target any OpenAI-compatible server — vLLM, SGLang, Ollama's `/v1`, a local server — through its own settings, so one run can compare OpenAI and your server side by side:

```yaml
adapter_kwargs:
  "openai:remote": {label: remote, model: gpt-4o-mini, role: zero_shot}
  "openai:local":
    label: local
    model: "qwen2.5vl:3b"
    role: zero_shot
    base_url: "http://127.0.0.1:11434/v1"   # http(s) only; no credentials, query string or fragment
    self_hosted: true                         # a server you run: no provider price
    # api_key_env: VLLM_API_KEY               # the NAME of the variable holding its key
```

- `base_url` is per instance; the process-wide `OPENAI_BASE_URL` is **no longer read**. It is written to the manifest — a server address, not a secret — without its trailing `/` (`…/v1/` and `…/v1` are the same server, and OpenAI's own endpoint keeps its price), and is part of the step's fingerprint: two servers are never taken for the same unit.
- `api_key_env` names the environment variable that holds the key — never the key itself. Without `base_url`, it defaults to `OPENAI_API_KEY`; **with** a `base_url`, there is no default key — your OpenAI key does not go to another server unless you name it — and a server without authentication (vLLM or SGLang without `--api-key`, Ollama) gets a placeholder. A named variable that is unset or empty fails the unit with its name.
- `self_hosted: true` (only with a `base_url`) tells the economics section the server is yours: its cost is machine time, its tokens are shown but not billed, and the report says **self-hosted** — never OpenAI's price for a server that is not OpenAI. A custom `base_url` without it (a paid gateway, say) shows as "unknown price", naming the host. Like `api_key_env` and `timeout`, it is an *operational* setting: written to the manifest, kept **out of the step's fingerprint** — declaring it does not re-run an archived inference.
- Network slots are per **server** (`host:port`), not per provider: a slow local server does not hold back OpenAI calls, and two instances on the same server share its slots (`CINOC_NETWORK_CONCURRENCY`, default 3) — the native `ollama` adapter included: it and an `openai` instance on `…:11434/v1` share one server's slots.
- Availability is judged per **instance**: a self-hosted instance (a `base_url`, no `api_key_env`) does not need `OPENAI_API_KEY` — a spec submitted through the web app is no longer refused (409) for lacking it.
- Through the web app (submitted spec), a `base_url` (or the `endpoint` of Granite Docling, on the segmentation preview too) must be on the operator's allowlist, `CINOC_MODEL_HOSTS` — the same list as the Ollama host of structured post-correction; `api_key_env` is refused over HTTP (it would send a server variable to the spec's host), as is any endpoint setting on a public instance.

**Recognising the lines of a given segmentation.** A step with `fanout: true` runs its recogniser once per **region** of its input `layout` (`crop: true` cuts each block out of the page image). With `fanout_unit: line` it runs once per **line** instead — each located line is cut out and read alone, and its text is grafted back into the **unchanged** structure: same regions, lines, identifiers, geometry and reading order. This is the *fixed lines* chain: feed it the source ALTO (`alto_source`) and a recogniser held constant, and the difference in CER with another segmentation is what the segmentation costs. A line that cannot be read (no geometry, or a recognition failure) comes out **empty** and the step declares itself **partial** — its original text is never kept, since it would be another engine's reading; the original words are dropped for the same reason. With Tesseract, read a line as a line with `psm: 7`.

```yaml
- {id: lines, kind: ocr, adapter_name: "tesseract:fra", fanout: true, fanout_unit: line, crop: true,
   input_types: [layout, image], output_types: [layout], inputs_from: {layout: source}}
```

**Native responses are kept.** Every remote engine (`mistral_ocr`, `azure_di`, `google_vision`, the four LLM/VLM providers, and the structured correction when it calls a model) also writes the body the API returned, as a `native_json` sidecar next to its text: canonical JSON (sorted keys), no API key, header or URL. The scored text is only one reading of that body, made by the adapter's own conversion function — so another reading (a better protocol, a layout projection) can be redone from the sidecar without paying for the call again. Sidecars are never scored, and never enter the `RunResult`. They outlive the run in its cache, `--resume-dir`, and in the archive sealed from it (`cinoc archive seal`); without a cache, they disappear with the temporary workspace, like every other output. Mistral OCR answers in Markdown: the text it is scored on is that Markdown with its syntax removed (`#`, `**`, table rules, `![image](…)` links), table rows kept one per line with cells separated by a space. With the `layout` setting on (`--set ocr.layout=true`; off by default, so the step declares a `layout` output only when asked), a response that carries layout blocks (OCR 4 and later) is also projected into a `layout` — one region per block, with its box, label and block-type confidence; a block without a usable box keeps its text but gets no geometry, and a response without blocks gives no layout: the step stays `ok` — a complete text does not become conditional because a layout is missing — and its archive record names the output that is missing (`missing_outputs`): the views reading it are `output_missing`, the others stay available. A spec whose step does not declare an output its settings make it produce (`alto=true` without `alto_xml`, `layout=true` without `layout`) is refused before any call, by `--check` as by `run`. With the setting off, the blocks stay in the `native_json` sidecar. The request asks for blocks and per-block confidences (`include_blocks`, `confidence_scores_granularity: block`) — the reason the SDK is pinned to `mistralai` 3.x, the 1.x neither asking for nor decoding them.

**The cache, and re-scoring without re-running.** `--resume-dir` is the run's **cache**, written **one record per step**: when a step ends — whatever its outcome: ok, truncated, partial, failed or interrupted — its record (outputs, tokens billed, served model, outcome, failure reason and message, the step's definition and the **environment** the process had at that point) is made durable *before the next step starts* (blobs and record `fsync`ed, then renamed, then the folder `fsync`ed), so a crash, a `SIGINT` or a cancellation never loses a step that was paid for. A `SIGINT` (Ctrl‑C) on `cinoc run`, `correct` or `hybrid` triggers the same cooperative cancellation as the web *Stop* button: no step starts after the signal, the step in flight finishes or is interrupted (its record is `failed`, reason `step_cancelled`, and durable), and a second Ctrl‑C kills the process; stopping the web server cancels its jobs the same way. The folder holds `records/<lookup_key>.json` (one file per record), `blobs/<sha256><suffix>` (contents, addressed by their SHA-256, named relatively to the folder so it can move), `environments/<sha256>.json` (the **environment** of a record is a content-addressed blob the record cites by its SHA-256 — the same environment is stored once per cache, and validation reads and re-hashes that blob; the **union** of a run's step environments is one more such blob, whose SHA-256 the manifest publishes as `environment_sha256` — never its content) and `cache.json` (the format marker, written like a record — temporary file, `fsync`, rename, folder `fsync` — and the **only** witness of the format: a folder holding a marker of another format (a cache of the previous format, 4, included), or a non-empty folder with no marker at all (an older cache, a historical archive), is **refused** with a typed error and left untouched, never read, converted nor written — use a fresh folder). A cache is mutable and disposable; it is **not** an archive: the manifest no longer points at it, and nothing in it is a proof. Opening the folder removes the temporary files an interrupted write left behind (`.<name>.<host>.<pid>.<random>.tmp`) — only dead ones: same host and process gone, otherwise older than 24 hours; a live writer's file is never touched. **Two steps decide whether a record is read back.** First it is *found* under its `lookup_key`, which holds only what is known **before** the step runs: the step's declared definition (brick, module version, settings sent — the requested model included), the pipeline's name, the document, the `(type, content_hash)` of every artifact it consumed, the content of the files the module declares reading (`unit_inputs`: a `precomputed` brick reads `<stem>.<label>.txt`) and the repetition id. The page image enters the key through its **declared SHA‑256** (`image_sha256`, which the run computes by reading the image once, or which the spec declares) — the key never reads the corpus file, so a record is found without the image, and a remote image is never downloaded to re‑score. Then it is *validated*: the **computed** part of its definition — computed **with or without a cache**: the identity a run publishes never depends on one being there — the SHA‑256 of the `.py` files on disk of the brick's package that its imports reach (read from the source's AST, **resolved by name without importing anything**, one `import` inside a function included; a dynamic `importlib.import_module` escapes it and the brick declares the module in `dynamic_modules`; a package that rewrites its `__path__` at run time is labelled `resolution_statique`), the weight files a module declares (`weight_paths(settings)`; without it the definition says *weights not declared*), the third‑party distributions reached and the **full** `--version` output of each binary a module names (`system_binaries()`) — and the **environment** the record carries (a SHA‑256 per non‑stdlib module file that `sys.modules` held, per mapped shared library, and per binary and the libraries it loads: `ld.so --list` on Linux, `otool -L` on macOS, *partial* elsewhere, written) must equal what **this** process resolves today, **by name**: a module the current process finds elsewhere (another venv, a homonym earlier on `sys.path`) is refused even though the file the record names is intact. A record that fails validation is re‑run and **replaced** under the same key, in the cache only. The environment is a **superset** of what the step loaded (it also holds what other steps loaded), so it depends on neither the order of the steps nor that of the documents; changing a file any step loaded, or a library, forbids reusing the record. The Cinoc version, the run id and the operational settings (`timeout`…) are **not** in the key nor in the definition: a metric fixed in a later release re‑scores the cache without paying for a single call again (but editing a `.py` of the closure of a brick, or of anything a process had loaded, re‑runs the steps concerned). A record is **never shared between pipelines** — the pipeline's name is part of its key (a brick receives it in its context), so two pipelines of the same step each pay and keep their own; only the **blobs** (the contents) are shared, one file per content. What a run does with the cache is an explicit **mode**, never inferred from the presence of a folder: `fresh` executes every step and writes the cache without ever reading it (the web app's mode: each job has its own cache); `resume` (`--resume-dir`) re-reads a step whose record is `ok` or `truncated` **and valid** — the cause of a truncation, `max_tokens`, is a setting sent, hence in the key — and **retries** `partial` and `failed` ones, even after an operational setting was raised; a retried step's new record replaces the old one under the same key, and the steps downstream re-run only if what they consume changed; `rescore` (`--offline`) re-reads **everything**, failures included, without calling any engine and without writing, validating, probing a binary or downloading an image, and fails naming the units if a record is missing — never produced, or produced by another module version, endpoint or repetition — instead of running it. `resume` and `rescore` require a cache. A run launched from the web keeps its cache in the data directory (`archives/<job>`), re-scorable on the server with the same command. Its error index is built at the end of the job from that cache, by the same function as `cinoc errors build`, when a view scores an indexed metric; the job says whether it was built, not indexable, or failed and why (`GET /api/runs/{id}`, MCP `run_status`) — a failed index never fails the run (D-426). Each step of a unit writes in its **own** folder of the temporary workspace (`<workspace>/<pipeline>/<step>/`): two steps of the same engine never overwrite each other's file, and the report of an upstream step (`target_step`) stays readable when a downstream step fails. With `--repeat N` all repetitions write in the same folder: the repetition index is part of every step's key, so none reads another, and `--offline --repeat N` re‑scores them all — the spread of a stochastic engine can be published and re-checked. Where the spread lives: printed at the end of the run, one line per pipeline · view · metric, widest first, and written beside the report as `<report>.variance.json`. The HTML report carries the **last** run only — a report mixing runs would describe none of them —, so it shows no range.

**The archive: seal, verify, re-score, reproduce.** What is published is not the cache but an **archive**: a [BagIt](https://www.rfc-editor.org/rfc/rfc8493) bag sealed by `cinoc archive seal CACHE --spec SPEC --result RUN.json -o ARCHIVE/`, whose content is all under `data/` — `spec.json` (no origin path, secrets masked), `run_result.json`, `observations.json` (every unit's step records, definition and environment included), `objects/<sha256>.*` (every step's output and every page image) and `ground_truth/<sha256>.*`. BagIt checks **integrity**, not immutability nor authenticity, so Cinoc never writes into a sealed archive and checks it on **every** read: `bagit` re‑hashes the whole bag, each file read is re‑hashed, a file that no manifest lists is refused (also one added at the bag's root, which `bagit` does not see), as are symbolic links, hard links (`st_nlink > 1`, unless `--allow-links`), a `fetch.txt`, a manifest naming a file outside the bag, and an archive whose scalars or aggregates are not exactly what its statistics give (**strict equality**: every document scalar is the finalisation of its statistic, every aggregate that of the combination of the observations — no tolerance). **Authenticity** rests on the **root fingerprint**: the SHA‑256 of the bag's `tagmanifest`, printed by `seal`, written beside the archive (`<archive>.anchor`, never inside it), to be published elsewhere — in the provenance of a campaign — and compared when given (`--anchor`): an attacker who alters the bag *and* regenerates its manifests gets a bag valid for BagIt, and only the anchor refuses it. A signature is out of 1.0. A step output enters the bag by **reflink** where the file system has one, otherwise by copy; a hard link exists only on option (`--hard-links`: it links the copies, so an in‑place write alters them all — hence the re‑hash at each read). `data/run_result.json` is the byte-for-byte file `cinoc run` writes (no re-serialisation), `data/environment.json` the run's environment blob. Every artifact re-read from a cache is re-hashed at each read (a blob altered with the same size and date is refused), a ground truth is always hashed from its bytes (`rescore` included), and `ObservationId` and the corpus identity are computed on the bytes **scored**, never on a declared hash; `seal` recomputes the `ObservationId` of every score from the cache's artifacts and refuses any gap — an archive holds what was scored. Every error reading an archive, tag files included, is a typed `CinocError`; without an anchor the layout of the `tagmanifest` is not authenticated (only the hashes it lists are checked): a written limit, consistent with *integrity only*. A result derived from an archive carries `RunManifest.archive_verdict` (`integrity_only` or `authenticated`) next to `derived_from`, and the report's methodology prints them with the protocol's and corpus's fingerprints (12 hex digits) and the files modified during the run. Written limits of a brick's identity: an undeclared dynamic import of a standard-library name escapes the detection of a homonym that appears after the record; a binary resolved elsewhere in the `PATH` is re-run even when identical (a limit, by caution); an interpreter installed under a path containing `site-packages` has its standard library treated as local (`docs/PLUGINS.md`). Each `StepLine` publishes `record_sha256`, the canonical fingerprint of the step's record as the run produced or re-read it (the content of the record — definition, outcome, served models, consumption without durations, outputs as sorted `[type, content_hash]` pairs — without durations, timestamps, environment reference, `produced_in` or the free-text message); `seal` checks it for **every** step of every unit, scored or not, and refuses a `RunResult` that lacks what it needs to check (protocol, a step line, a view, a pipeline or a document) instead of skipping it; it also compares each archived record's `produced_in` to the one its step line publishes and refuses a gap ("cache rewritten by another run: seal from this run's cache") — an archive attributes production and historical costs to the run it contains. **Four operations, four names, none of which writes the archive.** *Re-reading* (`cinoc archive verify`, `Archive.run_result`): nothing runs, the bytes are the run's. *Metrological reproduction* (`cinoc archive reproduce ARCHIVE -o result.json`): under the **same protocol**, the evaluation is redone from the archived outputs and every sufficient statistic, scalar and aggregate must equal the archive's — strict equality, no engine; a different protocol (the sources of `domain`, `formats` or `evaluation` changed) or a different number is refused; the difference of environment is published (`protocol_environment`), not a failure. *Re-evaluation* (`cinoc archive rescore ARCHIVE -o result.json [--spec other.yaml]`): from the archive alone (its spec, blobs, ground truths — no corpus, no network, no engine), possibly under **another** protocol: new `observation_id`s that cite the archive they derive from (`derived_from` = its root fingerprint), never published under the original identity. *Engine re-execution* (`cinoc archive rerun ARCHIVE -o result.json`): the engines replayed on the archive's inputs — **new outputs**; no identity is promised for a stochastic engine (LLM, sampling), only for a deterministic one under the same definition and environment. Costs are two quantities, never summed: a unit's `usage` is what **this run engaged** (the steps it executed — a run that only reads back engages nothing), `historical_usage` the cost of producing the steps it read back, **per originating run** (`produced_in`); each step line keeps its own. The `economics` analysis publishes the same two: the row of a pipeline is what this run engaged (duration, tokens, pages, cost), its `historical` list the production cost per originating run — never added, not even in a view's prefix; a campaign that wants a total counts each originating run once. Throughput is that of the units this run executed entirely. `rescore` and `reproduce` read the records and the archived spec: they take no module registry and build **no** engine module (the machine that re-reads needs no engine installed); only `rerun(registry=)` does. A `rescore` of a *cache* (`--offline`) still builds its modules without running them — the key derives from their effective settings. Pareto and marginal cost are **not computed** on a run that re-read steps ("non calculé : coûts répartis sur plusieurs runs", see the per-origin costs): comparing what each run engaged would make a re-read pipeline look free. **Memoisation and its scope.** A file's SHA‑256 is memoised for **the run** (once per file) and, across runs of one process, keyed by size, `mtime_ns`, `ctime_ns` and inode; at the end of a run every file hashed is re‑checked (size, `mtime_ns`, inode) and re‑hashed if one moved: those that changed are listed in `RunManifest.modified_during_run` by **name** — the module, shared library, binary or weight file (relative to its declared root) — with both hashes, never an absolute path, and the records written carry the hash read at the start, so the next validation refuses them. Published limit: a write that keeps size, date and inode escapes the end‑of‑run check. Sampling‑based inference outputs are reproducible only under the same protocol **and** the same full environment. `verify` says **integrity only** (`authenticity: not_checked` in the verdict `Archive.open` returns) when no anchor is given, and *authenticity confirmed* (`confirmed`) only when the root fingerprint you pass to `--anchor` equals the archive's; a different one is an error. `<archive>.anchor` is a convenience that an attacker alters together with the archive — passed as `--anchor` it is ignored, with a message: authenticity needs a root fingerprint received through an independent channel (quoted in a commit, in a published provenance). A brick that reads a file next to the corpus (a pre‑computed output) cannot be replayed from the archive alone. `bagit` is a dependency of Cinoc; `ocrd-fork-bagit` (pulled in by OCR‑D, hence by dinglehopper) provides the **same** `bagit` module, and two distributions that write the same file cannot share an environment — so the oracles live in a **separate venv**, called by subprocess (*External oracles*, below), and CI checks that each environment is stable (`pip check` clean, no file written by two distributions).

```bash
cinoc run config.yaml --resume-dir cache/ -o report.html            # run once, keep its cache
cinoc run config.yaml --resume-dir cache/ --offline -o report.html  # re-score, no engine call
```

### Scoring OCR that Cinoc did not produce

`precomputed` is not only a fixture device. It reads `<page>.<label>.txt` sitting
next to the image, which means **any** transcription can enter the bench: a
home-grown script, a commercial service, a colleague's export, or your own run
from last year.

```yaml
pipelines:
  - name: MyOtherTool
    steps:
      - {id: txt, kind: recognition, adapter_name: "precomputed:mytool",
         input_types: [image], output_types: [raw_text]}
adapter_kwargs:
  "precomputed:mytool": {source_label: mytool}
```

Drop `page.mytool.txt` beside `page.jpg`, point the corpus at the folder, and
the whole scoring apparatus applies — same metrics, same normalisation, same
report, side by side with engines Cinoc runs itself.

No engine, no network, no adapter to write. It is the cheapest way to answer
*« is the thing I already use any good? »*, and it is also how you compare a new
pipeline against a frozen baseline without re-running it.

**An ALTO from another tool** enters the same way, through two bricks:
`alto_source` reads `<page>.xml` (or `<page>.alto.xml`) next to the image, and
`layout_to_text` flattens it in reading order — the text that is scored. Put
each image, its ALTO and its transcription side by side (`page_001.png`,
`page_001.xml`, `page_001.gt.txt`), zip them, and import:

```bash
cinoc corpus import zip pages.zip --dest corpus   # writes corpus/corpus.yaml
```

Then add these lines at the end of `corpus/corpus.yaml` — a corpus file becomes
a run file by gaining `pipelines:` and `evaluation:` — and run
`cinoc run corpus/corpus.yaml -o report.html`:

<!-- spec: score-alto -->
```yaml
pipelines:
  - name: my_alto
    steps:
      - {id: source, kind: alto_source, adapter_name: alto_source,
         input_types: [image], output_types: [layout]}
      - {id: text, kind: projection, adapter_name: "layout_to_text:text",
         input_types: [layout], output_types: [raw_text]}
evaluation:
  views:
    - {name: texte, candidate_types: [raw_text], metric_names: [cer, wer]}
adapter_kwargs:
  "layout_to_text:text": {label: text}
```

`cinoc list engines <brick>` prints what a brick consumes and produces and the
settings it requires (`layout_to_text` requires its `label`). The transcription
is what makes the score mean something: without `page_001.gt.txt`, the import
derives the reference from that same ALTO, and the run is refused rather than
publish a zero by construction. For the ALTO a Cinoc run wrote
(`<page>.<pipeline>.alto.xml`), give the source its pipeline:
`"alto_source": {pipeline: ocr_simple_tesseract}`.

`cinoc hybrid --segment-only` stops after segmentation and writes one `<doc>.layout.json` per page — exactly what `precomputed_layout` reads back, so you can segment once and then compare several recognisers on the same layout. These two JSON replays (`precomputed_layout`, `precomputed_region`) are command-line only: a corpus uploaded on the web carries images, `.txt` and `.xml`, never their JSON, so the benchmark page does not offer them.

`cinoc inspect IMAGES --layouts NAME=FOLDER [--layouts NAME2=FOLDER2] --output inspection.html` draws one or several layouts over their page images **without ground truth**: coloured regions by type, reading order, the start of each region's text, one or two layouts at a time. It reads `<image>.layout.json` (what `--segment-only` writes), or an ALTO or PAGE file named after the image. Nothing is matched and nothing is scored — the page is there to be judged by eye, before any ground truth exists. A layout that is missing, unreadable, or whose page does not have the image's proportions is named with its reason, never shown as an empty page.

**Judging layouts in the app.** `--json FILE` also saves the inspection. Put it under `<reports-dir>/inspections/` and `cinoc serve --reports-dir <reports-dir>` lists it on the home page and serves it at `/inspections/<name>`: the same drawing, and under each page one line per layout with its latest verdict and two buttons, *good layout* (good enough to build a ground truth on) or *to resegment*, plus an optional note. Verdicts go to the review notebook beside the inspection (`<name>.carnet.sqlite`); `cinoc notes add FILE --document P --view LAYOUT --status decoupage_bon` writes the same from the command line, and `cinoc notes list FILE --json` reads them back. *Good layout* belongs to people: an agent may propose *to resegment*, never validate. Through MCP (`cinoc mcp --reports-dir <reports-dir>`), an agent lists the inspections (`inspections_list`: title, layouts, pages, and what each page does not show), looks at a page with its layouts drawn on it (`inspection_image`: every layout unless `layers` names some, coloured by region `category` or numbered in reading `order` — never by status, since nothing is matched), and writes its findings to the same notebook (`note_add` with `inspection=` instead of `run=`); on the served page, its latest one reads *agent finding, to be judged* (D-430). A verdict keeps the fingerprint of the inspection it was given on: re-run `cinoc inspect` on redone layouts and earlier verdicts show *on another inspection*. A public instance shows the verdicts and does not write them.

### Getting a corpus

Everything the web app can fetch, the CLI can fetch — same importers, same code, different destination. The web materialises into a server-side store; `cinoc corpus` materialises into **a folder you choose**, next to a `corpus.yaml`:

```bash
cinoc corpus import iiif <manifest-url>       --dest corpus/   # any IIIF manifest
cinoc corpus import gallica ark:/12148/...    --dest corpus/   # Gallica, --no-ocr to skip its OCR
cinoc corpus import escriptorium <url> <pk>   --token ...      # an eScriptorium document
cinoc corpus import hf <owner/dataset>        --split train    # a HuggingFace dataset
cinoc corpus import curated <owner/dataset>   --revision ...   # a curated Cinoc dataset, pinned
cinoc corpus import zip corpus.zip                             # a local archive
cinoc corpus scan pages/ --metadata pages.csv                  # a folder already on disk, read in place

cinoc corpus search "medieval"      # the HTR-United catalogue: where to find it
cinoc corpus discover               # your own curated datasets on HuggingFace
```

**A folder that already is the corpus** — images and their transcriptions side by side on your disk — needs no import and no copy: `cinoc corpus scan <folder>` reads it **in place** and writes `<folder>/corpus.yaml` (or `-o` in the folder or one of its parents: a corpus file is read back confined to its own folder, so one written elsewhere is refused before anything is written). Each image is paired with its ground truth by the ZIP rule: `<name>.gt.txt`, then `<name>.txt`, and the layout `<name>.gt.xml`; a plain `<name>.xml` is **not** a ground truth (most often an OCR's ALTO), and nothing is derived into the folder. An image without ground truth stays a document — the run reads it, without scoring it — and is named in the summary. `--metadata` takes a CSV with a `document` column, the **cluster** in `cluster` (or `ark`, as for `cinoc corpus qc`) and any other column as metadata (`stratum`: the stratum). Declare clusters whenever documents are not independent — lines cut from one page, pages of one issue: without them each document is its own cluster and the intervals are too narrow. The command ends by printing the recipe that scores outputs already lying beside the images, with no spec.

`cinoc corpus search` reads the [HTR-United](https://htr-united.github.io/) catalogue (an embedded sample when it is unreachable — it says so) and gives each entry's address: it **does not download** the corpus. An HTR-United entry is a repository of ALTO or PAGE files in its own layout; fetch it from its source, then import the images and transcriptions (`cinoc corpus import zip`). No command imports an entry by its name.

The other way round, `cinoc corpus standardize` **produces** a curated dataset from a raw folder (`<raw>/page/*.xml` PAGE XML + `<raw>/jpg/*.jpg`): static IIIF derivatives (Image API 3, level 0), the ground truth as text and PAGE, a `corpus.json` and a HuggingFace dataset card carrying the `cinoc-corpus` tag that `discover` looks for. Licence, image rights and attribution are required — a dataset published without them cannot be reused. Publishing is a separate, hand-run step (`scripts/publish_dataset.py`, it needs a write token), so the command has no web counterpart: it writes to the curator's disk.

```bash
cinoc corpus standardize raw/ --dest dataset/ --name "Hofdiarium" --stratum de/17e/kurrent \
  --language de --license cc-by-4.0 --image-rights "Public Domain Mark" --attribution "SLUB Dresden"
python scripts/publish_dataset.py dataset/ owner/hofdiarium   # then: cinoc corpus import curated owner/hofdiarium
```

The written `corpus.yaml` holds the `corpus:` key of a run config, with **paths relative to itself** — move or archive the folder and it still resolves. Complete it in place with `pipelines:` and `evaluation:`, then `cinoc run` it; pasted into a config that lives in another folder, its paths would no longer resolve. Document identifiers are always written quoted (`id: '0009'`), so no YAML reader turns them into numbers.

Two flags carry the honesty of the measurement: `--no-ocr` on Gallica (its OCR is OCR, not a verified transcription — importing it as ground truth changes how every score reads), and `--revision` on a curated dataset (pins the exact data a run was measured against).

An import is **atomic**: if it fails halfway — network, non-conforming source — the partially materialised folder is removed rather than left as a half corpus.

`cinoc correct` takes a folder of page images, each with the ALTO to correct beside it, and benchmarks a post‑corrector on them. The ALTO of another tool is `<name>.xml` (or `<name>.alto.xml`) next to `<name>.png`. The ALTO a Cinoc run wrote — `cinoc run --alto-dir`, `cinoc hybrid --out`, or the web's `alto.zip` unpacked beside the images — is named `<name>.<pipeline>.alto.xml` (the pipeline name reduced to letters, digits, `_` and `-`: `ocr_simple · tesseract` → `ocr_simple_tesseract`); name that pipeline with `--pipeline`. Write it next to the images and correct it in place:

```bash
cinoc run corpus/corpus.yaml --recipe ocr_simple --set ocr.alto=true --alto-dir corpus
cinoc correct corpus --pipeline ocr_simple_tesseract -o correction.html
```

Without `--pipeline`, a folder holding only such files is refused, and the message lists the pipelines it found.

**What the figures measure.** The command says it before running, and the report says it per view. A transcription `<name>.gt.txt` (or `<name>.txt`) beside an image is the **ground truth** — the same rule as a ZIP dropped in the library — and the text is scored against it: a real CER, before and after correction. A layout named `<name>.gt.xml` judges the `structure` view. The ALTO being corrected is **never** its own reference: compared with itself it would score `F1 1.0 · CER 0.0` whatever the corrector does. Without any ground truth, nothing is scored — the report shows what the corrector changed and refused, and says that nothing is an accuracy. `--no-ground-truth` ignores every reference. Two options carry the honesty of the measurement:

```bash
cinoc correct alto/ --ocr-sidecar ocr.json       # feed it real OCR, not the ground truth
cinoc correct alto/ --repeat 5                   # publish a range, never a lone decimal
```

`--ocr-sidecar` is for a **ground‑truth** corpus — an ALTO transcribed by hand: the sidecar replaces the text of its lines with real OCR, and the ALTO itself then becomes the reference of the `structure` view (without the sidecar, the source would read the reference, the corrector would have nothing to correct, and the CER would be zero *by construction* — a tautological zero that looks like an excellent result). `--repeat` runs the same configuration *n* times and writes the spread beside the report: a model at temperature 0 is not deterministic, so any comparison tighter than the widest spread is noise. Use `--producer ollama --model <name>` for a local LLM instead of the offline rules. It ends with the same tally and the same exit codes as `cinoc run`: **3** when a unit failed (the report is still written). It is scored like any run, and takes the same scoring options (`--normalization`, `--char-exclude`, `--metric-profile`); a folder whose only reference is the ALTO (under `--ocr-sidecar`) is scored in `structure` only — there is no plain-text reference to score `texte` against.

The decisions report also counts **review required** lines and preserves their
reasons: the engine retained candidate text that still needs human judgement.
This count is independent of changed/refused/untouched; it is not an approval.

When an archive's decision sidecars carry no declared line class (the format of the early archives), the report writes *line classes not declared by the archive* for that pipeline and counts nothing — never a row of zeros, which would say "this corrector did nothing".
Older reports without this information display “—”. Changed lines lose their
original OCR confidence along with their word boxes; unchanged lines retain
both. This adapter benchmarks text through a canonical layout. It does not
run Saknussemm's original XML rewrite and integrity checks, so a successful
Cinoc run does not certify an XML file for publication.
The `[saknussemm]` extra pins `saknussemm==0.9.0` from PyPI,
the version checked with this bridge. CI requires its installation and import
before the correction tests can pass.

#### A segmentation quality-control corpus

To decide whether a page can be re-OCRed while **keeping the segmentation of its existing ALTO** (typically Gallica's) or must be re-segmented, Cinoc reads a folder where each page has three files: the image `<name>.png`, the **source** ALTO `<name>.xml`, and the ground truth `<name>.gt.xml` — plus, optionally, a CSV with a `document` column, `ark` (the cluster: pages of one volume are not independent) and any other column as metadata (`stratum`).

```bash
cinoc corpus qc pages/ --metadata pages/meta.csv --output corpus.yaml
```

It reads the folder **in place** and writes the YAML of the pages it keeps, plus `corpus.controle.json`: every excluded page with its reason (no source, no ground truth, unreadable file, page without dimensions, **inconsistent proportions** between image, source and ground truth), and every ground truth **suspected of reusing the source's lines** (≥ 70 % of identical lines), which would judge the source against itself. Nothing is dropped silently. The campaign workflow is described in [`qc-segmentation.md`](qc-segmentation.md) (French).

---

## The web app & HuggingFace Space

`cinoc serve` (or the hosted Space) gives you the interactive surface:

- **Corpora** — prepare a corpus: drag‑and‑drop ZIP upload (up to 200 MB, like `cinoc corpus import zip`; 25 MB in public mode — the page states the cap it applies; page images in PNG, JPEG, TIFF, JPEG 2000 or WebP — one table for every import; an ALTO/PAGE named `<name>.gt.xml` is also the layout truth of the `structure` view, while a bare `<name>.xml` — the ALTO that `alto_source` reads — never is), or import from **IIIF / Gallica / eScriptorium / HuggingFace / HTR‑United**. Your curated Cinoc datasets (tagged `cinoc-corpus`) appear **automatically** — your handle is resolved from the Space (`SPACE_ID`) or an HF token, with `CINOC_HF_AUTHOR` as an explicit override; images stay as revision‑pinned remote references (a static‑IIIF layout served from the HF repo), fetched automatically — SSRF‑hardened, size‑capped — when a run needs the pixels.
- **New run** (D‑442) — starts from a question. *Compare chains*: tick the ones whose engines are ready here, or compose another from the **recipes** — named, proven shapes such as *OCR then LLM*, *segment then read each block* or *historic multi‑column press* — whose bricks and settings you choose (an unavailable brick is greyed out, with the reason). *Check a segmentation*: the campaign of `cinoc run --qc-segmentation`, its chains set by the protocol; you choose the recognizer, the segmenter, the unit and, if you want one, the sorting rule. *Correct an ALTO*: structured post‑correction. Each question lists only the corpora that can answer it. Beside the form, **What will run** gives the pages × chains × passes, the paid calls and the warnings of `cinoc run --check`, recomputed at every change — or why the launch would be refused. *Advanced settings* hold the metric profile, the normalization, the number of passes (`--repeat`; the summary then shows the spread) and the cap on paid calls (`--budget`): **0 on the page**, so a billed engine runs only once you raise it. Segmenting recipes offer a **layout preview**. In public mode only the first question is asked, for one pass.
- **Structured post-correction** — point it at a corpus of existing ALTO and correct it *inside* the layout, with the same producers as `cinoc correct` (offline rules, or a local LLM through Ollama — the server only talks to a model server on the operator's allowlist, `CINOC_MODEL_HOSTS`, comma‑separated, `localhost,127.0.0.1` by default — the same list guards an OpenAI-compatible `base_url`; any other host is refused with `403`, whether it comes from this form or from a submitted spec). The corpus must carry a **separate** transcription beside its ALTO: without one the reference is extracted from the ALTO itself, the corrector would start from the very text it is scored against, and the launcher refuses the run rather than publish a meaningless number. The ALTO a Cinoc run wrote (`<name>.<pipeline>.alto.xml`, the files of a report's `alto.zip`, named as `--alto-dir` names them) is read with the source's `pipeline` setting, in the recipe's *Settings* fold — never as a reference.
- **Recipes and specs** — pick a named recipe and fill in the bricks, or drop a full `RunSpec` (*Save or load a request* on the *New run* page) and run **any** shape the graph admits. A submitted spec never carries its own corpus: that comes from your library, because a spec holds file URIs and accepting them from a client would turn the launcher into a remote disk reader. YAML aliases are refused in a submitted spec (an alias bomb of under a kilobyte expands into minutes of validation). The spec door is **closed in public mode**: a recipe queue is bounded (16 entries), a spec is not.
- **Stop** — a running benchmark has a *Stop* button: it triggers the same cooperative cancellation as Ctrl‑C on the command line (`RunControl`). The call in flight is cut, not waited for: a Tesseract page is stopped (its process terminated, then killed), an Ollama generation is streamed and cut within a second — even while the image is still being encoded (it used to take ~2 minutes on CPU). Cloud SDK calls (OpenAI, Anthropic, Mistral) still return at the end of the HTTP request in flight. A stopped run writes **no** report, partial or otherwise — the steps it paid for stay in its cache.
- **Secrets stay out of exports** — a setting a brick declares secret (the remote segmenter's token) is never written to the exported configuration: the export goes through the server, which removes it and names it (`withheld_secrets`); on import the page asks for it again, and the launcher refuses an entry whose secret was not re-entered — it is never guessed. It does not reach the `RunResult`, the report, the job state or a refusal message either.
- **Runs** — every served run with its corpus, its pipelines, its pages, the range of its CERs and what it lacks (pages not scored, a view without a measure); a search box; two runs side by side (`/compare`, the figures of `cinoc compare`: what prevents reading a gap is said before the table, and no run is declared better). The run in progress is shown there with its *Stop* button, and recalled on every page — except in public mode, where a job id would let a visitor stop someone else's run. Longitudinal trends open from this page.
- **A run's Summary** (`/reports/<name>/summary`, D‑441) — where a run opens: one row per pipeline, in the order of the report's global ranking, with one dot per page, the corpus value and the time per page; the pages with the most errors; five questions to unfold (which errors, which pages, is the gap solid, at what cost, how was it made), each linked to the report sections that detail it. Then **what this run does not show**, by reason: not computed because the run is in fast mode (with the command that computes it from the cache), needing a view or a step the run did not declare, or nothing to show. Tabs lead to *Pages*, *Errors* and the **full report**, unchanged at `/reports/<name>`.

**Where the server keeps its data.** Uploaded corpora (each with its `corpus.yaml`, read back at start‑up), the `RunResult` of every run launched from the page, their archives, their ALTO exports and the history live in one **data folder**, printed when `cinoc serve` starts. It is, in this order: `CINOC_DATA_DIR`; `/data/cinoc` when a writable `/data` is mounted (a Space's persistent storage); otherwise a per‑user folder — `$XDG_DATA_HOME/cinoc` or `~/.local/share/cinoc` on Linux, `~/Library/Application Support/cinoc` on macOS, `%LOCALAPPDATA%\cinoc` on Windows — so a restart finds them again. In **public mode** the last resort stays a temporary folder, and uploads and ALTO exports are always temporary: an exposed server does not keep on its disk, from one start to the next, what visitors dropped on it. (The default used to be a new temporary folder at every start: everything done in the page was lost on restart.)

By default an instance runs its engines with the operator's own key (no gate). The **opt‑in** public mode (`CINOC_PUBLIC_MODE=true`) makes a deployment *fail‑closed* — only the free first‑party base (Tesseract — no key, no billed call) runs; cloud engines and third‑party plugins are refused (`403`), and a dropped ZIP is capped at 25 MB instead of 200 — for protecting a key on a *public* Space. See [`deploy/`](../deploy/) for the HuggingFace Space image.

Report **flavors**, four of them, differing only in *where the pixels come from* — the report itself just receives `{document: href}`:

| Flavor | Images | For |
|---|---|---|
| **Single file** | inlined base64 | one file to archive or email; capped at a few hundred documents |
| **Folder / ZIP** | written beside the HTML | offline reading at any size (`cinoc run --report-dir`, or the web download) |
| **IIIF / HF references** | fetched from the published dataset | a light HTML over pinned remote data — the report takes such links as they are, but no command writes one yet (after 1.0) |
| **Served** | produced on demand by the web app | **runs of thousands of pages** — no cap, nothing pre-encoded, the browser loads only what it shows |

The served flavor is what `GET /reports/{name}` uses: the gallery is paginated and every card is lazy, so a 5000-page run opens without a 50 MB download and without silently dropping the previews past the cap. The report is **bilingual FR/EN** (`?lang=en`).

**Serving a report made on the command line.** `cinoc serve --reports-dir <folder>` serves every `RunResult` JSON of that folder, and reads its images **against that folder**: a `RunResult` names its images relative to the folder of the run config that produced it (`corpus/folio_001.png`), so write `--json` beside the config — `cinoc run corpus/corpus.yaml --json corpus/run.json`, then `cinoc serve --reports-dir corpus`. A run launched from the page reads its images against the uploaded corpora instead. Either way the server reads no file outside that root: a `../` or an absolute path that leaves it (a `RunResult` written before relative paths) loses its image, and the report falls back to its synthetic preview. A report deposited in the same folder as the server's data directory (`CINOC_DATA_DIR`) cannot be told apart from a run of the server, and is read like one.

## Reading runs with an agent

`cinoc query` asks a `RunResult` a question; `cinoc mcp` lets an agent ask it. Both call one function, which **sorts and filters what the run published and computes nothing**: every number comes with its run, view, metric, pipeline and support (*n scored / n expected*), and a missing value comes with its reason (the axis that set it aside), never a zero. A view, metric, pipeline or document the run does not know is refused by name — a typo never returns an empty list that would pass for an answer.

```bash
cinoc query run.json                                  # aggregates, coverage, failed units
cinoc query run.json --view texte --metric cer --order desc --limit 20
cinoc query run.json --document page_012              # every observation, every step outcome
cinoc query run.json --metric cer --order desc --json # the agent's answer, as JSON
cinoc mcp --reports-dir runs/                         # MCP over stdio (pip install 'cinoc[mcp]')
cinoc mcp --reports-dir runs/ --specs-dir runs/specs/ --budget 20   # … and the agent may launch
```

**The error index.** `cinoc errors build run.json --spec config.yaml --resume-dir cache/` re‑scores the run from its cache (no engine call) — the repetition the `RunResult` publishes, the last one of `--repeat` — and writes `run.errors.sqlite` beside the `RunResult`: every block of text edits of every page, under every pipeline and view, with the ground‑truth text, the text read and their context. Each view has **one** indexed metric, named in every answer: `cer` when the view scores it; otherwise — a segmentation‑QC campaign scores layouts only — the metric of its triage rule, else `reference_group_cer`, else `reference_region_cer`, whose region‑by‑region text pairs are laid end to end (D‑416). A run that scores none of them is refused rather than indexed empty. It never contradicts the run: the substitutions, deletions and insertions of each page's occurrences must add up **exactly** to the statistic the `RunResult` publishes for that metric (their sum, for a per‑region CER, which publishes only its number of errors), or the index is refused and not written — a cache that is not this run's cannot slip through. The re‑scoring must also find the same **observation** (ground truth and output, by their fingerprints, under the same views and profiles) — a run scored by an earlier version of Cinoc can still be indexed as long as its counts are found again: a ground truth corrected since the run can give the same counts on another text, and is refused (D‑418). The index carries the fingerprint of the `RunResult` it describes: if that file becomes another result, or the error types change, the index is no longer read and must be rebuilt. Two builds of the same inputs have the same fingerprint. `cinoc errors search run.json --contains ſ`, `--group-by confusion` (the most frequent *ground truth → read* pairs), `--kind deletion`, `--order edits`: the index has no cap, unlike the standalone report. Positions are in characters of the text the view compares (after its normalization profile, line by line for a layout, D-435); each occurrence carries its ground‑truth **line** when the profile keeps lines apart (a profile that joins lines, a hyphenation it mends, leaves the line unknown rather than guessed). **Tolerated differences** — what the view's profile folds, such as a long s read as `s` under a profile that folds it — are kept apart (`--tolerated`), each with the rule that folds it, in the `structure` view as in `texte`, and never enter a count: the same reading is an occurrence under a view whose profile does not fold it. In `cinoc serve`, a report whose index exists gets an **Errors** link: the same search as a page (`/reports/<name>/errors`), filtered by view, pipeline, kind and text, grouped by confusion, kind, page or pipeline, each group opening its occurrences — every filter is in the URL, so a reviewer can send the exact list they looked at. Without an index the page says which command builds it. **Error types** (D-413): each occurrence gets the type of the first rule of `cinoc/app/error_types.yaml` that recognises it, or `other`. The rules cover what separates two readings of a print: signs written otherwise (ligature, long s, dash, quotes, spaces around punctuation, superscripts…), letters, accents, case, digits, words joined or split, words and passages lost or added, old spellings restored or modernised. Each rule says its **nature** (D‑443): `convention` (the same sign written otherwise), `truth` (the ground truth itself says it could not read) or `error`; `other` counts as an error. A rule is data: an id, FR/EN labels, regular expressions on what the ground truth expects, what was read and, when needed, the context before or after; and **positive and negative examples**, replayed when the rules load and by the tests on the full classification (an example shadowed by an earlier rule fails too): a rule without examples, or with a failing one, never loads. Filter with `--type long_s`, group with `--group-by type`; every list and every grouping states the **unclassified share** (`other`) of its selection, on the page, in the CLI and to the agent. A type changes no number the run publishes. The report's word taxonomy (`evaluation/taxonomy.py`, eight closed classes over words) is a different reading and stays as it was. A rebuilt rule set is recorded in the index (`error_types`, its SHA‑256); an index of an earlier schema is refused and must be rebuilt. Each occurrence opens its **Document** page (`/reports/<name>/document/<id>`): the page image, then every ground‑truth line facing what the chosen pipeline read there, each occurrence marked at its place (the whole texts when the profile does not keep lines apart), and — when the ground truth is an ALTO or PAGE layout whose text is **exactly** the text the view scored — the ground‑truth lines drawn on the image, those holding an occurrence in red, and each occurrence's line cut out of the page (in the Errors list, and for an agent through the MCP tool `line_image`). The **chosen line** is shown enlarged beside the image, with what **every** pipeline read and what the profile tolerates there; the image zooms, *← →* change page and *j k* change line, and the review form sits next to it (D‑440). When the ALTO's text differs from the scored text (excluded zones, another transcription), line *k* of one need not be line *k* of the other: no line is drawn rather than a wrong one. A ground truth that only has **region** boxes has no line to draw either: its errors are listed, not placed on the image.

**Sorting, recomputing and treating errors** (D‑443). *Sort*: besides the type, filter by nature (`--nature error`), by a whole word (`--truth-word`, `--read-word`), by whether the word read exists in the run's ground truth (`--attested no`: a word nobody wrote), and by what another pipeline reads at the same place — `--same-as B` keeps what B reads too (two engines contradicting the ground truth together: look at the image, the ground truth may be wrong), `--unlike B` what only this one reads. `--group-by word` pairs whole words; `--csv out.csv` writes the whole selection. *Recompute*: `cinoc errors rates run.json` breaks each pipeline's rate down by type — the shares add up to the published rate — and gives that rate **without** what you set aside: `--without-type`, `--without-nature convention`, `--without-same-as B`, `--without-status vt_fausse`. Such a rate keeps the published alignment and denominator and only removes edits: it is an exploratory reading, said so wherever it is shown, never a published score nor a ranking; setting a convention aside is not scoring under a profile that folds it, which would align the texts again. *Treat*: `cinoc errors judge run.json --status vt_fausse --author NAME` with the same filters gives every error of the selection the same opinion in the notebook (a selection with no filter beyond the view and the pipeline is refused; all or nothing). An error judged under one pipeline counts for every pipeline that reads the same thing at the same place. `--unjudged` lists what still waits for an opinion, `--judged vt_fausse` what received that one. In `cinoc serve`, the **Errors** page has these filters, the CSV link and a box per line to judge several at once; the **Rates by type** page (`/reports/<name>/error-rates`) recomputes with boxes to tick, without a script, and its URL holds the choice. An agent gets the filters and `errors_rates`; it does not judge.

**Words replaced by other words** (D‑444). A line reader misreads shapes (`jour` read `jonr`); a generative model may write another plausible word (`Monseigneur` read `Monsieur`). Edit counts do not tell them apart. The type `replaced_word` does: the whole word is read as **another word the run's ground truth contains**, and their shapes do not explain the gap. The gap is a weighted Levenshtein distance (`evaluation/word_shape.py`): the same letter under another accent or case costs 0.2, two look‑alike shapes (`u/n`, `l/t`, `m/rn`… a fixed list drawn from PERO's confusions on printed French and German press) 0.4, anything else 1. A word is replaced from 1.6 on, unless one word contains the other (cut or completed) or more than 60 % of the letters are unexplained (most often a lost word next to another one). `--order distance` puts the farthest words first, `word_distance` is in the CSV, and `--confirmed-by B` keeps the places where pipeline B reads the ground truth — the cheapest check before opening the image. On BnL (820 blocks, Mistral Large 4), all 39 words flagged and not read alike by PERO were looked at on the image, without knowing which reading was the ground truth: 36 were replaced words. What it misses: `mais` read `mois` (too close: only the image decides), a word that the run's ground truth never uses, a word replaced by an unrelated one, scripts other than printed Latin and Fraktur.

**Structure in the index** (D-427). For every view that scores `region_detection` or a line metric, the index also stores, for **every page** (the report draws at most 60, the first of each document), the **zones** of the ground truth and of each output — box in the coordinates of its own page with that page's size, status as the report draws it (`matched`, `merge`, `split`, `merge_allowable`, `split_allowable`, `imprecise`, `spurious`, `missed`), the zone it is paired with, the common category of both sides, its rank in the reading order and the path of its logical group — and the **line events** of the line metrics (`missed`, `split`, `merged`, `crossed` on the ground‑truth side; `crossing`, `spurious` on the output side), each with its line, box, ground‑truth region and characters. They never contradict the run: the zones' pairs must add up to the published `region_detection` (tp, fp, fn), and the events to the published `line_split_rate`, `line_merge_rate`, `line_missed_char_rate` (in characters), `line_spurious_rate` and `line_cross_region_rate`, or the index is refused. An output that inherits the ground truth has no zones (it is not a segmentation). `cinoc errors structure run.json` lists zones (`--lines` for line events), filtered by `--view`, `--pipeline`, `--document`, `--side`, `--status`, `--event`, `--truth-category`, `--output-category`, or grouped (`--group-by status|types|document|pipeline` for zones, the side is in every key; `event|document|pipeline` for lines). A run that scores only the layout, with no per‑region CER, is now indexable through its structure. An index of the previous schema must be rebuilt.

**The review notebook.** Beside each run, `run.carnet.sqlite` keeps what people and agents say about its pages — append‑only: a status that changes is one more note, and a page's history reads in full. A note bears on a document (and optionally a view, a pipeline, a line, an occurrence) and says a **status** (*to look at*, *confirmed*, *tolerable*, *suspect ground truth*, *wrong ground truth*, *to resegment*), a text, or both. An agent **proposes**: it writes findings through the MCP tool `note_add`, each citing at least one piece of evidence (document, view, pipeline, line or occurrence), and may not set *confirmed* or *wrong ground truth* — those belong to people, who judge each finding *right* or *wrong* on the Document page or with `cinoc notes add --answers N --verdict juste`. `cinoc notes list run.json` reads it back. The notebook changes no published number: no measurement reads it, and a guard test holds that; only the exploratory rate of `cinoc errors rates --without-status` uses it, when asked. The **Pages** list of a run (`/reports/<name>/pages`, linked from *Runs*) shows each page's published error rate per pipeline and its latest status, by page or most errors first — *Next* on a page follows that order — and keeps apart what still waits for a person: a page or a line last marked *to look at*, *suspect ground truth* or *to resegment*, or an agent's finding nobody judged (D‑440). A note keeps the fingerprint of the `RunResult` it was written on: if the file becomes another result, the note stays readable, marked *other result*, and can no longer be judged (D‑418). The line and occurrence a note cites are **not** checked against the index: look at the image before judging. A public instance shows the notebook and does not write it.

By default the MCP server **reads**: it lists the runs of the folder, reads one (`run_overview`, `query`, `document_detail`), shows a page as a reduced JPEG (`page_image`, images confined to the folder as on the web; with `layers` — `truth` and pipeline names — the zones of the structure index drawn on it, coloured by `reading` = `status`, `category` or numbered in reading `order`, followed by their legend, which counts what is drawn; the ground truth's statuses are those seen by the first output layer, `truth_seen_by`; the Document page shows the same as **Layers**, D-429), compares two runs (`compare`, the deltas of `cinoc compare`, with each side's support, and — as `comparability` — what sets the two runs apart beyond their pipelines: failure policy, corpus or an unpublished corpus identity, protocol, a view defined otherwise; and the pipelines of the same name built otherwise), reads the uncertainty the run publishes (`inference`, as `cinoc query --inference`: paired tests with Δ, p, Holm p, interval and status, rank analyses, and the views that published none — never read as *no difference*; D-425) lists and draws the layout inspections of `<reports-dir>/inspections/` (`inspections_list`, `inspection_image`; D-430), and searches or groups the error index (`errors_search`, `errors_group`, `errors_rates`) and its structure (`structure_search`, `structure_group`: zones and line events, as `cinoc errors structure`, each answer naming in `basis` the published statistics its rows add up to; D-428). It also says what this install can do — `engines_list` (engines, segmenters and bricks, each available or with what it lacks), `recipes_list`, `profiles_list` and `profile_preview` (what a profile does to a text): what `cinoc list` prints, by the same function; third‑party modules are not named in public mode (D-424). Those tools write nothing, run no engine and reach no network (`note_add` writes to the notebook only). Its `diagnostiquer` prompt walks an agent through a run and asks, for each finding, the run, view, metric, page and value that prove it. **An agent acts only where a person opens the way** (D-412). With `--specs-dir`, the server adds five tools: `run_plan` (what a spec would do and its billed calls, as `cinoc run --check`), `run_launch`, `run_status`, `run_cancel` and `run_rescore` (re-scores, without calling any engine, the archive of a run launched there). A run launched there, and each re‑scoring, gets its error index at the end, so `errors_search` works on it at once; `run_status` and `run_rescore` say whether it was built (D-426). The agent picks one of the specs a person put in that folder; it writes none, so engines, models, settings and corpus are the ones a person read. **Variants** (D-431): beside `bench.yaml`, a person may put `bench.variants.yaml`, the settings that may vary — `pipeline.step.setting: [3, 6, 11]` (values) or `pipeline.step.setting: {min: 150, max: 600}` (bounds). The list is checked against the spec and the settings the brick declares: an unknown name, a value the brick would refuse, a secret, or the setting of a brick another step also uses is refused by name. `run_plan` shows what may vary (`variants`); `run_plan` and `run_launch` take `settings`, only from that list; the run's name carries a digest of the settings, the journal writes them, and the budget is unchanged. From the command line: `cinoc run bench.yaml --variant tess.ocr.psm=11` (same file, same function; `--check` lists the variants). `--budget` is the number of billed calls the agent may engage **across all its runs**, until the server stops (0 by default: no billed engine). A run is refused, before any call, when its calls would not fit in what is left; an accepted run engages its calls at launch, and they are not given back if it fails or is cancelled, since part of them may have been paid. The budget also holds **while** a run executes, retries included: a call cut after it was sent may have been billed, so it keeps its place (a call the service refused, with an HTTP error, is not billed and gives its place back), and once nothing is left no call leaves — the steps that needed one are stopped (reason `cancelled`), the report is still written. `cinoc run --budget` holds the same way. Each launch and each re‑scoring gets its own run name (the spec's `run_id`, then an identifier): **no existing result is ever replaced**. The specs folder must be inside the reports folder (or be it), with its corpora: images are read back from the reports folder, by the agent and on the web. A billed step whose number of calls is unknown beforehand — once per region, or the `saknussemm` corrector with a Mistral producer — cannot run under a budget. A third‑party plugin that calls a paid service is **not** counted: Cinoc cannot know it. No tool takes or raises the budget. In public mode `--specs-dir` is refused. **These limits hold for an agent that only has the MCP tools.** An agent that also has a shell, or that can reach `cinoc serve` over HTTP, can do what a person does there — run any spec, write a note as a person: give it the MCP server and nothing else if those limits matter. Every launch, refusal, cancellation, re-scoring and end of run — from the agent, and from the web app — is a line of `journal.jsonl`, append‑only, in the folder of the runs it concerns: who (person or agent), through what, what, and the outcome. To plug it into Claude Code: `claude mcp add cinoc -- cinoc mcp --reports-dir /path/to/runs`. The web app answers the same questions at `GET /api/reports/{name}/query` and `GET /api/reports/{name}/errors`.

**An agent's session, end to end** (D-434). On a layout run — ground truth as ALTO or PAGE — an agent asks `engines_list` what this install can run, then `run_overview` for the pipelines, views and aggregates with their support. Next it asks `inference` what the run publishes about uncertainty: a single chain gets the view named in `views_without`, which is not a ranking. `structure_group` then groups the zones (`basis` names the published `region_detection` the groups add up to), and `structure_search` finds the line events. With `page_image` and `layers`, the agent sees the page with the ground truth and the output drawn on it, in reading order. Finally it writes what it found with `note_add`, citing the document, view, pipeline and line, and proposing *to resegment*. A person reads that note on the Document page and judges it. The same run then goes to MLflow (`cinoc export mlflow`) with the same number and the same support the agent read. On the reference corpus (BNL, five engines, thirty pages, text ground truth), the error kinds the agent groups add up exactly to the published CER counts. Both scenarios are tests (`tests/interfaces/test_mcp_end_to_end.py`). Article‑level logical structure is not measured yet: no corpus here has a ground truth grouped into articles (`PLAN_INSTRUMENT_AGENTIQUE.md` § 7, 2).

### Copying a run to MLflow

`cinoc export mlflow run.json [--tracking-uri URI] [--report report.html]` copies a `RunResult` to an MLflow tracking server (extra `[mlflow]`; without `--tracking-uri`, the one `MLFLOW_TRACKING_URI` names). It **copies, never summarises** (D-433): one parent run per Cinoc run — the manifest's parameters (code, corpus and its identity, failure policy, each view's profile), the published inference as `inference.json`, the HTML report if given — and one child per pipeline, with its composition and the version of each brick. Each principal aggregate goes under `view/metric`, with its support and expected counts as sister metrics (`view/metric.support`, `.expected`, and `.macro` when the run publishes one). A value the run does not publish is **never a 0**: it becomes the tag `absent/view/metric`, with its reason and counts. The experiment is named after the **series** — corpus, failure policy and principal quality, every view's profile — so two runs share an experiment only when they compare, as in `cinoc history`. A name MLflow would rewrite (a character outside letters, digits, `_ - . /` and space) is refused by name, never altered; a run already exported to that experiment is refused, so a series never counts it twice. Cinoc turns MLflow's own usage telemetry **off** (`MLFLOW_DISABLE_TELEMETRY=true`, unless you set it yourself): an export sends that run, to that address, and nothing else. `mlflow-skinny` has no local database store: point it at a tracking server, or install the full `mlflow` for a local one.

---

## Extensibility — one public socket, by design

The **only** public extension point is the **pipeline brick** (segmenter, OCR/HTR, VLM, post‑corrector, ALTO builder, NER…). A pip package exposing a `cinoc.modules` entry‑point is discovered at runtime (fail‑closed in public mode). Everything else — metrics, importers, report sections, statistical tests — is first‑party and intentionally **not** pluggable: a single, stable socket rather than many.

A brick **declares its settings** as a class variable, exactly as the built-in ones do — so a typo in a spec is refused by name instead of silently ignored, and `cinoc list engines <brick>` describes them:

```python
from typing import ClassVar
from cinoc.adapters.extension import Param

class MySegmenter:
    PARAMS: ClassVar[tuple[Param, ...]] = (
        Param("min_score", "float", "Score minimal", "Minimum score",
              default=0.5, minimum=0.0, maximum=1.0),
        Param("token", "str", "Jeton", "Token", secret=True),             # never written out
        Param("timeout", "float", "Délai (s)", "Time limit (s)",
              default=60.0, affects_output=False),                       # not in the fingerprint
    )
```

The declaration is **optional**, because the socket is a public API: a module without `PARAMS` keeps free settings, unchecked, exactly as before (a `token` is still masked by its name); `PARAMS = ()` means "no settings". Full guide: [`PLUGINS.md`](PLUGINS.md).

---

## Development

```bash
make check-fast   # ruff + mypy --strict + the whole test suite (pre-push)
make lint         # ruff
make type         # mypy
make test         # pytest (parallel)
make ci           # full gate, with coverage threshold
```

CI runs on Linux/macOS/Windows × Python 3.11/3.12/3.13 and enforces the coverage threshold.

**No test reaches the public network** unless it is marked `network` or `live`: `tests/conftest.py` refuses any connection outside the loopback (and Unix sockets), any lookup of a public name, and hides proxy variables — a test that tries fails, even if the code under test swallows the error.

**External oracles.** Tests marked `oracle` run the reference tools themselves — dinglehopper (CER/WER golden on `bnl_mini`, every gap named) and the `roman` package (numeral validation) — and are skipped elsewhere. dinglehopper and OCR‑D live in their **own venv** (`tests/oracles/requirements.txt`, full install, so that `pip check` is clean there too): OCR‑D pulls `ocrd-fork-bagit`, which writes the `bagit` module Cinoc depends on. The tests call it **by subprocess** (`CINOC_ORACLE_PYTHON`); the expected values are unchanged. A dedicated CI job, `oracle`, builds both environments, runs `pip check` in each, `tests/oracles/check_isolation.py` (no file listed by two distributions), then the oracle tests; locally:

```bash
pip install -e ".[dev,oracle]"                              # Cinoc and roman
python -m venv oracle-env && oracle-env/bin/pip install -r tests/oracles/requirements.txt
python tests/oracles/check_isolation.py oracle-env/bin/python
export CINOC_ORACLE_PYTHON=$PWD/oracle-env/bin/python CINOC_REQUIRE_ORACLES=1
python -m pytest -q -m oracle
python -m tests.evaluation.test_dinglehopper_golden        # regenerate the golden after a version bump
```

The same job runs the full ROVER parity with crowd-kit (300 merges of `bnl_mini`); the ordinary suite checks a sample of it (100 merges, ~1 s).

**Real provider SDKs.** Elsewhere the adapters run against fake `openai` / `anthropic` / `mistralai` modules. A dedicated CI job, `sdks`, installs the real ones (the pinned majors) and runs `mypy` and `tests/adapters` against them — including the proof that a stop cuts a call in flight (a mute local server, plain and TLS); locally:

```bash
pip install -e ".[dev,openai,anthropic,mistral,saknussemm]" cryptography
python -m mypy -p cinoc
CINOC_REQUIRE_SDKS=1 python -m pytest -q -n auto tests/adapters tests/app/test_models_real_sdk.py tests/guardrails/test_optional_deps_really_installed.py
```

Detailed roadmap and decision log: [`MIGRATION_PLAN.md`](../MIGRATION_PLAN.md); notable changes: [`CHANGELOG.md`](../CHANGELOG.md); working contract: [`CLAUDE.md`](../CLAUDE.md).
