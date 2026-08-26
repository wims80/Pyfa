# Pyfa Repository Handoff

## Working tree

This checkout contains an uncommitted implementation of a trusted Python scripting system. The scripting changes and examples are intentional user work. Preserve them and any other unrelated dirty-worktree changes; do not reset, discard, or overwrite them.

The feature is documented in `docs/scripting.md`. The original implementation plan is in `docs/plans/python-scripting-engine-implementation.md`.

## Scripting system overview

Pyfa initializes `service.scripting` during startup before constructing the main frame, but startup performs metadata-only discovery and never imports user code. Scripts run explicitly from the Scripts menu or Script Hub and render in one resizable floating window per script.

Scripts are trusted Python extensions, not sandboxed content. The supported public API is read-only and must not expose raw eos objects, SQLAlchemy sessions, wx controls, `MainFrame`, or provider-specific price APIs.

The public facade passed to `run(pyfa)` contains:

- `pyfa.script`
- `pyfa.log`
- `pyfa.data`
- `pyfa.ui`

The system is an unreleased alpha with one current API and no compatibility layers. Prototype metadata does not contain an API version. Keep the documentation, editor stub, examples, public registries, and coverage tests synchronized whenever the surface changes.

## Important files

- `service/scripting/discovery.py` — metadata-only discovery and validation. Folder extensions use `manifest.json` plus `main.py`; loose `.py` scripts require a literal top-level `SCRIPT_METADATA`.
- `service/scripting/service.py` — metadata discovery, transactional run sessions, fresh module namespaces, logging, asynchronous query cache, price requests, and change notifications.
- `service/scripting/data.py` — immutable public references, entity registry, schemas, parameter resolution, normalized attributes, user-facing entity sources, relationships, prices, and query execution.
- `service/scripting/query.py` — immutable expressions and queries, derived columns, filtering, ordering, traversal, pagination, grouping, and aggregation.
- `service/scripting/experiments.py` — datasets, sweeps/products, generic experiments, typed leased fit drafts/snapshots, validation, progress, and execution.
- `service/scripting/fit_cloning.py` — detached transient fit cloning for experiments.
- `service/scripting/models.py` — frozen public records such as `ParameterValue`, `FieldInfo`, `QueryResult`, and widget descriptors.
- `service/scripting/widgets.py` — declarative widget factories and validation.
- `gui/scriptingPanel.py` — wx renderer for script result windows, including Matplotlib charts and dataset tables.
- `gui/scriptingHub.py` — Script Hub, result-window manager, folder launcher, documentation launcher, hot reruns, and teardown.
- `gui/scriptingDocumentation.py` — offline viewer for the packaged authoring guide and generated API reference.
- `gui/mainMenuBar.py` and `gui/mainFrame.py` — Scripts menu and centralized fit/character invalidation for open script windows.
- `tests/test_service/test_scripting.py` — focused scripting tests.

Packaging specifications include `docs/scripting.md`, `docs/scripting/`, `docs/scripting-api.pyi`, and `examples/scripts` for Linux, Windows, and macOS distributions.

## Supported entities and data

Top-level collection queries cover:

- Published catalog items
- Categories, groups, market groups, and meta groups
- Saved/open fits, with current open state taking precedence
- Characters
- Built-in and saved damage patterns
- Built-in and saved target profiles
- Implant sets
- Published mutaplasmids

Relationship-only references include fitted ships, modules, charges, drones, fighters and abilities, cargo, implants, boosters, skills, modes, effects, and projected entities.
Mutaplasmids expose their inventory item, resulting abyssal item type,
applicable catalog items, and mutation-attribute ranges. Catalog items expose
applicable mutaplasmids.

References are immutable and expose `kind`, `id`, `name`, `read()`, `value()`, `parameters()`, and `children()`.

Game attributes require one of the explicit normalized raw/display field forms:

```text
item.attribute.raw.<name>
item.attribute.display.<name>
entity.attribute.base.raw.<name>
entity.attribute.base.display.<name>
entity.attribute.modified.raw.<name>
entity.attribute.modified.display.<name>
```

Display fields use Pyfa's existing unit translations. For example, an eos duration of `10000` milliseconds becomes `10 s`.

`price.market` works for item-backed references and uses the configured Pyfa market source/system. Price requests must remain nonblocking and deduplicated. Apply cheap catalog filters before queuing prices; never request the entire item catalog merely because a query selects price.

## Query API

Typical usage:

