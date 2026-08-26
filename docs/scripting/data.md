# Data, entity, and query reference

[Getting started](../scripting.md) · [UI reference](ui.md) ·
[Experiments](experiments.md) · [Examples](examples.md)

The data API exposes immutable public references and primitive values. It does
not expose eos objects, database sessions, GUI objects, or provider-specific
market APIs.

For the exhaustive generated inventory of entity relationships and fixed field
metadata, see [Stable entity and field catalog](reference.md).

## Discovering the installed API

```python
pyfa.data.capabilities()       # frozenset[str]
pyfa.data.has_capability(name)
pyfa.data.entity_kinds()       # tuple[EntityInfo, ...]
pyfa.data.schema()             # all stable FieldInfo records and field patterns
pyfa.data.schema("module")     # fields for modules, including current game attributes
pyfa.data.parameters("fit")   # ParameterInfo records for a scope
pyfa.data.parameters(ref)      # fields actually readable from one reference
```

The generated [field reference](reference.md) lists the same stable schema. Use these discovery
methods for game attributes because their names and metadata follow the EVE data
release installed with Pyfa.

`EntityInfo` contains `kind`, `label`, `top_level`, and `relations`.
`FieldInfo` contains `id`, `label`, `kinds`, `value_type`, `unit`, `description`,
`asynchronous`, `filterable`, `sortable`, `aggregatable`, and `high_is_good`.
`ParameterInfo` contains `id`, `label`, `scope`, `value_type`, `unit`,
`description`, and `asynchronous`.

## Entity kinds

Only top-level kinds may be passed to `data.query(kind)`. Relationship-only
kinds are reached with `Reference.children()` or `Query.traverse()`.

| Kind | Direct query | Main relationships |
| --- | --- | --- |
| `item` | yes | group, category, market group, meta group, variations, effects, required skills, mutaplasmids |
| `mutaplasmid` | yes | item, result item, applicable items, mutation attributes |
| `mutation_attribute` | no | none |
| `category` | yes | groups, items |
| `group` | yes | category, items |
| `market_group` | yes | parent, children, items |
| `meta_group` | yes | items |
| `fit` | yes | ship, character, local fitted collections, mode, profiles, projections |
| `character` | yes | skills, implants, fits |
| `damage_pattern` | yes | none |
| `target_profile` | yes | none |
| `implant_set` | yes | implants |
| `ship` | no | item |
| `module` | no | item, charge |
| `drone` | no | item, charge |
| `fighter` | no | item, charge, abilities |
| `projected_module` | no | item, charge |
| `projected_drone` | no | item, charge |
| `projected_fighter` | no | item, charge, abilities |
| `cargo` | no | item |
| `implant` | no | item |
| `booster` | no | item |
| `skill` | no | item |
| `mode` | no | item |
| `charge` | no | item |
| `fighter_ability` | no | none |
| `effect` | no | none |

Queries over catalog kinds contain published/user-visible data. Fit queries
contain saved fits, using the currently open calculated instance when one is
available. Damage patterns and target profiles include built-in and saved
records.

## References

```python
active = pyfa.data.active_fit()       # Reference | None
opened = pyfa.data.open_fits()        # tuple[Reference, ...]
fit = pyfa.data.fit(fit_id)           # Reference | None
item = pyfa.data.item(type_id)        # Reference | None
mutaplasmid = pyfa.data.mutaplasmid(type_id)
```

A `Reference` has immutable `kind`, `id`, and `name` properties:

```python
value = ref.read("fit.dps.total")
number = ref.value("fit.dps.total", 0)
available = ref.parameters()
modules = fit.children("modules")
```

`read()` always returns a `ParameterValue`; it does not raise for an unknown or
temporarily unavailable field. `value()` returns only a ready, non-`None` value
and otherwise returns the supplied default.

`ParameterValue` properties are:

| Property | Meaning |
| --- | --- |
| `value` | `str`, `int`, `float`, `bool`, or `None`. |
| `status` | `ready`, `loading`, `unavailable`, or `error`. |
| `unit` | Display unit or `None`. |
| `error` | Diagnostic text for unavailable/error values. |

Fit relationships are `ship`, `character`, `modules`, `drones`, `fighters`,
`cargo`, `implants`, `boosters`, `mode`, `damage_pattern`, `target_profile`,
`projected_modules`, `projected_drones`, and `projected_fighters`. The complete
source/relation/target mapping is in the generated catalog.

## Stable and dynamic fields

