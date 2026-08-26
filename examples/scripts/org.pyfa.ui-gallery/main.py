CHART_KINDS = (
    "scatter", "bubble", "line", "step", "area", "bar", "hbar",
    "stacked_bar", "histogram", "heatmap",
)


def _chart_dataset(pyfa):
    columns = (
        pyfa.data.column("x", "Sample", "number"),
        pyfa.data.column("y", "Value", "number", "points"),
        pyfa.data.column("series", "Series", "string"),
        pyfa.data.column("label", "Label", "string"),
        pyfa.data.column("color", "Intensity", "number"),
        pyfa.data.column("size", "Bubble size", "number"),
        pyfa.data.column("category", "Category", "string"),
        pyfa.data.column("rank", "Rank", "integer"),
    )
    rows = []
    for index in range(1, 7):
        for series, offset in (("Alpha", 0), ("Beta", 4)):
            rows.append({
                "x": index,
                "y": index * index + offset,
                "series": series,
                "label": "{} {}".format(series, index),
                "color": index + offset,
                "size": 18 + index * 9 + offset,
                "category": "Q{}".format(index),
                "rank": 1 if series == "Alpha" else 2,
            })
    return pyfa.data.dataset(columns, rows)


def _reference_dataset(pyfa):
    columns = (
        pyfa.data.column("name", "Material", "string"),
        pyfa.data.column("parent", "Parent type ID", "integer"),
        pyfa.data.column("quantity", "Example quantity", "integer"),
    )
    items = tuple(filter(None, (pyfa.data.item(type_id) for type_id in (34, 35, 36, 37))))
    rows = []
    for index, item in enumerate(items):
        rows.append(pyfa.data.row({
            "name": item.name,
            "parent": items[index - 1].id if index else None,
            "quantity": (index + 1) * 100,
        }, reference=item))
    return pyfa.data.dataset(columns, rows)


def _reset_controls(context):
    context.state.set("display_mode", "detailed")
    context.state.set("show_note", True)
    context.state.set("clicks", 0)
    context.refresh()


def _count_click(context):
    context.state.set("clicks", context.state.get("clicks", 0) + 1)
    context.refresh()


def _chart(pyfa, kind, result):
    common = {
        "result": result,
        "label": "label",
        "tooltip": ("series", "y", "color", "size"),
        "title": "{} chart".format(kind.replace("_", " ").title()),
        "selection_key": "selected_chart_item",
        "x_axis": pyfa.ui.axis("Sample", scale="linear"),
        "y_axis": pyfa.ui.axis("Value", "points", minimum=0),
    }
    if kind == "histogram":
        return pyfa.ui.chart(kind, x="y", bins=8, series="series", **common)
    if kind == "heatmap":
        return pyfa.ui.chart(kind, x="category", y="rank", color="color", **common)
    if kind == "hbar":
        return pyfa.ui.chart(kind, x="label", y="y", series="series", **common)
    if kind in ("bar", "stacked_bar"):
        return pyfa.ui.chart(kind, x="category", y="y", series="series", **common)
    if kind in ("scatter", "bubble"):
        return pyfa.ui.chart(kind, x="x", y="y", series="series", color="color", size="size", **common)
    return pyfa.ui.chart(kind, x="x", y="y", series="series", **common)


def run(pyfa):
    chart_result = _chart_dataset(pyfa)
    reference_result = _reference_dataset(pyfa)

    def basics(context):
        mode = context.state.get("display_mode", "detailed")
        show_note = context.state.get("show_note", True)
        clicks = context.state.get("clicks", 0)
        children = [
            pyfa.ui.text("This panel demonstrates layouts, scalar displays, controls, and state."),
            pyfa.ui.row(
                pyfa.ui.stat("DPS", 742.6, "DPS", tooltip="Example scalar value", icon="turret"),
                pyfa.ui.stat("Speed", 1_284, "m/s", icon="maxVelocity"),
            ),
            pyfa.ui.group(
                "Scalar displays",
                pyfa.ui.compare("Candidate DPS", 742.6, 690.0, "DPS"),
                pyfa.ui.gauge("CPU used", 438, 0, 550, "tf"),
            ),
            pyfa.ui.separator(),
            pyfa.ui.select(
                "display_mode", "Display mode",
                (("compact", "Compact"), ("detailed", "Detailed")),
                default="detailed",
            ),
            pyfa.ui.search_select(
                "example_item", "Searchable choice",
                ((34, "Tritanium"), (35, "Pyerite"), (36, "Mexallon")), default=34,
            ),
            pyfa.ui.multi_select(
                "example_columns", "Multiple choices",
                (("dps", "DPS"), ("cpu", "CPU"), ("capacitor", "Capacitor")),
                default=("dps", "capacitor"),
            ),
            pyfa.ui.checkbox("show_note", "Show state explanation", default=True),
            pyfa.ui.row(
                pyfa.ui.button("Count click", _count_click),
                pyfa.ui.button("Reset controls", _reset_controls),
            ),
            pyfa.ui.stat("Button clicks", clicks),
            pyfa.ui.table(
                ("State key", "Current value"),
                (("display_mode", mode), ("show_note", show_note), ("clicks", clicks)),
            ),
        ]
        if show_note:
            children.append(pyfa.ui.text("Control values live only for this panel and this Pyfa session."))
        return pyfa.ui.column(*children)

    def datasets(_context):
        return pyfa.ui.column(
            pyfa.ui.text("The same referenced dataset drives progress, a sortable table, and a tree."),
            pyfa.ui.progress(reference_result, "Declared dataset"),
            pyfa.ui.group(
                "Sortable data table",
                pyfa.ui.data_table(
                    reference_result,
                    columns=("name", "quantity"),
                    selection_key="selected_material",
                    open_details=True,
                    column_visibility_key="gallery-materials",
                ),
            ),
            pyfa.ui.group(
                "Hierarchy",
                pyfa.ui.tree(
                    reference_result,
                    label="name",
                    parent="parent",
                    selection_key="selected_tree_material",
                ),
            ),
        )

    def charts(context):
        selected = context.state.get("chart_kind", "scatter")
        options = tuple((kind, kind.replace("_", " ").title()) for kind in CHART_KINDS)
        return pyfa.ui.column(
            pyfa.ui.text("Choose a chart kind. Series use distinct colors and create a legend."),
            pyfa.ui.select("chart_kind", "Chart kind", options, default="scatter"),
            _chart(pyfa, selected, chart_result),
        )

    def render(context):
        page = context.state.get("gallery_page", "basics")
        content = {"basics": basics, "datasets": datasets, "charts": charts}[page](context)
        return pyfa.ui.column(
            pyfa.ui.select("gallery_page", "Gallery page", (
                ("basics", "UI Basics"),
                ("datasets", "Data Widgets"),
                ("charts", "Chart Gallery"),
            ), default="basics"),
            content,
        )

    return pyfa.ui.window(render=render, title="Script UI Gallery", initial_size=(1100, 800))