```python
field = pyfa.data.field
query = (
    pyfa.data.query("item")
    .where(field("item.group_id").eq(46))
    .where(field("identity.name").contains("500MN"))
    .derive(
        "capacitor_per_second",
        field("item.attribute.display.capacitorNeed")
        / field("item.attribute.display.duration"),
        label="Capacitor use",
        unit="GJ/s",
    )
    .select("identity.name", "item.meta_group", "price.market", "capacitor_per_second")
    .order_by("price.market")
)

result = context.execute(query)
```

Expressions support comparison, membership, string matching, null checks, boolean composition, arithmetic, coalescing, absolute value, and rounding. Queries also support relationship traversal, pagination, grouping, and count/sum/min/max/mean/median/percentile aggregation.

`context.execute()` returns an immutable `QueryResult`. It may initially have status `loading`; the window is rerendered when work or prices finish. Cells remain `ParameterValue` instances with `ready`, `loading`, `unavailable`, or `error` status.

The default query page is 1,000 rows and the maximum is 10,000. Results report truncation and a next cursor.

## Generic read-only fitting experiments

The API exposes `data.column`, `row`, `dataset`, `sweep`, `product`, and
`experiment`. An experiment declares its fit selector, variants, columns,
configure/collect callbacks, stable primitive cache inputs, variant bound, and
ordering. Configure callbacks receive only a leased `FitDraft`; collect callbacks
receive only a leased calculated `FitSnapshot`. Both expire after their callback.
Do not expose raw eos, SQLAlchemy, or GUI objects to scripts.

`FitDraft` covers local ship, character/skills, mode, damage/target profiles,
security, fit/character implants, boosters, modules/drones/fighters/cargo, charges, mutations,
states, amounts, abilities, spool/RAH settings, factor reload, and restriction
settings. External projections and command fits remain intentionally excluded.

Experiments default to 100 variants with a hard maximum of 1,000. Dataset rows
are declared, type checked, limited to 10,000, and are the only supported output
for tables/charts. Generic work is bounded to two workers, cancellable, cached,
dependency-aware, and publishes partial progress.

`data.mutation_analysis()` is the separate fit-independent catalog operation
for abyssal comparisons. It accepts a baseline module, candidates,
mutaplasmids, raw attribute names, independent/joint mode, deterministic seed,
adaptive trial bounds, and requested relative confidence precision. It returns
success probability and Wilson 95% intervals, inverse expected-roll intervals,
successful means, and trial counts. Item attributes which the selected
mutaplasmid does not change remain fixed; this is how base properties such as
an MWD's capacitor-capacity multiplier are included correctly.

## Declarative displays

Existing layout, text, stat, comparison, basic table, select, checkbox, button, and separator widgets remain supported.

Long option sets use `search_select()`, which opens a resizable search dialog,
and `multi_select()`, which provides a filterable checklist and stores an
ordered primitive tuple in window state.
Multiple `multi_select()` widgets in a horizontal `row()` divide the available
width evenly and must not force an outer horizontal scrollbar.

Dataset-oriented additions include:

- `pyfa.ui.data_table()` — sortable table, selection state, optional item-detail navigation,
  persistent per-script column visibility, and table-local horizontal scrolling.
- `pyfa.ui.tree()` — hierarchy display from dataset fields.
- `pyfa.ui.gauge()` — bounded numeric display.
- `pyfa.ui.axis()` — linear, log, or symlog axis specification.
- `pyfa.ui.chart()` — scatter/bubble, line/step/area, bar/hbar/stacked bar, histogram, and heatmap charts.

Charts are rendered with a Pyfa-owned embedded Matplotlib canvas. They support tooltips, legends, zoom/pan/reset, point selection, and optional supported entity navigation. Missing coordinates are skipped and reported. Large displays are deterministically downsampled above 5,000 rendered points without modifying the underlying result.

Do not allow scripts to construct arbitrary wx objects or directly reuse internal fit-graph classes. Existing graph code is fit-specific and is not the public chart API.

## Extension installation and runtime

Recommended folder structure:

```text
<saved-data>/scripts/
  org.example.extension/
    manifest.json
    main.py
    helpers.py
```

The containing folder must be copied, not only its contents. A `main.py` directly inside the Scripts directory is a loose script and therefore needs literal `SCRIPT_METADATA`. The 500MN example includes both manifest and literal metadata, so its `main.py` can also be used alone.

Scripts are inert until the user selects Run. Refresh discovers literal metadata without importing code. Every script exports `run(pyfa)` and returns exactly one `pyfa.ui.window(render=..., title=..., initial_size=...)`. A rerun loads a fresh unique module namespace and replaces the old result window only after import, run, and window validation succeed; failures leave the previous working window open. Closing or replacing a window cancels its owned operations and unloads its namespace.

