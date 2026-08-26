def run(pyfa):
    field = pyfa.data.field
    mwd_query = (
        pyfa.data.query("item")
        .where(field("item.group_id").eq(46))
        .where(field("identity.name").contains("500MN"))
        .derive(
            "cap_per_second",
            field("item.attribute.display.capacitorNeed")
            / field("item.attribute.display.duration"),
            label="Capacitor use",
            unit="GJ/s",
        )
        .select(
            "identity.name", "item.meta_group", "item.meta_level",
            "item.attribute.display.capacitorNeed",
            "item.attribute.display.duration", "cap_per_second",
        )
        .order_by("cap_per_second")
        .limit(100)
    )
    market_tree_query = (
        pyfa.data.query("market_group")
        .traverse("children", "market_group")
        .select("identity.name", "taxonomy.parent_id")
        .order_by("identity.name")
        .limit(250)
    )

    def catalog(context):
        mwd_result = context.execute(mwd_query)
        tree_result = context.execute(market_tree_query)
        return pyfa.ui.column(
            pyfa.ui.text(
                "A catalog query filters entities and derives GJ/s from display-unit attributes. "
                "Double-click a table row to open its item details."
            ),
            pyfa.ui.progress(mwd_result, "MWD catalog query"),
            pyfa.ui.chart(
                "hbar",
                mwd_result,
                x="identity.name",
                y="cap_per_second",
                series="item.meta_group",
                label="identity.name",
                tooltip=("item.meta_level", "item.attribute.display.capacitorNeed",
                         "item.attribute.display.duration"),
                x_axis=pyfa.ui.axis("Microwarpdrive"),
                y_axis=pyfa.ui.axis("Capacitor use", "GJ/s", minimum=0),
                title="500MN MWD activation cost",
                selection_key="selected_mwd",
                open_details=True,
            ),
            pyfa.ui.data_table(
                mwd_result,
                columns=("identity.name", "item.meta_group", "item.meta_level", "cap_per_second"),
                selection_key="selected_mwd",
                open_details=True,
            ),
            pyfa.ui.group(
                "Relationship traversal: market-group children",
                pyfa.ui.tree(
                    tree_result,
                    label="identity.name",
                    parent="taxonomy.parent_id",
                    selection_key="selected_market_group",
                ),
            ),
        )

    def active_fit(context):
        fit = context.active_fit
        if fit is None:
            return pyfa.ui.text("Open a fit to explore its calculated fields and fitted modules.")

        cpu_used = fit.read("fit.fitting.cpu.used")
        cpu_total = fit.value("fit.fitting.cpu.total", 1)
        module_columns = (
            pyfa.data.column("name", "Module", "string"),
            pyfa.data.column("group", "Group", "string"),
            pyfa.data.column("state", "State", "string"),
            pyfa.data.column("slot", "Slot", "string"),
            pyfa.data.column("cpu", "Modified CPU", "number", "tf"),
        )
        module_rows = []
        for module in fit.children("modules"):
            module_rows.append(pyfa.data.row({
                "name": module.name,
                "group": module.value("item.group", "—"),
                "state": module.value("entity.state", "—"),
                "slot": module.value("entity.slot", "—"),
                "cpu": module.read("entity.attribute.modified.display.cpu"),
            }, reference=module))
        modules = pyfa.data.dataset(module_columns, module_rows)

        return pyfa.ui.column(
            pyfa.ui.text("Active-fit references expose computed fields and relationship collections."),
            pyfa.ui.group(
                fit.name,
                pyfa.ui.row(
                    pyfa.ui.stat("DPS", fit.read("fit.dps.total"), icon="turret"),
                    pyfa.ui.stat("EHP", fit.read("fit.ehp.total")),
                    pyfa.ui.stat("Speed", fit.read("fit.mobility.speed"), icon="maxVelocity"),
                ),
                pyfa.ui.gauge("CPU used", cpu_used, 0, max(1, cpu_total), "tf"),
                pyfa.ui.stat("Capacitor capacity", fit.read("fit.capacitor.capacity"),
                             icon="capacitorInfo"),
            ),
            pyfa.ui.data_table(
                modules,
                columns=("name", "group", "state", "slot", "cpu"),
                selection_key="selected_module",
            ),
        )

    def render(context):
        page = context.state.get("tour_page", "catalog")
        content = catalog(context) if page == "catalog" else active_fit(context)
        return pyfa.ui.column(
            pyfa.ui.select("tour_page", "Tour page", (
                ("catalog", "Catalog queries"),
                ("active_fit", "Active fitting"),
            ), default="catalog"),
            content,
        )

    return pyfa.ui.window(render=render, title="Script API Tour", initial_size=(1150, 800))
