# IWAC Sentiment Analysis

SvelteKit dashboard visualising LLM sentiment annotations of the Islam West
Africa Collection corpus. Two annotation generations are published side by side
(see below). The app is `ma-visualisation-sentiments/`; the Python that builds
its JSON payloads is `data-preprocess/`.

**Live:** https://iwac.frederickmadore.com/sentiment-analysis/

- Orientation, data layout, and how to regenerate anything: [README.md](README.md)
- Writing CSS or a component: [DESIGN.md](DESIGN.md) — `npm run lint` enforces most of it
- Before committing anything that ships through CI: the [verify skill](.claude/skills/verify/SKILL.md),
  whose ordering and pass criteria are not guessable

The rest of this file is gotchas — things that are silent when you get them
wrong. Structure, scripts and dependencies are discoverable from the repo.

## Two analysis generations

v2 (`luna`, `mistral-small`, `deepseek`, `gemma`, `qwen`, `haiku` — six models,
fifteen pairs) is showcased; v1 (`chatgpt`, `gemini`, `mistral`) is a hidden archive
whose data files are frozen so published figures stay reproducible. The
contracts are `src/lib/data/sentiment-v{1,2}.json`, read by both languages.

**The panel size is never a constant.** It grew from three to five on
2026-08-25 and to six on 2026-10-27, and everything that survived the moves reads
`datasetIdsOf(gen)` or a `models.length` argument. Anything you write that
hardcodes three is wrong for v2, and anything that hardcodes six is wrong for
the archive — including UI copy, which is why the strings say "the panel" rather
than a number. The second move found one survivor: the `labelPattern` URL
parser accepted only lengths 3 and 5, silently dropping every six-model pattern;
it now reads the sizes from the contracts.

- **Generation is derived from the id, never stored.** `generationOf()` in
  `domain/sentimentContract.ts` does the work; there is no generation URL
  parameter. Hence the two id sets must never collide — an import-time invariant
  asserts it, along with pair membership, shared scales and shard counts
- **Never split a pair id on `-`.** A v2 model id contains a hyphen, so
  `mistral-small-deepseek` would split into a model that does not exist. Both
  languages read `pairs: [{id, models}]` from the contract
- **Anything that pools models must be scoped to one generation.** An
  eight-rater kappa would measure the prompt rewrite as if it were disagreement
  between models. Agreement, prefetch and `loadAllDatasets` are already scoped;
  new cross-model features need the same treatment
- **Qwen's coverage gap is deliberate, permanent and not missing at random.**
  It carries 250 null polarity/centrality rows (the 50 no model annotates, plus
  200 it declined across a full pass and three retry rounds) and 537 null
  subjectivity, over 12,348 articles (`test_generated_data.py` pins every
  model's null counts; the 251/51/538 quoted before article 78587 was deleted
  are stale). The missing rows concentrate on articles where Islam is
  peripheral, so every complete-case statistic — Fleiss' κ, the consensus
  charts, arbiter eligibility — skews towards high-centrality material. Say so
  when reporting one; never present the gap as repairable
- **The arbiter's panel is not the generation's panel.** Claude Haiku 5.5 joined
  without a pilot and shares a developer with the judge (Claude Opus 5), so the
  contract's `arbiter.recusal` keeps it away from the arbiter entirely:
  selection, prompt, blind labels (still a–e) and fingerprints run over
  `contract.arbiter_model_ids` / `ARBITER_PANEL_IDS`, the five the original run
  judged and the v2.3.0 re-run kept. Anything that asks what the judge was shown reads
  those; anything that asks how the panel rated an article reads
  `datasetIdsOf('v2')`. The verdict panel sets Haiku's rating beside the verdict,
  unlettered. Its polarity matches the arbiter's in 188 of 301, inside the
  others' 175–206; the 45 valence flips only Haiku creates are outside the frame
  and would need a judge from another developer
- **Recusal is derived from a judge's `developer`, never listed.** Each v2 model
  and the arbiter name a developer from the contract's `developers` registry;
  `recused_for()` / `recusedFor()` derive the set. Never reintroduce a list of
  recused ids, and never bump `schemaVersion`, `promptVersion` or
  `cacheSchemaVersion` for a recusal change: they feed the published Opus
  fingerprints, which `test_arbiter_cache.py` pins
