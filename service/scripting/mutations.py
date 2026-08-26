from dataclasses import dataclass
import hashlib
import math

import numpy

from service.scripting.models import ParameterValue, QueryColumn, QueryResult, QueryRow


MUTATION_TRIALS_MIN = 1_000
MUTATION_TRIALS_MAX = 5_000_000
MUTATION_BATCH_SIZE = 250_000
CAPABILITIES = frozenset(("data.mutation_analysis", "data.mutaplasmids"))


@dataclass(frozen=True)
class MutationAnalysis:
    script_id: str
    script_version: str
    id: str
    baseline_id: int
    candidate_ids: tuple
    mutaplasmid_ids: tuple
    attributes: tuple
    mode: str
    min_trials: int
    max_trials: int
    relative_ci: float
    seed: int

    def cache_key(self):
        return (
            "mutation-analysis", self.script_id, self.script_version, self.id,
            self.baseline_id, self.candidate_ids, self.mutaplasmid_ids,
            self.attributes, self.mode, self.min_trials, self.max_trials,
            self.relative_ci, self.seed,
        )


_COLUMNS = (
    QueryColumn("candidate_type_id", "Candidate type ID", "integer"),
    QueryColumn("candidate_name", "Candidate", "string"),
    QueryColumn("mutaplasmid_type_id", "Mutaplasmid type ID", "integer"),
    QueryColumn("mutaplasmid_name", "Mutaplasmid", "string"),
    QueryColumn("criterion", "Criterion", "string"),
    QueryColumn("baseline_value", "Baseline value", "any"),
    QueryColumn("candidate_value", "Candidate base value", "any"),
    QueryColumn("successful_mean", "Average successful value", "any"),
    QueryColumn("attribute_unit", "Unit", "string"),
    QueryColumn("success_probability", "Success probability", "number"),
    QueryColumn("probability_ci_low", "Probability CI low", "number"),
    QueryColumn("probability_ci_high", "Probability CI high", "number"),
    QueryColumn("average_rolls", "Average rolls", "number"),
    QueryColumn("rolls_ci_low", "Rolls CI low", "number"),
    QueryColumn("rolls_ci_high", "Rolls CI high", "number"),
    QueryColumn("trials", "Trials", "integer"),
    QueryColumn("successes", "Successful rolls", "integer"),
    QueryColumn("warning", "Warning", "string"),
)


def _display(value, attribute):
    if value is None:
        return None
    unit = getattr(attribute, "unit", None)
    translations = getattr(unit, "translations", {}) if unit is not None else {}
    converter = translations.get(getattr(unit, "name", None), (None,))[0]
    return converter(value) if callable(converter) else value


def _unit(attribute):
    unit = getattr(attribute, "unit", None)
    return getattr(unit, "displayName", None) or getattr(unit, "name", None)


def _probability(low, high, target, high_is_good):
    if low == high:
        return float(low >= target if high_is_good else low <= target)
    if high_is_good:
        return min(1.0, max(0.0, (high - target) / (high - low)))
    return min(1.0, max(0.0, (target - low) / (high - low)))


def _wilson(successes, trials):
    if trials <= 0:
        return None, None
    z = 1.959963984540054
    estimate = successes / trials
    denominator = 1 + z * z / trials
    centre = (estimate + z * z / (2 * trials)) / denominator
    half = z * math.sqrt(estimate * (1 - estimate) / trials + z * z / (4 * trials * trials)) / denominator
    return max(0.0, centre - half), min(1.0, centre + half)


def _precise_enough(successes, trials, relative_ci):
    if trials <= 0 or successes in (0, trials):
        return False
    low, high = _wilson(successes, trials)
    estimate = successes / trials
    return (high - low) / 2 / estimate <= relative_ci


def _seed(operation, candidate_id, mutaplasmid_id):
    material = "{}:{}:{}:{}".format(operation.seed, operation.id, candidate_id, mutaplasmid_id)
    return int.from_bytes(hashlib.sha256(material.encode("utf-8")).digest()[:8], "big")


def _cell(value, unit=None):
    return ParameterValue(value, unit=unit)


def _row(reference, values):
    return QueryRow(reference, tuple((column.id, _cell(values.get(column.id), column.unit)) for column in _COLUMNS))


