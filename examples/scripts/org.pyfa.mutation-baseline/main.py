def run(pyfa):
    field = pyfa.data.field
    module_query = (
        pyfa.data.query("item")
        .where(field("item.published").eq(True))
        .where(field("item.is_module").eq(True))
        .where(field("item.mutaplasmid_count").gt(0))
        .select("identity.name", "item.group", "item.variation_parent_id")
        .order_by("identity.name")
        .limit(1000)
    )

    result_columns = (
        pyfa.data.column("candidate", "Candidate module", "string"),
        pyfa.data.column("mutaplasmid", "Mutaplasmid", "string"),
        pyfa.data.column("criterion", "Target", "string"),
        pyfa.data.column("baseline_value", "Baseline value", "any"),
        pyfa.data.column("candidate_value", "Candidate base value", "any"),
        pyfa.data.column("successful_mean", "Average successful roll", "any"),
        pyfa.data.column("success_probability", "Success chance", "number", "%"),
        pyfa.data.column("probability_ci", "95% confidence interval", "string"),
        pyfa.data.column("average_rolls", "Average rolls", "number"),
        pyfa.data.column("rolls_ci", "Average-roll 95% interval", "string"),
        pyfa.data.column("module_price", "Module unit price", "number", "ISK"),
        pyfa.data.column("mutaplasmid_price", "Mutaplasmid unit price", "number", "ISK"),
        pyfa.data.column("expected_module_cost", "Expected module cost", "number", "ISK"),
        pyfa.data.column("expected_mutaplasmid_cost", "Expected mutaplasmid cost", "number", "ISK"),
        pyfa.data.column("expected_total", "Expected total cost", "number", "ISK"),
        pyfa.data.column("baseline_price", "Baseline market price", "number", "ISK"),
        pyfa.data.column("difference", "Cost vs baseline", "number", "ISK"),
        pyfa.data.column("ratio", "Baseline price multiple", "number"),
        pyfa.data.column("trials", "Simulated rolls", "integer"),
        pyfa.data.column("warning", "Warning", "string"),
    )

    def render(context):
        catalog = context.execute(module_query)
        if catalog.status == "error":
            return pyfa.ui.text("Unable to load mutable modules: {}".format(catalog.error))
        if catalog.status != "ready":
            return pyfa.ui.column(
                pyfa.ui.progress(catalog, "Loading mutable module catalog"),
                pyfa.ui.text("The calculator uses catalog data only; no fitting is read or modified."),
            )

        baseline_options = tuple((row.reference.id, row.reference.name) for row in catalog.rows)
        baseline_id = context.state.get("baseline", baseline_options[0][0] if baseline_options else None)
        if baseline_id not in dict(baseline_options):
            baseline_id = baseline_options[0][0] if baseline_options else None
        controls = [
            pyfa.ui.text(
                "Choose a baseline, candidates from its exact variation family, the mutaplasmids to use, "
                "and one or more mutation targets. This calculator never reads a fit."
            ),
            pyfa.ui.search_select("baseline", "Baseline module", baseline_options,
                                  default=baseline_id, placeholder="Search mutable modules…"),
        ]
        if baseline_id is None:
            return pyfa.ui.column(*controls, pyfa.ui.text("No mutable modules are available."))

        baseline = pyfa.data.item(baseline_id)
        family = tuple(item for item in baseline.children("variations")
                       if item.id != baseline_id and item.value("item.mutaplasmid_count", 0) > 0)
        candidate_options = tuple(sorted(((item.id, item.name) for item in family), key=lambda item: item[1]))
        candidate_key = "candidates:{}".format(baseline_id)
        candidate_default = tuple(value for value, _label in candidate_options)
        candidates = tuple(value for value in context.state.get(candidate_key, candidate_default)
                           if value in dict(candidate_options))
        candidate_control = pyfa.ui.multi_select(
            candidate_key, "Candidate modules", candidate_options,
            default=candidate_default, searchable=True,
        )

        candidate_refs = tuple(pyfa.data.item(type_id) for type_id in candidates)
        mutaplasmid_map = {}
        for candidate in candidate_refs:
            for mutaplasmid in candidate.children("mutaplasmids"):
                mutaplasmid_map[mutaplasmid.id] = mutaplasmid
        mutaplasmid_options = tuple(sorted(
            ((item.id, item.name) for item in mutaplasmid_map.values()), key=lambda item: item[1]))
        mutaplasmid_key = "mutaplasmids:{}".format(baseline_id)
        mutaplasmid_default = tuple(value for value, _label in mutaplasmid_options)
        mutaplasmids = tuple(value for value in context.state.get(mutaplasmid_key, mutaplasmid_default)
                              if value in mutaplasmid_map)
        mutaplasmid_control = pyfa.ui.multi_select(
            mutaplasmid_key, "Mutaplasmids", mutaplasmid_options,
            default=mutaplasmid_default, searchable=True,
        )

        attribute_map = {}
        for mutaplasmid_id in mutaplasmids:
            for attribute in mutaplasmid_map[mutaplasmid_id].children("attributes"):
                attribute_map[attribute.name] = attribute
        attribute_labels = {}
        for parameter in baseline.parameters():
            prefix = "item.attribute.raw."
            if parameter.id.startswith(prefix):
                attribute_labels[parameter.id[len(prefix):]] = parameter.label
        attribute_options = tuple(sorted(
            ((name, "{}{}".format(label, " (mutable)" if name in attribute_map else " (fixed)"))
             for name, label in attribute_labels.items()), key=lambda item: item[1]))
        attribute_key = "attributes:{}".format(baseline_id)
        attribute_default = tuple(value for value, _label in attribute_options if value in attribute_map)
        attributes = tuple(value for value in context.state.get(attribute_key, attribute_default)
                           if value in attribute_labels)
        mode = context.state.get("comparison_mode", "independent")

        def calculate(action_context):
            signature = repr((
                baseline_id,
                action_context.state.get(candidate_key, candidate_default),
                action_context.state.get(mutaplasmid_key, mutaplasmid_default),
                action_context.state.get(attribute_key, attribute_default),
                action_context.state.get("comparison_mode", "independent"),
            ))
            action_context.state.set("calculation_signature", signature)
            action_context.refresh()

        controls.extend((
            pyfa.ui.row(
                candidate_control,
                mutaplasmid_control,
                pyfa.ui.multi_select(attribute_key, "Mutation targets", attribute_options,
                                     default=attribute_default, searchable=True),
            ),
            pyfa.ui.select("comparison_mode", "Target mode", (
                ("independent", "Each selected attribute independently"),
                ("joint", "All selected attributes in the same roll"),
            ), default="independent"),
            pyfa.ui.button("Calculate", calculate),
        ))

        current_signature = repr((baseline_id, candidates, mutaplasmids, attributes, mode))
        if context.state.get("calculation_signature") != current_signature:
            return pyfa.ui.column(*controls, pyfa.ui.text("Choose the inputs, then click Calculate."))
        if not candidates or not mutaplasmids or not attributes:
            return pyfa.ui.column(*controls, pyfa.ui.text(
                "Select at least one candidate, mutaplasmid, and mutation target."))

        analysis = context.execute(pyfa.data.mutation_analysis(
            "abyssal-baseline", baseline, candidate_refs,
            tuple(mutaplasmid_map[type_id] for type_id in mutaplasmids), attributes,
            mode=mode, min_trials=1_000_000, max_trials=5_000_000,
            relative_ci=0.005, seed=0,
        ))
        price_ids = (baseline_id,) + candidates + mutaplasmids
        prices = context.execute(
            pyfa.data.query("item")
            .where(field("identity.id").one_of(price_ids))
            .select("identity.id", "price.market")
            .limit(len(price_ids))
        )
        output = list(controls)
        if analysis.status == "loading":
            output.append(pyfa.ui.progress(analysis, "Simulating mutations"))
        if prices.status == "loading":
            output.append(pyfa.ui.progress(prices, "Loading market prices"))
        if analysis.status == "error":
            output.append(pyfa.ui.text("Mutation analysis failed: {}".format(analysis.error)))
            return pyfa.ui.column(*output)
        if prices.status == "error":
            output.append(pyfa.ui.text(
                "Price lookup failed; statistical results remain available: {}".format(prices.error)))
        if not analysis.rows:
            return pyfa.ui.column(*output)

        price_by_id = {row.value("identity.id"): row.value("price.market") for row in prices.rows}
        baseline_price = price_by_id.get(baseline_id)
        table_rows = []
        warnings = list(analysis.warnings) + list(prices.warnings)
        if prices.status == "error":
            warnings.append("Market prices unavailable: {}".format(prices.error))
        for row in analysis.rows:
            probability = row.value("success_probability")
            average_rolls = row.value("average_rolls")
            candidate_id = row.value("candidate_type_id")
            mutaplasmid_id = row.value("mutaplasmid_type_id")
            module_price = price_by_id.get(candidate_id)
            mutaplasmid_price = price_by_id.get(mutaplasmid_id)
            expected_module = (average_rolls * module_price
                               if average_rolls is not None and module_price is not None else None)
            expected_mutaplasmid = (average_rolls * mutaplasmid_price
                                    if average_rolls is not None and mutaplasmid_price is not None else None)
            total = (expected_module + expected_mutaplasmid
                     if expected_module is not None and expected_mutaplasmid is not None else None)
            difference = (total - baseline_price
                          if total is not None and baseline_price is not None else None)
            ratio = (total / baseline_price
                     if total is not None and baseline_price not in (None, 0) else None)
            probability_ci = "{:.3%} – {:.3%}".format(
                row.value("probability_ci_low"), row.value("probability_ci_high"))
            rolls_ci = ("{:.3g} – {:.3g}".format(row.value("rolls_ci_low"), row.value("rolls_ci_high"))
                        if row.value("rolls_ci_low") is not None else "—")
            table_rows.append(pyfa.data.row({
                "candidate": row.value("candidate_name"),
                "mutaplasmid": row.value("mutaplasmid_name"),
                "criterion": row.value("criterion"),
                "baseline_value": row.value("baseline_value"),
                "candidate_value": row.value("candidate_value"),
                "successful_mean": row.value("successful_mean"),
                "success_probability": probability * 100 if probability is not None else None,
                "probability_ci": probability_ci,
                "average_rolls": average_rolls,
                "rolls_ci": rolls_ci,
                "module_price": module_price,
                "mutaplasmid_price": mutaplasmid_price,
                "expected_module_cost": expected_module,
                "expected_mutaplasmid_cost": expected_mutaplasmid,
                "expected_total": total,
                "baseline_price": baseline_price,
                "difference": difference,
                "ratio": ratio,
                "trials": row.value("trials"),
                "warning": row.value("warning"),
            }, reference=row.reference))
        result = pyfa.data.dataset(result_columns, table_rows, warnings=warnings)
        output.extend((
            pyfa.ui.text(
                "Cost assumes every attempt consumes one candidate module and one mutaplasmid; failed rolls "
                "have no resale value. Confidence intervals are Wilson 95% intervals from deterministic, "
                "adaptive Monte Carlo simulation."
            ),
            pyfa.ui.data_table(result, columns=(
                "candidate", "mutaplasmid", "criterion", "baseline_value", "candidate_value",
                "successful_mean", "success_probability", "probability_ci", "average_rolls", "rolls_ci",
                "module_price", "mutaplasmid_price", "expected_module_cost",
                "expected_mutaplasmid_cost", "expected_total", "baseline_price", "difference", "ratio",
                "trials", "warning",
            ), open_details=True, column_visibility_key="abyssal-result-columns"),
        ))
        return pyfa.ui.column(*output)

    return pyfa.ui.window(render=render, title="Abyssal Baseline Calculator",
                          initial_size=(1500, 900))