- **The second judge (`arbiter-evaluation-v2-second-judge.py`) selects over the
  whole generation and shows each row to its own panel.** Its frame is the six-
  model valence flips (346); its panel is the generation minus its developer's
  member (Gemma for the default Gemini Carbon), so on 27 rows it sees no flip.
  It shares prompt, labels, `display_order` and `arbiter_schema` with the
  published run, but its blind labels are its own: compare the two judges on
  their own scores (`judge_comparison.py`), never on `preferred`. Each judge
  recuses the member the other one read, so the affinity
  difference-in-differences is conservative by construction
- **Remove a retired judge id, never leave it registered.** Google reroutes
  `gemini-4-argon` to `gemini-4-carbon`, so a run under the old id would publish
  one model's verdicts under another's name. The judge id also names the output
  file and the durable cache, and `SECOND_JUDGE_IDS` in the dashboard must match
- **The dashboard's second-judge views read a `PanelJudge`, never a store.**
  `publishedJudge` and `secondJudge` (`stores/arbiterV2.svelte.ts`) each carry
  their own legend, recusal, rows and name; a component that takes a verdict row
  must take its judge too, or the letters resolve through the wrong file. The
  switch (`panelJudge`) appears only once a second file loads (or fails), so
  the app must always look right without one. `utils/judgeComparison.ts` ports
  `judge_comparison.py`; `judge-comparison-fixtures.json` pins both, except the
  bootstrap intervals, whose generators differ. Its e2e verdicts are synthetic
  and live in `e2e/secondJudge.ts`: never put one in `static/data/`. Sentences
  observed on the Opus run (the dissenter, the tie-breaks) must not be reused
  for another judge
- **Haiku's 47-article gap is mechanical, not Qwen's kind.** Its 2026-10-23 pass
  logged 47 French articles as having no content in Omeka that the rest of the
  panel read in August; it annotates 12,251 of 12,348. Do not fold it into the
  Qwen caveat
- **The ternary triangle in `DissentProfileChart` is three-rater geometry.** A
  simplex over n models needs n corners, so `barycentric()` returns null for
  anything but three shares and the chart hides the mode unless the generation
  has exactly three models. Same reason `classifyDissent`'s `split` bucket is
  labelled "divided several ways" rather than "all three differ": at six
  raters it also absorbs 4-2 and 3-3 splits
- **The two arbiters are different shapes, not two versions of one thing.** v1 is
  pairwise (Gemini 3 Pro, one file per pair); v2 judges the whole panel at once
  (Claude Opus 5, one file, blind labels a–e). They have separate stores,
  components and scripts on purpose —
  `ArbiterView`'s A/B `model_a_is_first` logic is deeply pairwise and has to stay
  stable for the archive. `arbiter.svelte.ts` refuses to load for a non-v1 pair;
  without that guard it builds a filename nothing will ever publish and 404s on
  every comparison mount
- **The v2 arbiter run is published, and its frame is the dissenter's frame.**
  `iwac_arbiter_evaluations_v2.json` is the `--rule valence` run: 301 articles,
  re-judged under prompt v2.3.0 on 2026-11-16 for US$20.33. `metadata.usage` is
  cumulative over the durable cache (US$37.94, the v2.2.0 run's US$17.61
  included). The view's empty state only appears in
  a build that omits the file. Its coverage note keys on
  `metadata.selection.arbiter_rule`, so a re-run under another rule changes the
  copy without a code change. Mistral Small is the only model across the
  valence line in 189 of the 301 articles (162 as the sole negative reader), and
  the arbiter's polarity coincides with Mistral's in 40 of the 301 against
  175–206 for each other model — so the per-model verdict tallies measure how often the
  panel's dissenter was upheld where it dissented, not the models' general
  quality. Say so when reporting one
- **Two different rules answer "do these models disagree", and they are not
  interchangeable.** `discrepancy.threeWaySpread` (spread ≥ 3 on any dimension)
  is what the dashboard flags to a _reader_; `arbiter.eligibility` — the spread
  rule **or** a polarity valence flip — is what was judged worth _paying_ to
  settle. Over the arbiter's five the frames differ by 168 rows — 2,102 against
  2,270 — all of them articles where one model says `Positif` and another
  `Négatif`, two ranks apart and reachable by no spread threshold. The reader's
  rule runs over all six, so the dashboard flags 2,923 articles while the
  arbiter's frame stays 2,270. Widening the arbiter frame must never move
  the discrepancy views, which is why the keys are separate; use
  `is_arbiter_eligible` / `isArbiterEligible` for the arbiter and
  `has_significant_spread` for everything else
