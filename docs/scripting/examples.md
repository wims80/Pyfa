# Bundled scripting examples

[Getting started](../scripting.md) · [UI reference](ui.md) ·
[Data reference](data.md) · [Experiments](experiments.md)

Examples are installed with Pyfa under `examples/scripts` but are not copied into
the user's Scripts directory automatically. Copy an entire example folder with
**Scripts → Open Scripts Folder**, refresh the Script Hub, and run it directly.
Examples are trusted Python source; read them before running them just as you
would any third-party extension.

## UI gallery

`org.pyfa.ui-gallery` is the visual catalog for the declarative UI API. Its
window demonstrates:

- Columns, rows, titled groups, text, stats, comparisons, gauges, and separators.
- Static tables, dataset tables, trees, selection state, detail navigation, and
  progress.
- Selects, checkboxes, buttons, window state, and explicit refreshes.
- Scatter, bubble, line, step, area, bar, horizontal bar, stacked bar,
  histogram, and heatmap charts.
- Series legends, color/size fields, tooltips, axis specifications, and chart
  selection.

The chart selector intentionally renders one chart at a time so the gallery
remains responsive in a normal result window.

## Data API tour

`org.pyfa.api-tour` demonstrates two common data paths:

- A catalog view queries all published 500MN Microwarpdrives, derives
  capacitor use per second from display-unit attributes, and presents a chart
  and sortable table.
- An active-fit view reads computed fitting fields, builds a declared dataset
  from `fit.children("modules")`, displays modified module attributes, and shows
  a relationship traversal query over fitted modules.

The fit view returns an instructional message when no fit is open. This is the
recommended pattern for fit-dependent third-party scripts.

## Machariel 500MN capacitor experiment

`org.pyfa.500mn-mwd` is a complete generic fitting experiment. It loads the
saved fit named `Machariel AC Muta`, replaces its 500MN Microwarpdrive II with
every published 500MN MWD, runs all modules at their maximum non-overheated
state except the 100MN afterburner and capacitor boosters, and compares time to
empty.

The output includes a color-coded horizontal bar chart with a legend and a
sortable result table. It reads `fit.capacitor.capacity` after calculation, so
each replacement MWD's capacitor-capacity penalty is included. The source fit
is cloned and never modified.

This example is a useful template for any “replace one fitted entity with a
catalog of alternatives and compare calculated attributes” question.

## Abyssal baseline calculator

`org.pyfa.mutation-baseline` is a catalog-only generic calculator. A searchable
picker chooses any mutable baseline module; candidates are restricted to its
exact variation family. Filterable checklists choose candidates,
mutaplasmids, and both mutable and fixed item attributes. Independent mode
tests each target separately, while joint mode requires one roll to meet every
selected target.

The result table reports success probability, 95% confidence intervals,
expected rolls, market prices, and expected consumed-input cost versus buying
the baseline. Its cost model consumes one candidate module and one
mutaplasmid per attempt with no resale value for failures. No active or saved
fit is read. Its three selection lists share one responsive row. Right-click a
result-table heading to choose persistent visible columns; wide results scroll
inside the table rather than widening the script window.

## Fit comparison

`org.pyfa.compare-fits` demonstrates a folder extension with a relative helper
import, multiple grouped views, open-fit references, controls, price loading, scalar
comparisons, and base versus modified ship attributes.

## Minimal loose script

`simple_comparison.py` is the smallest complete loose-file example. It declares
literal `SCRIPT_METADATA`, returns one result window, handles the absence of an
active fit, and displays total DPS.

## Recipe: query and chart catalog attributes

```python
field = pyfa.data.field
query = (
    pyfa.data.query("item")
    .where(field("item.group_id").eq(46))
    .derive(
        "cap_per_second",
        field("item.attribute.display.capacitorNeed")
        / field("item.attribute.display.duration"),
        unit="GJ/s",
    )
    .select("identity.name", "item.meta_group", "cap_per_second")
    .order_by("cap_per_second")
)

def render(context):
    result = context.execute(query)
    return pyfa.ui.column(
        pyfa.ui.chart(
            "scatter",
            result,
            x="item.meta_group",
            y="cap_per_second",
            label="identity.name",
            tooltip=("identity.name",),
        ),
        pyfa.ui.data_table(result),
    )
```

## Recipe: inspect fields before choosing one

```python
def run(pyfa):
    for info in pyfa.data.schema("module"):
        if "capacitor" in info.id.casefold():
            pyfa.log.info("{} [{}]", info.id, info.unit or "no unit")
    return pyfa.ui.window(render=lambda _context: pyfa.ui.text("See the Pyfa log"))
```

Use this during development, then select a documented normalized field or an
explicit raw/display dynamic field in the finished script.