def _format_summary(names, values, units):
    parts = []
    for name, value, unit in zip(names, values, units):
        text = "—" if value is None else "{:.6g}".format(value)
        parts.append("{} {} {}".format(name, text, unit or "").rstrip())
    return "; ".join(parts)


def _simulate(operation, candidate, mutaplasmid, definitions, cancel):
    names = tuple(item[0] for item in definitions)
    lows = numpy.asarray([item[1] for item in definitions], dtype=float)
    highs = numpy.asarray([item[2] for item in definitions], dtype=float)
    targets = numpy.asarray([item[3] for item in definitions], dtype=float)
    directions = numpy.asarray([item[4] for item in definitions], dtype=bool)
    exact = numpy.asarray([_probability(low, high, target, direction)
                           for low, high, target, direction in zip(lows, highs, targets, directions)])
    rng = numpy.random.default_rng(_seed(operation, candidate.ID, mutaplasmid.ID))
    trials = 0
    independent_successes = numpy.zeros(len(definitions), dtype=numpy.int64)
    independent_sums = numpy.zeros(len(definitions), dtype=float)
    joint_successes = 0
    joint_sums = numpy.zeros(len(definitions), dtype=float)

    while trials < operation.max_trials:
        if cancel is not None and cancel.is_set():
            raise RuntimeError("mutation analysis cancelled")
        amount = min(MUTATION_BATCH_SIZE, operation.max_trials - trials)
        rolls = lows + rng.random((amount, len(definitions))) * (highs - lows)
        matches = numpy.where(directions, rolls >= targets, rolls <= targets)
        independent_successes += matches.sum(axis=0)
        independent_sums += numpy.where(matches, rolls, 0).sum(axis=0)
        joint_mask = matches.all(axis=1)
        joint_successes += int(joint_mask.sum())
        if joint_mask.any():
            joint_sums += rolls[joint_mask].sum(axis=0)
        trials += amount
        if trials < operation.min_trials:
            continue
        if operation.mode == "independent":
            done = all(probability in (0.0, 1.0) or
                       _precise_enough(int(success), trials, operation.relative_ci)
                       for probability, success in zip(exact, independent_successes))
        else:
            joint_exact = float(numpy.prod(exact))
            done = joint_exact in (0.0, 1.0) or _precise_enough(
                joint_successes, trials, operation.relative_ci)
        if done:
            break
    return (names, lows, highs, targets, directions, exact, trials,
            independent_successes, independent_sums, joint_successes, joint_sums)


def _statistics(successes, trials, exact_probability, relative_ci, max_trials):
    if exact_probability == 0.0:
        return 0.0, 0.0, 0.0, None, None, None, None
    if exact_probability == 1.0:
        return 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, None
    probability = successes / trials
    low, high = _wilson(successes, trials)
    warning = None
    if trials >= max_trials and not _precise_enough(successes, trials, relative_ci):
        warning = "maximum trials reached before requested confidence precision"
    average = 1 / probability if probability else None
    rolls_low = 1 / high if high else None
    rolls_high = 1 / low if low else None
    return probability, low, high, average, rolls_low, rolls_high, warning