- **A spread of 3 on polarity already _implies_ a valence flip** — ranks 1-5 with
  `Neutre` at 3 leave no other arrangement — so `--dimensions polarity` selects
  exactly the widest reversals and structurally cannot reach the two-rank ones.
  `--threshold` can only be raised, so no spread setting will ever find them
- **The arbiter's headline is the per-dimension match rate, not the win
  tally.** `arbiterMatchRates` asks how often each model gives the judge's own
  rating, over every reviewed article; the overall-winner tally is secondary
  because it follows the judge's tie-breaks. The figures in the methodology
  caveats are computed from the file and the panel (`loneDissenters`,
  `strictLoneSplits`, `recusedOnlyFlips`, `panelUnanimity`) and pinned in
  `arbiterV2Headline.test.ts`; never type them into the catalogues
- **Prompt versions are part of the fingerprint.** The contract's
  `promptVersion` (v2.3.0) is the default and judged the published file; the
  original run's v2.2.0 stays in `acceptedPromptVersions` so its cached verdicts
  keep their fingerprints (republish them with `--prompt-version v2.2.0` at
  their recorded revisions, `5629c247` / `d5c318f5`). The v2.3.0 prompt carries the annotators' codebook
  verbatim, and `arbiter-codebook-fixtures.json` (read by both languages) fails
  if the two drift. A run under another prompt replaces the public file only
  when it holds at least as many verdicts, or with `--allow-shrink`; otherwise
  it leaves the file and says what would be lost
- **Offline validation checks a v2 fingerprint's format, not its value**: the
  hash covers the private text. `arbiter-verify-fingerprints.py` rebuilds every
  published fingerprint at the recorded revisions and needs `HF_TOKEN`; run it
  after a refactor of selection, `build_model_sentiment` or the text loader
- **A resumed run reads the revisions recorded in the file it resumes**
  (`plan_revisions`), not upstream HEAD; `--source-revision head` moves it.
  Refused, invalid or truncated paid calls are remembered in the durable cache
  and not billed again unless `--retry-failed`. A durable cache holding only
  failures counts as a file to resume, so its revisions bind like its effort
  and blind assignment (a published file with verdicts still outranks it);
  otherwise HEAD moves their fingerprints and re-bills them. The v1 arbiter
  writes nothing and spends nothing without `--unfreeze`
- **`--rule`, `--dimensions` and `--threshold` are resumed like the revisions**
  (`plan_selection`): left out, they take the published file's
  `metadata.selection`; a different value is refused without
  `--allow-selection-change`, since it would relabel that file. The second
  judge resumes its `--frame` the same way (`plan_frame`). `--limit` is
  never resumed
- **Within a run, three breakers stop the paid loop.** `--max-consecutive-errors`
  counts API errors; `--max-consecutive-failures` (default 5) counts billed
  calls that came back truncated or invalid, a systematic fault (output ceiling
  against `--effort`, or the schema) that would otherwise be paid for on every
  remaining article. A refusal neither counts nor resets that streak: resetting
  would let refusals interleaved with truncations hide a broken ceiling. The
  durable cache is checkpointed every ten billed calls, failures included, and
  a run whose articles produced no verdict and at least one failure exits 1;
  refusals alone exit 0. `--max-usd` stops before the next call once this run's
  measured spend reaches the cap (exit 1); an unmetered call counts at the
  estimate, or a provider that stops reporting usage would switch it off
- **The Opus arbiter calls `messages.create`, never `messages.parse`.** `parse`
  validates inside the SDK before returning, which turned mid-JSON truncations
  and refusals carrying text into usage-less "invalid". The schema sent is the
  one `parse` would build, `transform_schema()` over the model's
  `TypeAdapter(...).json_schema()`, and a test pins the request body
  byte-for-byte against `parse`, so an SDK upgrade that changes it fails there
