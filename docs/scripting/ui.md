# Scripting UI reference

[Getting started](../scripting.md) · [Data reference](data.md) ·
[Experiments](experiments.md) · [Examples](examples.md)

Scripts describe result windows with immutable widgets. They never create wxPython or
Matplotlib objects directly. A render callback must return exactly one widget;
use `column`, `row`, or `group` as the root when several elements are needed.

## Result window

```python
return pyfa.ui.window(
    title="Module Comparison",
    render=render,
    initial_size=(1000, 700),
)
```

`run(pyfa)` must return exactly one value created by `ui.window()`. `title`
defaults to the script metadata name. `initial_size` defaults to `(1000, 700)`
and must be between 480×320 and 5000×5000. The resulting floating tool window
is resizable. `render` receives a `RenderContext` and must return a declarative
widget.

Render callbacks run on the main UI thread. Use `context.execute()` for queries
or fitting experiments and render the returned loading state. Exceptions are
isolated to the window and logged with a traceback.

## Layout widgets

### `column(*children)`

Places child widgets vertically in their declared order. It is the usual window
root. All arguments must be widgets.

```python
return pyfa.ui.column(pyfa.ui.text("Summary"), pyfa.ui.stat("DPS", 720, "DPS"))
```

### `row(*children)`

Places child widgets horizontally. Rows do not automatically wrap, so prefer a
column or table for many values.

```python
pyfa.ui.row(pyfa.ui.stat("CPU", 410, "tf"), pyfa.ui.stat("PG", 950, "MW"))
```

### `group(title, *children)`

Places children vertically inside a titled border. `title` must be a primitive
value.

```python
pyfa.ui.group("Capacitor", pyfa.ui.stat("Capacity", 6_200, "GJ"))
```

## Text and scalar displays

### `text(text)`

Displays one primitive value as text. It does not interpret Markdown or HTML.

### `stat(label, value, unit=None, tooltip=None, icon=None)`

Displays a label and scalar value. `value` may be a primitive or
`ParameterValue`. Loading, unavailable, error, and `None` values display as an
em dash. The explicit `unit` overrides the value's unit. `tooltip` is attached
to the value.

Supported icon names are `ship`, `turret`, `droneDPS`, `volley`,
`capacitorInfo`, `maxVelocity`, and `totalPrice`. Unknown icons are omitted.

```python
pyfa.ui.stat(
    "Capacitor",
    fit.read("fit.capacitor.capacity"),
    tooltip="Capacity after all fitted modifiers",
    icon="capacitorInfo",
)
```

### `compare(label, left, right, unit=None)`

Compares two primitive or `ParameterValue` values. Numbers show left, right,
delta, and percent difference relative to the right value. A zero denominator
has no percentage. Strings and booleans show equality. Mismatched types and
non-ready values show a neutral placeholder.

```python
pyfa.ui.compare("DPS", candidate_dps, baseline_dps, "DPS")
```

### `gauge(label, value, minimum=0, maximum=100, unit=None)`

Shows a bounded horizontal gauge and its formatted value. `maximum` must be
greater than `minimum`. Numeric values outside the bounds are visually clamped;
the displayed value is unchanged. Non-ready values leave the gauge empty.

```python
pyfa.ui.gauge("CPU used", cpu_used, 0, cpu_total, "tf")
```

### `separator()`

Displays a horizontal separator line.

## Tables and trees

### `table(columns, rows)`

Displays a small, static table. `columns` is a non-empty iterable of strings.
Every row must have the same number of primitive or `ParameterValue` cells as
there are columns. It has no sorting, selection, or detail navigation.

```python
pyfa.ui.table(("Module", "Count"), (("Gyrostabilizer II", 3), ("Tracking Enhancer II", 1)))
```

### `data_table(result, columns=None, selection_key=None, open_details=False, column_visibility_key=None)`

Displays a `QueryResult` or declared dataset. `columns` defaults to all result
columns and otherwise contains column IDs in display order. Clicking a heading
sorts the visible rows; clicking it again reverses the order.

Right-click any visible heading to disable that column or open the persistent
column manager. The manager can sort its checked list by column name or enabled
state. At least one column must remain visible. Choices are stored per script
and table across Pyfa restarts. Set `column_visibility_key` to a stable,
non-empty string when a table should retain the same preferences as its schema
evolves; otherwise Pyfa derives a key from the ordered column IDs. Wide tables
scroll horizontally inside the table without widening the script window.

If `selection_key` is set and a selected row has a reference, the reference ID
is written to window state under that key. With `open_details=True`, activating an
item-backed row opens Pyfa's item details. Other reference kinds currently have
no detail view. Loading, empty, error, and truncated results receive standard
messages.

```python
pyfa.ui.data_table(
    result,
    columns=("identity.name", "price.market"),
    selection_key="selected_type_id",
    open_details=True,
    column_visibility_key="market-items",
)
```

### `tree(result, label="identity.name", parent=None, selection_key=None)`

Displays referenced result rows as a hierarchy. `label` is the displayed column
ID. `parent`, when supplied, is a column containing the parent reference ID.
Rows whose parent is absent are placed at the root. With `selection_key`, the
selected reference ID is stored in window state. Use `data.row(...,
reference=ref)` when building a declared hierarchical dataset.

## Progress

### `progress(result, label=None)`

