# Datasets and fitting experiments

[Getting started](../scripting.md) · [UI reference](ui.md) ·
[Data reference](data.md) · [Examples](examples.md)

Declared datasets are the interchange format for tables, trees, charts, and
script-calculated values. Experiments extend datasets by recalculating a
detached fit for each input variant. Neither feature modifies saved fits.

## Declared datasets

Create columns first, then rows, then the result:

```python
columns = (
    pyfa.data.column("name", "Module", "string"),
    pyfa.data.column("score", "Efficiency", "number", "HP/GJ"),
    pyfa.data.column("preferred", "Preferred", "boolean"),
)
rows = (
    pyfa.data.row({"name": "Example A", "score": 2.4, "preferred": True}),
    {"name": "Example B", "score": 3.1, "preferred": False},
)
result = pyfa.data.dataset(columns, rows, warnings=())
```

### `data.column(id, label=None, value_type="any", unit=None, description=None)`

Creates immutable `QueryColumn` metadata. IDs must be non-empty and unique in a
dataset. Types are `any`, `string`, `integer`, `number`, and `boolean`.
`integer` rejects booleans; `number` accepts integers and floats but rejects
booleans.

### `data.row(values, reference=None)`

Creates a row specification. `values` maps every declared column ID to a
primitive, `None`, or `ParameterValue`. Supplying a public `reference` enables
selection, tree parent matching, and supported item-detail navigation. Plain
dictionaries are accepted when no reference is needed.

### `data.dataset(columns, rows, warnings=())`

Validates and returns a ready `QueryResult`. Rows must provide exactly the
declared IDs and ready values must match column types. Datasets may contain at
most 10,000 rows. `completed_count` and `total_count` equal the row count.

## Experiment flow

An experiment selects a saved fit, resolves one or more sweeps, clones the fit
for each variant, applies configuration changes to the clone, calculates it,
and collects declared output values:

```text
sweep or product → detached FitDraft → calculate → FitSnapshot → QueryResult
```

```python
field = pyfa.data.field
candidates = (
    pyfa.data.query("item")
    .where(field("item.group_id").eq(46))
    .where(field("identity.name").contains("500MN"))
    .select("identity.name", "item.meta_group")
)

columns = (
    pyfa.data.column("name", "Microwarpdrive", "string"),
    pyfa.data.column("capacity", "Capacitor capacity", "number", "GJ"),
    pyfa.data.column("time", "Time to empty", "number", "s"),
)

def configure(draft, variant):
    candidate = variant["mwd"].reference
    draft.modules.one(type_id=12084).replace(candidate)
    for module in draft.modules:
        module.set_max_state(overheat=False)

def collect(snapshot, variant):
    candidate = variant["mwd"].reference
    stable = snapshot.value("fit.capacitor.stable", False)
    return {
        "name": candidate.name,
        "capacity": snapshot.read("fit.capacitor.capacity"),
        "time": None if stable else snapshot.value("fit.capacitor.state"),
    }

experiment = (
    pyfa.data.experiment(
        id="mwd-capacitor",
        fit="My saved fit",
        variants=pyfa.data.sweep("mwd", candidates),
        columns=columns,
        configure=configure,
        collect=collect,
        inputs={"replaced_type_id": 12084},
        max_variants=100,
    )
    .order_by("time", descending=True)
)

def render(context):
    result = context.execute(experiment)
    return pyfa.ui.column(
        pyfa.ui.progress(result, "Calculating alternatives"),
        pyfa.ui.chart("hbar", result, x="name", y="time"),
        pyfa.ui.data_table(result),
    )
```

## Sweeps and variants

### `data.sweep(name, source)`

Defines one named input dimension. `source` may be an iterable or an immutable
`Query`. A query sweep yields `QueryRow` objects, so access its source reference
with `variant[name].reference`. An iterable yields its values unchanged.

### `data.product(*sweeps)`

Creates a Cartesian product of one or more uniquely named sweeps:

```python
variants = pyfa.data.product(
    pyfa.data.sweep("module", module_query),
    pyfa.data.sweep("skill_level", range(6)),
)
```

The `Variant` passed to callbacks supports `variant[name]` and
`variant.get(name, default)`.

## `data.experiment(...)`

```python
data.experiment(
    id,
    fit,
    variants,
    columns,
    configure,
    collect,
    inputs=None,
    max_variants=100,
)
```