- **The Gemini judge passes `automatic_continuation=False`.** google-genai
  resumes a cut-off answer by default, each hop a paid request resending the
  input, and an interrupted resume lost its usage. `requires_continuation` is
  therefore a truncation. An empty `completed` answer is `invalid` unless the
  provider names a block reason: as a refusal it would bypass the breaker
- **The blind labels are fixed for the run; the presentation order is not.**
  `display_order()` reshuffles the five blocks per article, seeded on the article
  id. Without it one model would sit first on every prompt and the judge's
  position bias would be indistinguishable from a preference for that model.
  A test asserts the order varies across articles and is stable within one.
  The published run's position check (`arbiter-position-check.py`, offline) is
  not significant either naively or allowing for the seating, but has little
  power
- A v1↔v2 difference **confounds model change with prompt change** (v2 asks for
  subjectivity as a label, drops the self-checklist, adds boundary rules). Say so
  when reporting one

`--generation` is required on `data-fetch.py` and `extreme-analysis.py`,
deliberately without a default: an unflagged re-run would rewrite the frozen v1
files. **Prefer `refresh-all.py`** (`iwac_preprocess.refresh`) for any refresh:
it stages every generation's fetch, v1's extremes, the keywords and the places,
runs `validate_all` on the whole set and publishes once, where the separate
commands pass through states that fail validation. It regenerates v1 and the
base only with `--include-v1`, admits new articles only with `--include-v1
--admit-new-articles`, and is tested with fake loaders (`test_refresh.py`). A v2 run does not write `iwac_articles_base.json` at all; it fails loudly
if an article in it was deleted upstream.

**The base is also the corpus, and it does not grow by itself.** Every run is
scoped to the base's ids: articles ingested upstream since are excluded and
logged, because only part of the panel has read them (4,367 Burkina Faso
articles added in October 2026 carry Haiku's ratings and no one else's). A
`--generation v1` run drops articles deleted upstream (78587 on 2026-10-27, one
the panel never annotated) and admits new ones only with
`--admit-new-articles`, which gives every model that has not read them null
rows. The public projection now masks `iiif_manifest` as a private field on
1,144 articles (920 of them Fraternité Matin), so those lose the page viewer:
an upstream rights decision, not a pipeline fault.

## Python pipeline

Install the hashed dependency set with
`pip install --require-hashes -r data-preprocess/requirements-dev.lock`
(development/CI), or `requirements.lock` for runtime only. The `.txt` files
declare version constraints, not a reproducible installation. After changing
them, regenerate both locks with the commands in `requirements.txt`; the dev
lock is constrained to the runtime lock. Audit the exact runtime set with
`pip-audit -r data-preprocess/requirements.lock --disable-pip --require-hashes`.

Future `write_generation_manifest()` calls record the runtime lock's exact-byte
SHA-256 under optional `environment.requirements_lock`, without checkout paths.
This identifies the dependency specification, not an attestation of installed
packages. Preserve existing published manifests: their historical environment
must never be retroactively labelled with the current lock.

**The v2 arbiter's public selection is not its entire paid history.**
`iwac_preprocess/arbiter_lifecycle.py` bootstraps from the published file and
retains evaluations by input fingerprint, with per-evaluation provenance, in
`ma-visualisation-sentiments/.data-staging/arbiter-v2/evaluations.json`.
Narrowing a selection or changing source revisions must never discard that
history: matching evaluations can be reused when the selection expands or a
prior revision is restored. `--prune-cache-only` republishes selected cached
rows without pruning the durable cache. Usage remains cumulative.

- A populated cache with a missing/invalid blind permutation must fail, never
  draw another mapping and attach it to existing verdicts. The same check
  applies to both the durable and published files.
- A populated cache binds the recorded `effort`; a different `--effort` fails
  instead of relabelling cached work. Use a separate experiment/checkout and
  output/cache for another effort. The current publication cannot be reused
  as the starting cache for that different-effort experiment.
- `--limit` is strictly positive, checked before source loading. The pure
  selection helper rejects non-positive limits too.
- A dedicated lock covers the whole arbiter session, before loading its cache;
  the shorter shared export lock still protects publication. Checkpoint paid
  verdicts before attempting the public write. Dry runs do not write the cache.