## Examples

- `examples/scripts/org.pyfa.500mn-mwd/` — runs the `Machariel AC Muta` capacitor scenario for all 26 published 500MN Microwarpdrives and shows a horizontal duration chart plus sortable table.
- `examples/scripts/org.pyfa.compare-fits/` — folder extension with a relative helper import and grouped fit-comparison views.
- `examples/scripts/org.pyfa.mutation-baseline/` — generic catalog-only abyssal baseline, probability, and expected-cost calculator.
- `examples/scripts/simple_comparison.py` — minimal loose-file extension.

The 500MN catalog currently resolves 26 variants in the bundled game database. `500MN Microwarpdrive I` should derive `320 GJ / 10 s = 32 GJ/s`.

## Async and threading invariants

- Script `run()` functions, render functions, and wx widget construction run on the wx main thread; `run()` must only assemble the window definition.
- Collection queries and experiments use the scripting service's bounded worker executor and return a loading placeholder immediately.
- Experiment workers receive cancellation events and publish partial `QueryResult` progress; stale generations never republish.
- Worker or price callbacks must marshal subscriber notifications through `wx.CallAfter` when not on the main thread.
- Fit changes invalidate cached query results.
- Price completion invalidates loading query results and triggers rerendering.
- Cache invalidation may race with the first `execute_query()` return. Always use a local loading fallback rather than indexing `_query_results[key]` unconditionally. A regression test covers this exact race.
- Query-cache keys include a per-operation invalidation generation. Fit-change invalidation is dependency-aware: a named or ID-based scenario records its source fit ID and `modified` version and is invalidated only when that version changes. Pyfa also emits `FIT_CHANGED` for simple fit selection, which must preserve a ready scenario result. Generic fit queries depend on all fits. An in-flight worker from an older generation must be discarded and must not block a replacement worker or republish stale data.
- Each result window has a unique run ID. Query and experiment cache keys include it so hot reruns cannot reuse or publish stale work from a prior source load.
- Named-fit scenarios read saved fits directly with `eos.db.getFitList()` on the worker. Do not route them through the generic fit source, which invokes `service.fit` and can start active-fit recalculation off the main thread.
- Shutting down scripting must cancel outstanding query futures without blocking application exit.

The user previously encountered `Unable to render this script panel` in the retired embedded-panel prototype. The log showed a `KeyError` from the initial async cache handoff. This is fixed in `ScriptingService.execute_query()` by returning the local loading placeholder if concurrent invalidation removes the cache entry.

## Running and verification

Run Pyfa from the repository root:

```bash
python pyfa.py
```

Focused verification:

```bash
python -m pytest -q tests/test_service/test_scripting.py tests/test_service/test_scripting_docs.py
python -m compileall -q service/scripting gui/scriptingPanel.py \
  gui/scriptingHub.py examples/scripts
git diff --check
```

The focused scripting and documentation tests cover discovery, queries, experiments, examples, reference drift, documentation links, and packaging. Pyfa has also started successfully under `xvfb-run`, and an actual wx result window constructed the Matplotlib chart, toolbar, and dataset table.

The broader legacy test suite is not currently self-contained in this checkout. Known unrelated failures include missing `DB` fixtures, an uninitialized saved-data schema during test collection, old locale tests calling `str.decode`, and a pre-existing `DmgTypes.__repr__` assertion mismatch. Do not attribute those failures to scripting without confirming a direct connection.

For GUI startup smoke testing without modifying normal saved data, use a unique temporary save path and a virtual display:

```bash
xvfb-run -a python pyfa.py --savepath /tmp/pyfa-scripting-smoke --debug
```

GUI execution may require sandbox escalation. Do not point destructive cleanup commands at the repository root, the user's home directory, or their real saved-data directory.

## Debugging user reports

The concise window error is backed by a full traceback in the latest Pyfa log, normally under the configured saved-data directory (commonly `~/.pyfa/pyfa-YYYY-MM-DD.log`). Inspect that traceback before changing code.

Common statuses:

- `missing top-level literal SCRIPT_METADATA` — a `.py` file is directly in the Scripts folder. Add literal metadata or move it into a manifest-based extension folder.
- `run failed` — inspect the candidate traceback in the Script Hub/logs; an older working window is retained.
- `Unable to render this script window` — inspect the logged traceback; the renderer isolates the failure to one result window.
- Empty or loading price chart — verify configured market source/system and wait for the asynchronous price callback.

When adding fields, widgets, or entity adapters, update `docs/scripting.md`, the Preferences API browser data, relevant examples, and focused tests together.
