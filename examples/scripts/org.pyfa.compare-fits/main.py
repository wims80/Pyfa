from .helpers import cost_per_dps, fit_options


def _value(reference, parameter):
    return reference.read(parameter) if reference is not None else None


def _selected(context):
    fits = context.open_fits
    by_id = {fit.id: fit for fit in fits}
    options = fit_options(fits)
    left_default = fits[0].id if fits else None
    right_default = fits[1].id if len(fits) > 1 else left_default
    left_id = context.state.get("left_fit", left_default)
    right_id = context.state.get("right_fit", right_default)
    return fits, by_id.get(left_id), by_id.get(right_id), options, left_default, right_default


def _rows(pyfa, left, right):
    rows = []
    parameters = (
        ("Total DPS", "fit.dps.total", "DPS"),
        ("Weapon DPS", "fit.dps.weapon", "DPS"),
        ("Drone DPS", "fit.dps.drone", "DPS"),
        ("Volley", "fit.volley.total", None),
        ("EHP", "fit.ehp.total", "EHP"),
        ("Speed", "fit.mobility.speed", "m/s"),
        ("Align time", "fit.mobility.align_time", "s"),
        ("Cap stable", "fit.capacitor.stable", None),
        ("Total price", "price.total", "ISK"),
    )
    for label, parameter, unit in parameters:
        rows.append(pyfa.ui.compare(label, _value(left, parameter), _value(right, parameter), unit))
    left_price = left.value("price.total")
    right_price = right.value("price.total")
    left_dps = left.value("fit.dps.total")
    right_dps = right.value("fit.dps.total")
    rows.append(pyfa.ui.compare("Cost per DPS", cost_per_dps(left_price, left_dps),
                                cost_per_dps(right_price, right_dps), "ISK/DPS"))

    left_ship = left.children("ship")[0]
    right_ship = right.children("ship")[0]
    rows.append(pyfa.ui.compare("Base mass", left_ship.read("entity.attribute.base.display.mass"),
                                right_ship.read("entity.attribute.base.display.mass"), "kg"))
    rows.append(pyfa.ui.compare("Modified mass", left_ship.read("entity.attribute.modified.display.mass"),
                                right_ship.read("entity.attribute.modified.display.mass"), "kg"))
    return rows


def run(pyfa):
    def additions(context):
        fits, left, right, options, left_default, right_default = _selected(context)
        if not fits:
            return pyfa.ui.text("Open at least two fits to compare them.")
        controls = pyfa.ui.row(
            pyfa.ui.select("left_fit", "Left fit", options, left_default),
            pyfa.ui.select("right_fit", "Right fit", options, right_default),
        )
        if len(fits) == 1:
            return pyfa.ui.column(controls, pyfa.ui.text("Open another fit for a useful comparison."))
        if left is None or right is None:
            return pyfa.ui.column(controls, pyfa.ui.text("A selected fit was closed; choose another open fit."))
        context.ensure_prices((left, right))
        return pyfa.ui.column(controls, pyfa.ui.group("Comparison", *_rows(pyfa, left, right)))

    def compact(context):
        active = context.active_fit
        if active is None:
            return pyfa.ui.text("No active fit")
        context.ensure_prices((active,))
        dps = active.read("fit.dps.total")
        price = active.read("price.total")
        return pyfa.ui.column(
            pyfa.ui.stat("Total DPS", dps, "DPS", icon="turret"),
            pyfa.ui.stat("Total price", price, "ISK", icon="totalPrice"),
            pyfa.ui.stat("Cost / DPS", cost_per_dps(price.value, dps.value), "ISK/DPS"),
        )

    def render(context):
        return pyfa.ui.column(
            pyfa.ui.group("Fit comparison", additions(context)),
            pyfa.ui.group("Active-fit efficiency", compact(context)),
        )

    return pyfa.ui.window(render=render, title="Fit Comparison", initial_size=(900, 720))