- **Do not treat all of `.data-staging/` as disposable.** The `arbiter-v2/`
  directory is ignored and never deployed. Back it up before cleaning ignored
  files or moving between checkouts, then restore it to continue unpublished
  paid history; Git and the current public selection cannot reconstruct it.
  Neither representation stores article OCR.

## Data model

Sentiment values are stored as **French strings used as lookup keys**, and the
accents are part of the key:

- Polarity: `Très positif`, `Positif`, `Neutre`, `Négatif`, `Très négatif`, `Non applicable`
- Centrality: `Très central`, `Central`, `Secondaire`, `Marginal`, `Non abordé`, `Non applicable`
- Subjectivity: `1` (very objective) to `5` (very subjective) in our files, both
  generations. v1 is an integer upstream; **v2 is an ordinal label upstream**
  (`Très objectif` … `Très subjectif`) mapped to the rank at generation time,
  with a declined answer becoming `null`. An unknown label _raises_ — returning
  `None` would ship a complete set of well-formed files full of nulls
- `chartTheme.ts` keys its lookups on these same French strings

The agreement headline is **ordinal Krippendorff's α** (`utils/krippendorff.ts`),
which keeps every article at least two models rated; Fleiss' κ is the
complete-case secondary, so Qwen's gap narrows it and not α. Whether an
article is about Islam at all (`Non applicable` / `Non abordé` against any
rating) is a separate applicability statistic, never folded into either.
Categorical agreement retains every present category. For v2 polarity only,
weighted κ and within-one-step agreement use applicable ranks 1–5 and expose
their own denominator; the archived v1 ordinal method stays unchanged. Keep
these generation-versioned rules in `utils/agreementMetrics.ts`. A gap between
weighted and unweighted κ alone does not establish a directional offset.
Discrepancy and arbiter comparisons treat `Non applicable`, `Non abordé` and missing categorical values
as **non-comparable** and exclude the row; missing subjectivity skips only that
dimension. These rules live in the contracts, and cross-language fixtures ensure
Python and TypeScript cannot drift.

**A missing rating is not `Non applicable`.** `Non applicable` and `Non abordé`
are verdicts a model returned; `null` is a rating it never produced — Qwen's
declined rows, the 50 articles no model annotates, every missing subjectivity.
The filter rail selects those through the `Non annoté` bucket (`NOT_ANNOTATED`
in `sentimentContract.ts`), a filter value no file ever stores, and the badges
and chips render it with the shared `not-annotated` slug. `filterArticles` used
to fold `null` into the `Non applicable` / `Non abordé` chips, so a model that
declined looked like one that found no stance and the table disagreed with the
charts, which skip nulls. Keep the bucket separate.

**Model ids are this repo's, not the dataset's column prefixes.** The Hugging
Face dataset names its columns after the model that produced each annotation
(`gpt_5_mini_`, `gpt_5_6_luna_`, …), while the ids remain the `dataset` and
`pair` URL parameters and the `static/data/iwac_*_{model}.json` filenames. Each
contract holds its own mapping and `sentiment_column()` is the only place a
column name is assembled — never interpolate `f"{model_id}_{suffix}"`. The
failure mode is silent, which is why `load_iwac_dataset()` validates the
generation's columns up front: otherwise every `.get()` misses, every score
becomes `None`, and the pipeline writes well-formed JSON full of nulls without
erroring anywhere.

Two load-time shapes worth knowing before you "simplify" them: `iwac_places.json`
is an **edge list** (article id → place ids) plus a registry, not pre-computed
averages, so the map answers to the shared filter rail; and
`iwac_keywords.json` is the same idea for subjects and places. **v2 publishes no
extremes files**: `buildExtremeAnalysis()` derives them from the scores and the
keywords. Only v1's frozen `iwac_extreme_analysis_{model}.json` remain, and
`extremesDerivation.test.ts` rebuilds them to keep `CATEGORY_RULES` equal to
Python's `CATEGORIES`. A record can list a keyword twice; count articles, not
entries. `world-110m.geojson` is **written minified on
purpose** and excluded in `.prettierignore` — pretty-printing costs ~700 kB of
whitespace. Every data file, the map files included, is served from
`data/releases/<release>/` and cached by the worker's release rule in `sw.js`,
which also evicts superseded releases.