- `id` is stable and unique within the extension.
- `fit` is a saved fit ID, case-insensitive saved-fit name, or fit reference.
- `variants` comes from `sweep()` or `product()`.
- `columns` is a non-empty tuple from `column()`.
- `configure(draft, variant)` mutates only the transient draft.
- `collect(snapshot, variant)` returns exactly the declared output columns.
- `inputs` contains every primitive or primitive sequence captured by callback
  behavior. It participates in cache identity.
- `max_variants` defaults to 100 and may not exceed 1,000.

`Experiment.order_by(column_id, descending=False, nulls="last")` may be chained.
Ordering column IDs must be declared, and `nulls` is `first` or `last`.

Experiments are cached within one script run by extension metadata, experiment
ID, fit selector, fit modification state, variants, columns, inputs, limits,
and ordering. A hot rerun always receives a fresh session cache. Keep `inputs`
complete whenever callback behavior depends on captured values.

## FitDraft

`configure()` receives a leased `FitDraft`. It supports these fitting-level
methods, all returning the draft for chaining:

| Method | Behavior |
| --- | --- |
| `set_ship(item)` | Replaces the ship or structure by item reference/type ID. |
| `set_mode(item=None)` | Applies a valid ship mode or clears it. |
| `set_character(character)` | Copies a character by reference/ID. |
| `set_skill(skill, level)` | Sets one skill by item/skill reference or type ID. |
| `set_damage_pattern(pattern)` | Copies a damage pattern by reference/ID or clears it. |
| `set_target_profile(profile)` | Copies a target profile by reference/ID or clears it. |
| `set_security(system=None, pilot=None)` | Sets system and/or pilot security. |
| `set_implant_location(location)` | Uses `fit` or `character` implants. |
| `set_factor_reload(enabled)` | Includes or excludes reload time. |
| `set_ignore_restrictions(enabled)` | Toggles fitting restrictions for the draft. |

Draft collections are `modules`, `drones`, `fighters`, `cargo`, `implants`,
`character_implants`, and `boosters`. Each `DraftCollection` supports iteration,
`len()`, `where(**criteria)`, `one(**criteria)`, `remove(entity)`, and
`add(item, amount=None, active_amount=None, active=True)`. Selectors are
`type_id`, `name`, `group`, `category`, and `slot`; comparisons are exact.
`one()` raises unless exactly one entity matches.

Each `DraftEntity` exposes `type_id`, `name`, `group`, `category`, `slot`,
read/write `amount`, read/write `active`, plus public `read()`, `value()`, and
`parameters()` methods. Mutators are:

| Method | Behavior |
| --- | --- |
| `replace(item)` | Replaces the entity while preserving supported local settings. |
| `set_state(state, clamp=False)` | Uses `offline`, `online`, `active`, or `overheated`. |
| `set_max_state(overheat=False)` | Selects the highest valid active/overheated state. |
| `set_charge(item)` / `clear_charge()` | Changes a valid charge. |
| `set_active_amount(value)` | Changes active drone/fighter count. |
| `set_ability(effect_id, active=True)` | Toggles a fighter ability or side effect. |
| `set_mutation_value(attribute, value)` | Sets one abyssal mutation by attribute ID/name. |
| `set_spool(amount, spool_type=None)` | Sets spool state; type is `damage` or `cycle`. |
| `set_rah_pattern(em, thermal, kinetic, explosive)` | Sets the reactive armor damage pattern. |

Invalid items, charges, states, selectors, or cardinalities raise and become a
failed variant row rather than altering the source fit.

## FitSnapshot and lifetime

`collect()` receives a calculated `FitSnapshot`. It has the same immutable
`kind`, `id`, `name`, `read()`, `value()`, `parameters()`, and `children()` API as
a reference. Snapshot children are leased snapshot references.

Drafts and draft entities expire when `configure()` returns. Snapshots and their
children expire when `collect()` returns. Retaining and reading them later
raises `RuntimeError`. Only primitives and `ParameterValue` instances may cross
into the persistent result.

## Execution, progress, and failures

Experiments use a bounded two-worker executor. `context.execute(experiment)`
returns a loading result immediately, publishes partial progress every ten
variants, and rerenders on completion. Stale work is cancelled when its source
fit changes or its script-run cache is invalidated.

One variant failure produces error-valued cells and a warning while successful
variants remain visible. Top-level validation or source-fit failures produce an
error result. External projections and command-fit relationships are excluded;
all local ship, character, mode, module, charge, mutation, implant, booster,
drone, fighter, cargo, profile, and security inputs are cloned.

The bundled `org.pyfa.500mn-mwd` example is a complete real-world experiment
that applies each MWD's capacitor-capacity penalty and never changes the saved
fit.