def execute_mutation_analysis(api, operation, progress=None, cancel=None):
    try:
        import eos.db
        baseline = eos.db.getItem(operation.baseline_id)
        if baseline is None:
            raise ValueError("baseline item was not found")
        candidates = [eos.db.getItem(type_id) for type_id in operation.candidate_ids]
        mutaplasmids = [eos.db.getMutaplasmid(type_id) for type_id in operation.mutaplasmid_ids]
        if any(item is None for item in candidates):
            raise ValueError("one or more candidate items were not found")
        if any(item is None for item in mutaplasmids):
            raise ValueError("one or more mutaplasmids were not found")
        pairs = [(candidate, mutaplasmid) for candidate in candidates for mutaplasmid in mutaplasmids
                 if any(value.ID == mutaplasmid.ID for value in candidate.mutaplasmids)]
        rows = []
        warnings = []
        total = len(pairs)
        for pair_index, (candidate, mutaplasmid) in enumerate(pairs):
            if cancel is not None and cancel.is_set():
                return QueryResult("error", error="mutation analysis cancelled",
                                   completed_count=pair_index, total_count=total)
            ranges = {item.name: item for item in mutaplasmid.attributes}
            definitions = []
            for name in operation.attributes:
                dynamic = ranges.get(name)
                baseline_attribute = baseline.attributes.get(name)
                candidate_attribute = candidate.attributes.get(name)
                if baseline_attribute is None or candidate_attribute is None:
                    continue
                minimum = dynamic.min if dynamic is not None else 1.0
                maximum = dynamic.max if dynamic is not None else 1.0
                endpoint_a = candidate_attribute.value * minimum
                endpoint_b = candidate_attribute.value * maximum
                definitions.append((name, min(endpoint_a, endpoint_b), max(endpoint_a, endpoint_b),
                                    baseline_attribute.value,
                                    bool(getattr(dynamic, "highIsGood", baseline_attribute.highIsGood)),
                                    baseline_attribute, candidate_attribute))
            if not definitions:
                warnings.append("{} + {} has none of the selected attributes".format(
                    candidate.name, mutaplasmid.item.name))
                continue
            if operation.mode == "joint" and len(definitions) != len(operation.attributes):
                warnings.append("{} + {} does not contain every selected joint attribute".format(
                    candidate.name, mutaplasmid.item.name))
                continue
            simulation = _simulate(operation, candidate, mutaplasmid,
                                   tuple(item[:5] for item in definitions), cancel)
            (names, _lows, _highs, _targets, _directions, exact, trials,
             independent_successes, independent_sums, joint_successes, joint_sums) = simulation
            reference = api._wrap(candidate, "item")
            common = {
                "candidate_type_id": candidate.ID,
                "candidate_name": candidate.name,
                "mutaplasmid_type_id": mutaplasmid.ID,
                "mutaplasmid_name": mutaplasmid.item.name,
                "trials": trials,
            }
            baseline_values = [_display(item[5].value, item[5]) for item in definitions]
            candidate_values = [_display(item[6].value, item[6]) for item in definitions]
            units = [_unit(item[5]) or _unit(item[6]) for item in definitions]
            if operation.mode == "independent":
                for index, name in enumerate(names):
                    successes = int(independent_successes[index])
                    probability, ci_low, ci_high, average, rolls_low, rolls_high, warning = _statistics(
                        successes, trials, float(exact[index]), operation.relative_ci, operation.max_trials)
                    mean_raw = independent_sums[index] / successes if successes else None
                    values = dict(common, criterion=name,
                                  baseline_value=baseline_values[index],
                                  candidate_value=candidate_values[index],
                                  successful_mean=_display(mean_raw, definitions[index][6]),
                                  attribute_unit=units[index], success_probability=probability,
                                  probability_ci_low=ci_low, probability_ci_high=ci_high,
                                  average_rolls=average, rolls_ci_low=rolls_low,
                                  rolls_ci_high=rolls_high, successes=successes, warning=warning)
                    rows.append(_row(reference, values))
            else:
                exact_joint = float(numpy.prod(exact))
                probability, ci_low, ci_high, average, rolls_low, rolls_high, warning = _statistics(
                    joint_successes, trials, exact_joint, operation.relative_ci, operation.max_trials)
                means = [(_display(joint_sums[index] / joint_successes, definitions[index][6])
                          if joint_successes else None) for index in range(len(definitions))]
                values = dict(common, criterion="Joint: {}".format(", ".join(names)),
                              baseline_value=_format_summary(names, baseline_values, units),
                              candidate_value=_format_summary(names, candidate_values, units),
                              successful_mean=_format_summary(names, means, units),
                              attribute_unit=None, success_probability=probability,
                              probability_ci_low=ci_low, probability_ci_high=ci_high,
                              average_rolls=average, rolls_ci_low=rolls_low,
                              rolls_ci_high=rolls_high, successes=joint_successes, warning=warning)
                rows.append(_row(reference, values))
            completed = pair_index + 1
            if progress is not None and (completed == total or completed % 2 == 0):
                progress(QueryResult("loading", _COLUMNS, tuple(rows), total,
                                     warnings=tuple(warnings), completed_count=completed))
        return QueryResult("ready", _COLUMNS, tuple(rows), len(rows),
                           warnings=tuple(warnings), completed_count=len(rows))
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception as ex:
        return QueryResult("error", error=str(ex))