`placeAggregation` excludes `Non applicable` from its mean while still counting
the article: it sorts to 0 in `POLARITY_ORDER` but means "no stance expressed",
so averaging it in drags every heavily-covered place toward the negative pole. A
map bubble counts articles that **mention** a place (`dcterms:spatial` is
item-level tagging, ~3.8 places per article), never articles _about_ it.
Places resolve through `spatial_ids` (authority ids aligned with `spatial`),
never by label: a label can be another record's alias, so an authority without
coordinates (Gourma, 126862) borrowed Province du Gourma's (125974). Label
matching survives only as a fallback for a source without the id column.

## Deployment and the base path

`ma-visualisation-sentiments/deploy.config.js` is the single source of truth
(`DEPLOY_PATH`, `CUSTOM_DOMAIN`) and its header comment explains the whole
nesting mechanism. Read it before touching anything path-related; changing where
the dashboard is served means editing that file and nothing else.

What that comment does not cover:

- DNS: `frederickmadore.com` is registered at Porkbun but its DNS is managed at
  **Cloudflare**. Records added at Porkbun are inert. The `iwac` CNAME must stay
  **DNS-only (grey cloud)** or GitHub cannot complete the Let's Encrypt challenge
- Pages binds **one repo per hostname** — a sibling tool cannot be served from
  `iwac.frederickmadore.com/<other>/` out of a different repo
- The build intentionally emits no `.gz`/`.br` siblings: GitHub Pages handles
  transfer compression and duplicated files bloated the artifact.
  `check-build-artifact.mjs` rejects unstamped placeholders, precompressed
  duplicates, missing nested files, initial JS over 300 KiB gzip, a shell
  whose initial-JS list it cannot read, and anything stray: hidden files,
  unknown top-level files or directories under the deploy path, data outside
  the published release. Everything in `static/` ships, which is why the data
  exports' lock and stages live in `.data-staging/`, never under `static/`

## Svelte, CSS and UI

**Svelte 5 runes only** — `$state`/`$derived`/`$effect`/`$props`, and `onclick`
never `on:click`. Training data is full of Svelte 4, and `runes: true` also
forces runes mode on `node_modules`: a Dependabot bump shipping a legacy
`export let` component breaks the build and the Pages deploy dies quietly.

- **Tailwind v4 has no `tailwind.config.js`** — configuration lives in the
  `@theme` block in `src/lib/styles/tokens.css`, which also _removes_ the `md` and `2xl`
  breakpoints, so this app has three: 640 / 1024 / 1280
- **Unlayered CSS beats Tailwind utilities.** Tailwind v4 utilities sit in a
  layer, so plain `app.css` rules win ties
- **No Skeleton**, and its removal is still the repo's most productive source of
  bugs. Three shapes of the same failure — a class that no longer means what it
  looks like, applied to an element it does not fit, staying valid markup and
  valid CSS while being wrong only on screen:
  - `class="btn btn-sm"` outlived the library, leaving buttons at
    `display: inline` with the icon stacked on the label. There is **no global
    `.btn`**; every control declares its own box, and `check-design-tokens.mjs`
    fails on a watched class that neither `app.css` nor the component defines
  - `.comparison-row` names the _card_ view's stacked dimension block
    (`display: flex; flex-direction: column`). Putting it on the comparison
    table's `<tr>` overrode `display: table-row` and collapsed all eight `<td>`s
    into column 1. Before reusing a class name inside a component, check what
    else already answers to it
  - Skeleton's typography utilities hard-coded `@variant md`, silently requiring
    a breakpoint this app does not have
- **`<svelte:element>` defeats Svelte's CSS scoping.** The compiler cannot prove
  which tag a dynamic element produces, so it prunes scoped selectors targeting
  it as unused and the component renders with _no_ styles, silently.
  `Drawer.svelte` needs it (the nav drawer must stay a `<nav>` landmark, the
  filter rail an `<aside>`), so its panel rules are deliberately `:global()`
- **Component-level `@keyframes` duplication is intentional** — Svelte hashes
  animation names with the same scope hash as the selectors referencing them, so
  a shared global keyframe silently fails. Share spinners via `common/Spinner.svelte`