Displays `result.completed_count / result.total_count` as a progress gauge.
Experiments update these counts while running. Ready queries and declared datasets
appear complete. The widget does not schedule work itself; pass it the same result
returned by `context.execute()`.

```python
result = context.execute(experiment)
return pyfa.ui.column(
    pyfa.ui.progress(result, "Calculating variants"),
    pyfa.ui.data_table(result),
)
```

## Controls and state

Controls store primitive values or flat primitive tuples in the current window's session-only state and
rerender that window. State is discarded when the window closes and is isolated by script run.

### `select(key, label, options, default=None)`

`options` contains `(primitive_value, visible_label)` pairs. `default`, when not
`None`, must be one of the option values. On selection, the chosen value is
stored at `key` before rerendering. Choices open in a display-level popup sized
for their labels and item count, so enclosing rows, groups, and scrolled content
do not clip the list.

```python
kind = context.state.get("chart_kind", "scatter")
control = pyfa.ui.select(
    "chart_kind",
    "Chart",
    (("scatter", "Scatter"), ("bar", "Bar")),
    default="scatter",
)
```

### `checkbox(key, label, default=False)`

Stores a boolean at `key` and rerenders after changes.

### `search_select(key, label, options, default=None, placeholder="Search…")`

Shows the current value and opens a resizable, display-level search dialog.
`options` and `default` follow `select()`. Choosing a value stores it and
rerenders. Use this for long catalogs whose choices should not be constrained
by the size of their parent widget.

### `multi_select(key, label, options, default=(), searchable=True)`

Shows a filterable checklist with **Select visible** and **Clear visible**
actions. State is an ordered tuple of selected option values. Checklist changes
are stored immediately but do not rerender; this keeps filtering and bulk
selection responsive. A following action button can call `context.refresh()`
when downstream queries should use the new selection.

### `button(label, handler)`

Calls `handler(context)` on the main UI thread. A handler normally updates
`context.state` and calls `context.refresh()`. Exceptions replace the window content with
a concise action error and are written to the log.

```python
def reset(context):
    context.state.set("chart_kind", "scatter")
    context.refresh()

pyfa.ui.button("Reset", reset)
```

## Axes

### `axis(label=None, unit=None, scale="linear", minimum=None, maximum=None)`

Creates an axis specification for `chart()`. `scale` is `"linear"`, `"log"`, or
`"symlog"`. `minimum` and `maximum` set optional visible bounds. Logarithmic
axes require positive plotted values. For `hbar`, the dataset's `y` values are
drawn on the physical horizontal axis, so its numeric configuration comes from
`y_axis`; `x_axis` labels the category axis.

## Charts

```python
pyfa.ui.chart(
    kind,
    result,
    x,
    y=None,
    series=None,
    label=None,
    color=None,
    size=None,
    x_axis=None,
    y_axis=None,
    title=None,
    tooltip=None,
    selection_key=None,
    open_details=False,
    bins=20,
)
```

`result` must be a `QueryResult`. `x`, `y`, `series`, `label`, `color`, `size`,
and `tooltip` entries are result column IDs. Every chart except `histogram`
requires `y`. `x_axis` and `y_axis` must come from `ui.axis()`.

`series` groups rows and creates a legend. In `hbar`, series colors are assigned
per bar and the legend is placed below the graph. `color` supplies numeric color
values for scatter/bubble plots and heatmap cell intensity. `size` controls
scatter/bubble marker area and defaults to 36 with a minimum of 12. `label` and
`tooltip` fields appear on hover. `selection_key` stores the selected reference
ID, and double-clicking a point opens supported item details when
`open_details=True`.

Charts include Pyfa-owned pan, zoom, home/reset, and save controls. Rows with
missing or nonnumeric coordinates are omitted and reported. Displays above
5,000 points are deterministically downsampled without changing the underlying
result.

| Kind | Required mapping | Behavior |
| --- | --- | --- |
| `scatter` | numeric/string `x`, numeric `y` | Points; supports numeric `color` and `size`. |
| `bubble` | numeric/string `x`, numeric `y` | Scatter plot intended for a `size` field. |
| `line` | numeric/string `x`, numeric `y` | Connected points, split by `series`. |
| `step` | numeric/string `x`, numeric `y` | Midpoint step lines, split by `series`. |
| `area` | numeric/string `x`, numeric `y` | Filled area per series. |
| `bar` | category/numeric `x`, numeric `y` | Side-by-side series bars. |
| `hbar` | category `x`, numeric `y` | Horizontal bars with category labels and color-coded series. |
| `stacked_bar` | category/numeric `x`, numeric `y` | Series values stacked by equal `x`. |
| `histogram` | numeric `x`; omit `y` | Distribution with `bins` from 1 through 200. |
| `heatmap` | category/numeric `x`, numeric `y` | Matrix cells; numeric `color` supplies intensity. |

```python
pyfa.ui.chart(
    "hbar",
    result,
    x="identity.name",
    y="capacitor_time",
    series="item.meta_group",
    label="identity.name",
    y_axis=pyfa.ui.axis("Time to empty", "s"),
    tooltip=("item.meta_group", "capacitor_capacity"),
    title="Capacitor life by MWD",
)
```

The bundled `org.pyfa.ui-gallery` extension provides an executable example of
every element and chart kind described here.
