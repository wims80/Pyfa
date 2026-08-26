SCRIPT_METADATA = {
    "id": "org.pyfa.500mn-mwd",
    "name": "Machariel 500MN Capacitor Comparison",
    "version": "3.0.1",
    "description": "Simulates Machariel AC Muta with every published 500MN Microwarpdrive.",
    "author": "Pyfa example",
}


FIT_NAME = "Machariel AC Muta"
BASELINE_MWD = 12084  # 500MN Microwarpdrive II
INACTIVE_MODULE = 5955  # 100MN Monopropellant Enduring Afterburner


def run(pyfa):
    field = pyfa.data.field
    candidates = (
        pyfa.data.query("item")
        .where(field("item.group_id").eq(46))
        .where(field("identity.name").contains("500MN"))
        .select("identity.name", "item.meta_group")
        .order_by("identity.name")
    )
    columns = (
        pyfa.data.column("identity.name", "Microwarpdrive", "string"),
        pyfa.data.column("item.meta_group", "Meta group", "string"),
        pyfa.data.column("baseline", "Current module", "boolean"),
        pyfa.data.column("outcome", "Capacitor lasts", "string"),
        pyfa.data.column("stable", "Cap stable", "boolean"),
        pyfa.data.column("time_to_empty", "Time to empty", "number", "s"),
        pyfa.data.column("stable_level", "Stable level", "number", "%"),
        pyfa.data.column("capacity", "Capacitor capacity", "number", "GJ",
                         "Capacity after the MWD's capacitor-capacity penalty."),
        pyfa.data.column("cap_use", "Capacitor use", "number", "GJ/s"),
        pyfa.data.column("cap_recharge", "Peak recharge", "number", "GJ/s"),
        pyfa.data.column("cap_delta", "Capacitor delta", "number", "GJ/s"),
    )

    def configure(draft, variant):
        candidate = variant["mwd"].reference
        draft.modules.one(type_id=BASELINE_MWD).replace(candidate)
        for module in draft.modules:
            if module.type_id == INACTIVE_MODULE or module.group == "Capacitor Booster":
                module.set_state("online", clamp=True)
            else:
                module.set_max_state(overheat=False)

    def collect(snapshot, variant):
        candidate = variant["mwd"].reference
        stable = bool(snapshot.value("fit.capacitor.stable"))
        cap_state = float(snapshot.value("fit.capacitor.state", 0))
        if stable:
            outcome = "Stable at {:.1f}%".format(cap_state)
            time_to_empty = None
            stable_level = cap_state
        else:
            minutes = int(cap_state // 60)
            outcome = "{}m {:.1f}s".format(minutes, cap_state - minutes * 60)
            time_to_empty = cap_state
            stable_level = None
        return {
            "identity.name": candidate.name,
            "item.meta_group": candidate.read("item.meta_group"),
            "baseline": candidate.id == BASELINE_MWD,
            "outcome": outcome,
            "stable": stable,
            "time_to_empty": time_to_empty,
            "stable_level": stable_level,
            "capacity": snapshot.read("fit.capacitor.capacity"),
            "cap_use": snapshot.read("fit.capacitor.used"),
            "cap_recharge": snapshot.read("fit.capacitor.recharge"),
            "cap_delta": snapshot.read("fit.capacitor.delta"),
        }

    experiment = (
        pyfa.data.experiment(
            id="machariel-500mn-capacitor",
            fit=FIT_NAME,
            variants=pyfa.data.sweep("mwd", candidates),
            columns=columns,
            configure=configure,
            collect=collect,
            inputs={
                "baseline_mwd": BASELINE_MWD,
                "inactive_module": INACTIVE_MODULE,
                "inactive_groups": ("Capacitor Booster",),
            },
            max_variants=100,
        )
        .order_by("stable", descending=True)
        .order_by("time_to_empty", descending=True)
        .order_by("identity.name")
    )

    def render(context):
        result = context.execute(experiment)
        summary = pyfa.ui.progress(result, "Calculating capacitor scenarios")
        coverage = pyfa.ui.text("Waiting for the complete 500MN MWD catalog…")
        if result.status == "error":
            summary = pyfa.ui.text("Unable to calculate scenarios: {}".format(result.error))
        elif result.status == "ready":
            unstable_count = sum(row.value("time_to_empty") is not None for row in result.rows)
            stable_count = sum(bool(row.value("stable")) for row in result.rows)
            coverage = pyfa.ui.text(
                "Calculated {} MWD variants: {} duration bars and {} capacitor-stable variants.".format(
                    len(result.rows), unstable_count, stable_count))
            baseline = next((row for row in result.rows if row.value("baseline")), None)
            best = next((row for row in result.rows if row.read("outcome").status == "ready"), None)
            if baseline is not None and best is not None:
                summary = pyfa.ui.group(
                    "Summary",
                    pyfa.ui.stat("Current: {}".format(baseline.value("identity.name")),
                                 baseline.read("outcome"), icon="capacitorInfo"),
                    pyfa.ui.stat("Best: {}".format(best.value("identity.name")),
                                 best.read("outcome"), icon="capacitorInfo"),
                )
        chart = pyfa.ui.chart(
            "hbar",
            result,
            x="identity.name",
            y="time_to_empty",
            series="identity.name",
            label="identity.name",
            tooltip=("item.meta_group", "outcome", "capacity", "cap_use", "cap_delta"),
            x_axis=pyfa.ui.axis(label="Microwarpdrive (each color has a matching legend entry)"),
            y_axis=pyfa.ui.axis(label="Time to empty", unit="s"),
            title="Machariel AC Muta: capacitor endurance by 500MN MWD",
            selection_key="selected_mwd",
            open_details=True,
        )
        table = pyfa.ui.data_table(
            result,
            columns=("identity.name", "item.meta_group", "baseline", "outcome", "capacity",
                     "cap_use", "cap_recharge", "cap_delta"),
            selection_key="selected_mwd",
            open_details=True,
        )
        return pyfa.ui.column(
            pyfa.ui.text(
                "All modules are run at their maximum non-overheated state except the 100MN afterburner and "
                "capacitor boosters, which remain online but inactive. The saved fit is never modified."
            ),
            pyfa.ui.text(
                "Longer bars are better. Every MWD has its own color and legend entry. Capacitor capacity includes "
                "each MWD's capacity penalty. Stable variants appear in the table rather than the duration graph."
            ),
            coverage,
            summary,
            chart,
            table,
        )

    return pyfa.ui.window(render=render, title="Machariel MWD Cap Life", initial_size=(1200, 800))