- A `class` passed to a Lucide component is a _prop_, not a scoped class — wrap
  the icon in a real element and let `currentColor` cascade. Import icons from
  their specific paths (`@lucide/svelte/icons/menu`) so they tree-shake
- Off-canvas panels go through **`common/Drawer.svelte`** — scrim, focus trap,
  `inert` background, Escape, scroll lock and the z-index-above-its-own-scrim
  dance all live there; don't hand-roll another. Its `inert` walk climbs from the
  panel to `<body>` marking each ancestor's _other_ children, because SvelteKit
  renders the whole app inside one wrapper div. A drawer enters from the edge its
  trigger sits on, so only the _closed_ offset moves (`--drawer-offscreen`) and
  the shadow mirrors via `--elevation-drawer-mirrored`. Both become a static rail
  at 1024px (`enabled={false}`), and Drawer closes itself if disabled while open
- **No URL parameter's name or default may change.** Links emit only
  non-default values, so changing a default silently changes what every
  existing link shows. New parameters go in `view-options.svelte.ts` and
  `docs/citable-urls.md`
- **`TEMPORARY_ALLOW` in `check-design-tokens.mjs` stays empty**, and the i18n
  key check runs `--strict` in `npm run lint`: a catalogue key nothing reads
  fails the build. A key reached by a computed name goes in its `DYNAMIC_KEYS`
- Which views carry the shared filter rail is `VIEW_META` in `types/data.ts`,
  typed as a total `Record<ViewId, …>` so omitting a new view is a compile error.
  Ask `hasFilterRail(view)`; don't re-enumerate the list

## Charts

- **ECharts (zrender) cannot parse `oklch()`, `color-mix()` or CSS variables.**
  Chart-facing colours stay hex/rgba — this is why `chartTheme.ts` duplicates
  values that look like they should come from tokens. Each hex carries the
  `// oklch(...)` it was converted from, and `chartTheme.palette.test.ts` fails
  the build if a hex stops matching its annotation or if that colour is no longer
  defined in `src/lib/styles/tokens.css`. Don't strip those comments — they are the test's input.
  Anything else chart-facing needing a literal colour must be listed, with a
  reason, in `scripts/check-design-tokens.mjs`
- **Sentiment is not encoded by hue alone.** The polarity ramp is equal-lightness
  at the poles on purpose, so red and green differ only in hue — tooltip swatches
  therefore also carry a shape (`POLARITY_GLYPHS` in `chartFormatters.ts`)
- **`setOption` merges by default.** A chart switching coordinate systems (polar ↔
  cartesian) must be wrapped in `{#key mode}` or the old one is left behind — see
  `HijriSeasonalityChart.svelte`
- **MapLibre GL v6 is ESM-only and does not bundle its worker.** It resolves one
  from `import.meta.url`, which no bundler's module graph can answer, so
  `setWorkerUrl()` must run first. The `import 'svelte-maplibre-gl/vite'` side
  effect at the top of `SentimentMap.svelte` is what does it — delete it and the
  map builds, registers every source and layer, throws nothing, and paints a
  blank canvas, because no GeoJSON source ever finishes parsing. It lives in that
  component rather than the root layout so the worker stays in the map's lazy chunk
- That side-effect module resolves the worker with `?worker&url`, **not** `?url`.
  The dist worker imports a sibling `maplibre-gl-shared.mjs`; `?url` would emit it
  verbatim without the sibling, so it would die on its first import — in
  production only, since dev serves the sibling. The emitted chunk is referenced
  relative to the importing chunk, so the deploy sub-path resolves on its own
- **`svelte-maplibre-gl` reads MapLibre's private camera, so the two move
  together.** `maplibre-gl` 6.19 changed those internals and wrapper 2.2.1 threw on
  the first `move` after `load`: every visitor got the error page from 2026-11-29,
  while CI stayed green because the popup it checked rendered a second earlier.
  Never bump one without running the "map survives its own camera events" e2e
  test, which waits for `data-map-ready` and a completed camera change
- `map` is the only view with a heavyweight dependency — **368 kB gzipped**, more
  than the rest of the vendor bundle combined — so it sits behind a memoized
  dynamic `import()` in `ViewContent.svelte`. Keep it that way, and check the
  built entry's modulepreload list if you touch the import. Its worker chunk
  lands under `_app/immutable/workers/`, already covered by `sw.js`'s `/_app/`
  immutable rule — don't narrow that rule