Stable fields cover identity, taxonomy, fit metadata, fitted entity state,
profiles, damage patterns, target profiles, all computed fit outputs, and
prices. Their exact types and units are in the
[stable field catalog](reference.md#stable-fields).

Game attributes use these naming patterns:

| Pattern | Meaning |
| --- | --- |
| `item.attribute.raw.<name>` | Explicit raw item attribute. |
| `item.attribute.display.<name>` | Item attribute converted to Pyfa display units. |
| `entity.attribute.base.raw.<name>` | Explicit raw unmodified fitted value. |
| `entity.attribute.base.display.<name>` | Unmodified value in display units. |
| `entity.attribute.modified.raw.<name>` | Explicit raw calculated fitted value. |
| `entity.attribute.modified.display.<name>` | Calculated fitted value in display units. |
| `character.skill.<type_id>.level` | Character skill level by skill type ID. |

Choose raw or display explicitly. Display fields apply the
same unit conversions as Pyfa, such as converting `10000` duration milliseconds
to `10 s`. A field can exist in the schema but be unavailable on a particular
entity when that entity does not have the underlying attribute.

`price.market` works on item-backed references. Fit prices are `price.ship`,
`price.fittings`, `price.drones`, `price.cargo`, `price.character`, and
`price.total`. Prices honor Pyfa's configured source and market system. They are
asynchronous and may be unavailable for unsupported items.

## Expressions

Start an expression with `data.field(field_id)`. Expressions are immutable, so
each call returns a new expression.

| Operation | Method/operator |
| --- | --- |
| Equality | `eq(value)`, `ne(value)` |
| Ordering | `lt`, `le`, `gt`, `ge`, `between(low, high)` |
| Membership | `one_of(values)` |
| Text | `contains(text, case_sensitive=False)`, `starts_with(...)` |
| Null handling | `is_null()`, `coalesce(value)` |
| Boolean | `&`, `\|`, `~` |
| Arithmetic | `+`, `-`, `*`, `/`, `**` |
| Numeric transforms | `absolute()`, `rounded(digits=0)` |

Use parentheses around boolean combinations because Python's operator
precedence still applies. Division by zero and invalid arithmetic produce an
unavailable cell rather than crashing the query.

```python
field = pyfa.data.field
predicate = (
    field("item.group_id").eq(46)
    & field("identity.name").contains("500MN")
    & field("item.published").eq(True)
)
```

## Queries

```python
query = (
    pyfa.data.query("item")
    .where(field("item.group_id").eq(46))
    .derive(
        "cap_per_second",
        field("item.attribute.display.capacitorNeed")
        / field("item.attribute.display.duration"),
        label="Capacitor use",
        unit="GJ/s",
    )
    .select("identity.name", "item.meta_group", "cap_per_second")
    .order_by("cap_per_second")
    .limit(100)
)

result = context.execute(query)
```

Public `Query` methods:

- `traverse(relation_id, target_kind)` flattens one documented relationship.
- `where(*expressions)` adds filters.
- `derive(column_id, expression, label=None, unit=None)` adds a calculated
  numeric column.
- `select(*field_ids)` chooses output columns.
- `order_by(field_id, descending=False, nulls="last")` adds ordering.
- `group_by(*field_ids)` selects grouping keys.
- `aggregate(column_id, function, field_id=None, percentile=None)` adds an
  aggregate. Functions are `count`, `sum`, `min`, `max`, `mean`, `median`, and
  `percentile`.
- `limit(amount)` limits results from 1 through 10,000; the default is 1,000.
- `page(size=1000, cursor=None)` requests a page from a nonnegative cursor.

Traversal changes the kind on which filters, selections, and fields are
evaluated. This query returns fitted modules from every saved fit:

```python
modules = (
    pyfa.data.query("fit")
    .traverse("modules", "module")
    .select("identity.name", "item.group", "entity.state")
    .limit(100)
)
```

Grouped queries return grouping columns plus aggregate columns and no row
reference:

```python
summary = (
    pyfa.data.query("item")
    .group_by("item.meta_group")
    .aggregate("variants", "count")
    .aggregate("average_price", "mean", "price.market")
    .order_by("variants", descending=True)
)
```

Apply selective, non-price filters before requesting `price.market`. A price
query matching more than 10,000 references is rejected instead of scheduling a
catalog-wide price request.

## Abyssal mutation analysis

`data.mutation_analysis(...)` creates a fit-independent, catalog-only analysis:

```python
operation = pyfa.data.mutation_analysis(
    id="comparison",
    baseline=baseline_item,
    candidates=candidate_items,
    mutaplasmids=selected_mutaplasmids,
    attributes=("capacitorNeed", "capacitorCapacityMultiplier"),
    mode="joint",                 # or "independent"
    min_trials=1_000_000,
    max_trials=5_000_000,
    relative_ci=0.005,
    seed=0,
)
result = context.execute(operation)
```

Candidates should come from `baseline.children("variations")`. Applicable
mutaplasmids are available through `candidate.children("mutaplasmids")`; each
mutaplasmid exposes `attributes`, `item`, `result`, and `applicable_items`.
Mutation attributes expose minimum/maximum multipliers and whether higher is
better. Selected item attributes which a mutaplasmid does not change are held
at the candidate's base value. This is important for fixed properties such as
an MWD's `capacitorCapacityMultiplier` penalty.

Independent mode emits one row per candidate, mutaplasmid, and attribute.
Joint mode requires every selected attribute to meet the baseline on the same
roll. Results contain success probability, its Wilson 95% interval, expected
rolls and the inverse interval, successful mean values, trial counts, and
precision warnings. Sampling is deterministic and continues adaptively from
`min_trials` up to `max_trials`. Market cost policy is deliberately left to the
script; multiply expected rolls by whichever consumed inputs your model uses.

## Results and rows

`context.execute(query)` returns an immutable `QueryResult`:

| Property | Meaning |
| --- | --- |
| `status` | `ready`, `loading`, or `error`. |
| `columns` | Tuple of `QueryColumn` metadata. |
| `rows` | Tuple of `QueryRow` values. |
| `total_count` | Matching rows before pagination, or experiment variant count. |
| `completed_count` | Completed experiment/dataset rows. |
| `truncated` | Whether more query rows exist. |
| `next_cursor` | Cursor for the next page, or `None`. |
| `warnings` | Nonfatal diagnostic messages. |
| `error` | Top-level failure text. |

`QueryColumn` has `id`, `label`, `value_type`, `unit`, and `description`.
`QueryRow.reference` is the source public reference when one exists.
`row.read(column_id)` returns a `ParameterValue`; `row.value(column_id,
default=None)` returns its ready value or the fallback.

Render loading and partial results immediately. Pyfa rerenders when background
queries, experiments, or price requests complete.