The cross-model history (`researchTimeline.ts`) uses source-only facets and a
common applicable cohort by default, with available-case denominators explicit.
The min–max model band is descriptive, never a confidence interval. Qwen’s
non-random missingness also affects this common cohort. The newspaper timeline
uses collected metadata independently of ratings. Missing means remain `null`;
never coerce them to zero or connect their chart gaps.

Two views join the models over keywords and newspapers. **Subjects**
(`subjectSentiment.ts`) sets every model's mean over the articles on screen, so
it follows the whole filter rail; a subject is an item-level tag, and its rows
overlap. The **newspaper rank matrix** (`rankAcrossModels`) reads the country and
newspaper filters only, like the history, and ranks only newspapers every model
rated enough, so a rank means the same in each column. Dot plots of means use
`fittedScale()`, which always keeps the neutral point in view; volume and a mean
never share a plot area. The Agreement view's panel scope is long on purpose:
`SectionJumps` moves between its sections, because tabs would hide part of what
published `scope=panel` links show. A year chart ends with `PartialYearNote`,
which reads the collection's cut-off from the corpus.

## State

- Stores are runes accessor objects only — no legacy writable layer (the only
  `writable`s are the i18n `currentLanguage` and its lazily loaded catalogues)
- **Modules inside `stores/` must import individual store files, never the
  `./index` barrel** — the barrel re-exports everything, so that is an instant
  cycle. `scripts/check-store-cycles.mjs` fails `npm run lint` if one reappears.
  Leaf stores (filters/datasets/ui) import from no other store
- **Store accessors read as narrow unions** (`DatasetId`, `ViewId`) but their
  setters deliberately accept `string` with one internal cast. Don't "fix" the
  setter signatures — a prior attempt cascaded svelte-check errors across every
  call site
- Data loading is idempotent with in-flight dedup (see `articles.svelte.ts`).
  Page data is requested by one effect in `+page.svelte` from the pure
  `dataRequirements()`; optional payloads (extremes, map, both arbiters) go
  through `createResource` (`data/resource.svelte.ts`), whose `ensure` never
  retries an error unasked and which keeps a 404 (`absent`) apart from a failure
- **The corpora are `$state.raw`, and the justification prose is written into
  them in place.** Read prose through `justificationsOf()`, which subscribes to
  the merge; reading `analysis.polarite_justification` directly renders nothing
  when the shard lands. And never hold an article in deep `$state` (a component
  `let x = $state(article)`): the proxy caches each field on first read, so the
  prose never appears. `+page.svelte`'s `detailedArticle` did exactly that

CSV jobs capture rows, model IDs, language and URL provenance synchronously
before loading justification shards. Keep capture separate from preparation so
a user changing filters during download cannot change its rows or filenames.
Only request shards containing the selected row IDs.

## Testing

- **`vitest.config.ts` sets `resolve.conditions: ['browser']`** — without it
  Svelte 5 resolves its server build and `render()` throws
- Vitest runs in **`node` by default**; only the `dom` project's globs
  (components, stores, i18n, routes, a few utils) get jsdom. A test elsewhere that needs
  a DOM fails with "document is not defined" until it starts with
  `// @vitest-environment jsdom` or its path joins `DOM_TESTS`
- `npm run check` is `svelte-check --fail-on-warnings` **and**
  `tsc` over `tsconfig.node.json` (the e2e specs and tool configs svelte-check
  never sees) and `tsconfig.scripts.json` (the build scripts, implicit `any`
  allowed): a warning fails it
- `test-setup.ts` stubs `matchMedia`/`ResizeObserver`, which every chart needs via
  `svelte/reactivity/window`
- **Stub `svelte-echarts` with `src/mocks/echarts-chart-stub.svelte`** — ECharts
  needs a canvas jsdom lacks
- Prefer testing pure functions extracted from stores over runes directly
- **Automated browsers never composite**, so screenshots time out and
  canvas/WebGL looks broken in the pane no matter what. Console, network and
  computed geometry (`getBoundingClientRect`, `getComputedStyle`) are reliable
  and are how to verify a layout fix; judge "does it look right" in a real browser
