from collections import OrderedDict
from enum import Enum

from eos.const import FittingModuleState, FittingSlot
from service.scripting.models import (
    EntityInfo, FieldInfo, ParameterInfo, ParameterValue, QueryColumn, QueryResult, QueryRow,
)
from service.scripting.query import Field, Query, aggregate_value
from service.scripting.experiments import (
    CAPABILITIES as EXPERIMENT_CAPABILITIES, DATASET_LIMIT_MAX, EXPERIMENT_LIMIT_DEFAULT, EXPERIMENT_LIMIT_MAX,
    DatasetRowSpec, Experiment, ProductSweep, Sweep, execute_experiment,
)
from service.scripting.mutations import (
    CAPABILITIES as MUTATION_CAPABILITIES, MUTATION_TRIALS_MAX, MUTATION_TRIALS_MIN,
    MutationAnalysis, execute_mutation_analysis,
)


CAPABILITIES = EXPERIMENT_CAPABILITIES | MUTATION_CAPABILITIES


ENTITY_INFOS = (
    EntityInfo("item", "Catalog items", True, ("group", "category", "market_group", "meta_group", "variations", "effects", "requirements", "mutaplasmids")),
    EntityInfo("mutaplasmid", "Mutaplasmids", True, ("item", "result", "applicable_items", "attributes")),
    EntityInfo("mutation_attribute", "Mutaplasmid attribute ranges", False),
    EntityInfo("category", "Item categories", True, ("groups", "items")),
    EntityInfo("group", "Item groups", True, ("category", "items")),
    EntityInfo("market_group", "Market groups", True, ("parent", "children", "items")),
    EntityInfo("meta_group", "Meta groups", True, ("items",)),
    EntityInfo("fit", "Saved and open fits", True, ("ship", "character", "modules", "drones", "fighters", "cargo", "implants", "boosters", "mode", "damage_pattern", "target_profile", "projected_modules", "projected_drones", "projected_fighters")),
    EntityInfo("character", "Characters", True, ("skills", "implants", "fits")),
    EntityInfo("damage_pattern", "Damage patterns", True),
    EntityInfo("target_profile", "Target profiles", True),
    EntityInfo("implant_set", "Implant sets", True, ("implants",)),
    EntityInfo("ship", "Fitted ships", False, ("item",)),
    EntityInfo("module", "Fitted modules", False, ("item", "charge")),
    EntityInfo("drone", "Fitted drones", False, ("item", "charge")),
    EntityInfo("fighter", "Fitted fighters", False, ("item", "charge", "abilities")),
    EntityInfo("projected_module", "Projected modules", False, ("item", "charge")),
    EntityInfo("projected_drone", "Projected drones", False, ("item", "charge")),
    EntityInfo("projected_fighter", "Projected fighters", False, ("item", "charge", "abilities")),
    EntityInfo("cargo", "Fit cargo", False, ("item",)),
    EntityInfo("implant", "Applied implants", False, ("item",)),
    EntityInfo("booster", "Applied boosters", False, ("item",)),
    EntityInfo("skill", "Character skills", False, ("item",)),
    EntityInfo("mode", "Ship modes", False, ("item",)),
    EntityInfo("charge", "Loaded charges", False, ("item",)),
    EntityInfo("fighter_ability", "Fighter abilities", False),
    EntityInfo("effect", "Item effects", False),
)

CORE_FIELDS = (
    FieldInfo("identity.id", "ID", ("all",), "integer"),
    FieldInfo("identity.name", "Name", ("all",), "string"),
    FieldInfo("identity.kind", "Kind", ("all",), "string"),
    FieldInfo("item.type_id", "Type ID", ("item", "entity"), "integer"),
    FieldInfo("item.name", "Item name", ("item", "entity"), "string"),
    FieldInfo("item.group", "Group", ("item", "entity"), "string"),
    FieldInfo("item.group_id", "Group ID", ("item", "entity"), "integer"),
    FieldInfo("item.category", "Category", ("item", "entity"), "string"),
    FieldInfo("item.category_id", "Category ID", ("item", "entity"), "integer"),
    FieldInfo("item.market_group", "Market group", ("item", "entity"), "string"),
    FieldInfo("item.market_group_id", "Market group ID", ("item", "entity"), "integer"),
    FieldInfo("item.meta_group", "Meta group", ("item", "entity"), "string"),
    FieldInfo("item.meta_group_id", "Meta group ID", ("item", "entity"), "integer"),
    FieldInfo("item.published", "Published", ("item",), "boolean"),
    FieldInfo("item.is_module", "Is module", ("item",), "boolean"),
    FieldInfo("item.mutaplasmid_count", "Applicable mutaplasmid count", ("item",), "integer"),
    FieldInfo("item.meta_level", "Meta level", ("item",), "number"),
    FieldInfo("item.variation_parent_id", "Variation parent type ID", ("item",), "integer"),
    FieldInfo("item.race_id", "Race ID", ("item",), "integer"),
    FieldInfo("item.faction_id", "Faction ID", ("item",), "integer"),
    FieldInfo("mutaplasmid.result_type_id", "Result type ID", ("mutaplasmid",), "integer"),
    FieldInfo("mutation.minimum_multiplier", "Minimum multiplier", ("mutation_attribute",), "number"),
    FieldInfo("mutation.maximum_multiplier", "Maximum multiplier", ("mutation_attribute",), "number"),
    FieldInfo("mutation.high_is_good", "Higher is good", ("mutation_attribute",), "boolean"),
    FieldInfo("taxonomy.published", "Published", ("category", "group"), "boolean"),
    FieldInfo("taxonomy.parent_id", "Parent ID", ("market_group",), "integer"),
    FieldInfo("fit.ship_type_id", "Ship type ID", ("fit",), "integer"),
    FieldInfo("fit.notes", "Notes", ("fit",), "string", aggregatable=False),
    FieldInfo("fit.created", "Created", ("fit",), "string", aggregatable=False),
    FieldInfo("fit.modified", "Modified", ("fit",), "string", aggregatable=False),
    FieldInfo("fit.system_security", "System security", ("fit",), "integer"),
    FieldInfo("fit.pilot_security", "Pilot security", ("fit",), "number"),
    FieldInfo("entity.quantity", "Quantity", ("entity",), "integer"),
    FieldInfo("entity.state", "State", ("entity",), "string"),
    FieldInfo("entity.slot", "Slot", ("entity",), "string"),
    FieldInfo("profile.builtin", "Built in", ("damage_pattern", "target_profile"), "boolean"),
    FieldInfo("damage.em", "EM", ("damage_pattern",), "number", "%"),
    FieldInfo("damage.thermal", "Thermal", ("damage_pattern",), "number", "%"),
    FieldInfo("damage.kinetic", "Kinetic", ("damage_pattern",), "number", "%"),
    FieldInfo("damage.explosive", "Explosive", ("damage_pattern",), "number", "%"),
    FieldInfo("target.signature_radius", "Signature radius", ("target_profile",), "number", "m"),
    FieldInfo("target.velocity", "Velocity", ("target_profile",), "number", "m/s"),
    FieldInfo("target.radius", "Orbit radius", ("target_profile",), "number", "m"),
    FieldInfo("target.hp", "Hit points", ("target_profile",), "number", "HP"),
    FieldInfo("target.resonance.em", "EM resonance", ("target_profile",), "number", "%"),
    FieldInfo("target.resonance.thermal", "Thermal resonance", ("target_profile",), "number", "%"),
    FieldInfo("target.resonance.kinetic", "Kinetic resonance", ("target_profile",), "number", "%"),
    FieldInfo("target.resonance.explosive", "Explosive resonance", ("target_profile",), "number", "%"),
    FieldInfo("implant_set.size", "Implant count", ("implant_set",), "integer"),
    FieldInfo("price.market", "Market price", ("item", "entity"), "number", "ISK", asynchronous=True),
)


_FIT_PARAMETERS = OrderedDict((
    ("fit.dps.total", ("Total DPS", "DPS", lambda fit: fit.getTotalDps().total)),
    ("fit.dps.weapon", ("Weapon DPS", "DPS", lambda fit: fit.getWeaponDps().total)),
    ("fit.dps.drone", ("Drone DPS", "DPS", lambda fit: fit.getDroneDps().total)),
    ("fit.volley.total", ("Total volley", None, lambda fit: fit.getTotalVolley().total)),
    ("fit.ehp.total", ("Effective hit points", "EHP", lambda fit: sum(fit.ehp.values()))),
    ("fit.hp.total", ("Raw hit points", "HP", lambda fit: sum(fit.hp.values()))),
    ("fit.tank.total", ("Tank", "EHP/s", lambda fit: sum(fit.effectiveTank.values()))),
    ("fit.recharge.shield", ("Shield recharge", "HP/s", lambda fit: fit.calculateShieldRecharge())),
    ("fit.capacitor.stable", ("Capacitor stable", None, lambda fit: fit.capStable)),
    ("fit.capacitor.state", ("Capacitor state", None, lambda fit: fit.capState)),
    ("fit.capacitor.delta", ("Capacitor delta", "GJ/s", lambda fit: fit.capDelta)),
    ("fit.targeting.range", ("Targeting range", "m", lambda fit: fit.maxTargetRange)),
    ("fit.targeting.targets", ("Maximum targets", None, lambda fit: fit.maxTargets)),
    ("fit.targeting.scan_strength", ("Scan strength", None, lambda fit: fit.scanStrength)),
    ("fit.mobility.speed", ("Maximum speed", "m/s", lambda fit: fit.maxSpeed)),
    ("fit.mobility.align_time", ("Align time", "s", lambda fit: fit.alignTime)),
    ("fit.mobility.warp_speed", ("Warp speed", "AU/s", lambda fit: fit.warpSpeed)),
    ("fit.fitting.cpu.used", ("CPU used", "tf", lambda fit: fit.cpuUsed)),
    ("fit.fitting.powergrid.used", ("Powergrid used", "MW", lambda fit: fit.pgUsed)),
    ("fit.fitting.calibration.used", ("Calibration used", None, lambda fit: fit.calibrationUsed)),
    ("fit.mining.total", ("Mining yield", None, lambda fit: _total(fit.totalYield))),
    ("fit.outgoing_repairs.total", ("Outgoing repairs", "HP/s", lambda fit: _repair_total(fit.getRemoteReps()))),
))

_FIT_PARAMETERS.update(OrderedDict((
    ("fit.ehp.shield", ("Shield EHP", "EHP", lambda fit: fit.ehp["shield"])),
    ("fit.ehp.armor", ("Armor EHP", "EHP", lambda fit: fit.ehp["armor"])),
    ("fit.ehp.hull", ("Hull EHP", "EHP", lambda fit: fit.ehp["hull"])),
    ("fit.tank.shield", ("Shield tank", "EHP/s", lambda fit: fit.effectiveTank["shieldRepair"])),
    ("fit.tank.armor", ("Armor tank", "EHP/s", lambda fit: fit.effectiveTank["armorRepair"])),
    ("fit.tank.hull", ("Hull tank", "EHP/s", lambda fit: fit.effectiveTank["hullRepair"])),
    ("fit.capacitor.capacity", ("Capacitor capacity", "GJ", lambda fit: _ship_attr(fit, "capacitorCapacity"))),
    ("fit.capacitor.recharge", ("Capacitor recharge", "GJ/s", lambda fit: fit.capRecharge)),
    ("fit.capacitor.used", ("Capacitor use", "GJ/s", lambda fit: fit.capUsed)),
    ("fit.targeting.scan_resolution", ("Scan resolution", "mm", lambda fit: _ship_attr(fit, "scanResolution"))),
    ("fit.targeting.signature_radius", ("Signature radius", "m", lambda fit: _ship_attr(fit, "signatureRadius"))),
    ("fit.targeting.drone_control_range", ("Drone control range", "m", lambda fit: fit.extraAttributes["droneControlRange"])),
    ("fit.mobility.mass", ("Mass", "kg", lambda fit: _ship_attr(fit, "mass"))),
    ("fit.mobility.agility", ("Agility", None, lambda fit: _ship_attr(fit, "agility"))),
    ("fit.fitting.cpu.total", ("CPU total", "tf", lambda fit: _ship_attr(fit, "cpuOutput"))),
    ("fit.fitting.powergrid.total", ("Powergrid total", "MW", lambda fit: _ship_attr(fit, "powerOutput"))),
    ("fit.fitting.calibration.total", ("Calibration total", None, lambda fit: _ship_attr(fit, "upgradeCapacity"))),
    ("fit.fitting.drone_bay.used", ("Drone bay used", "m³", lambda fit: fit.droneBayUsed)),
    ("fit.fitting.drone_bay.total", ("Drone bay total", "m³", lambda fit: _ship_attr(fit, "droneCapacity"))),
    ("fit.fitting.fighter_bay.used", ("Fighter bay used", "m³", lambda fit: fit.fighterBayUsed)),
    ("fit.fitting.fighter_bay.total", ("Fighter bay total", "m³", lambda fit: _ship_attr(fit, "fighterCapacity"))),
    ("fit.fitting.cargo.used", ("Cargo used", "m³", lambda fit: fit.cargoBayUsed)),
    ("fit.fitting.cargo.total", ("Cargo total", "m³", lambda fit: _ship_attr(fit, "capacity"))),
    ("fit.fitting.drone_bandwidth.used", ("Drone bandwidth used", "Mbit/s", lambda fit: fit.droneBandwidthUsed)),
    ("fit.fitting.drone_bandwidth.total", ("Drone bandwidth total", "Mbit/s", lambda fit: _ship_attr(fit, "droneBandwidth"))),
    ("fit.fitting.turret_hardpoints.used", ("Turret hardpoints used", None, lambda fit: _hardpoints(fit, "turret"))),
    ("fit.fitting.turret_hardpoints.total", ("Turret hardpoints total", None, lambda fit: _ship_attr(fit, "turretSlotsLeft"))),
    ("fit.fitting.launcher_hardpoints.used", ("Launcher hardpoints used", None, lambda fit: _hardpoints(fit, "launcher"))),
    ("fit.fitting.launcher_hardpoints.total", ("Launcher hardpoints total", None, lambda fit: _ship_attr(fit, "launcherSlotsLeft"))),
    ("fit.fitting.active_drones.used", ("Active drones", None, lambda fit: fit.activeDrones)),
    ("fit.fitting.active_drones.total", ("Maximum active drones", None, lambda fit: fit.extraAttributes["maxActiveDrones"])),
    ("fit.fitting.fighter_tubes.used", ("Fighter tubes used", None, lambda fit: fit.fighterTubesUsed)),
    ("fit.fitting.fighter_tubes.total", ("Fighter tubes total", None, lambda fit: fit.fighterTubesTotal)),
    ("fit.mining.miner", ("Mining yield", None, lambda fit: _total(fit.minerYield))),
    ("fit.mining.drone", ("Drone mining yield", None, lambda fit: _total(fit.droneYield))),
    ("fit.outgoing_repairs.shield", ("Outgoing shield repairs", "HP/s", lambda fit: fit.getRemoteReps().shield)),
    ("fit.outgoing_repairs.armor", ("Outgoing armor repairs", "HP/s", lambda fit: fit.getRemoteReps().armor)),
    ("fit.outgoing_repairs.hull", ("Outgoing hull repairs", "HP/s", lambda fit: fit.getRemoteReps().hull)),
    ("fit.outgoing_repairs.capacitor", ("Outgoing capacitor", "GJ/s", lambda fit: fit.getRemoteReps().capacitor)),
)))

for _layer, _prefix in (("shield", "shield"), ("armor", "armor"), ("hull", "")):
    for _damage in ("em", "thermal", "kinetic", "explosive"):
        _attribute = "{}{}DamageResonance".format(_prefix, _damage.capitalize()) if _prefix else "{}DamageResonance".format(_damage)
        _FIT_PARAMETERS["fit.resistance.{}.{}".format(_layer, _damage)] = (
            "{} {} resistance".format(_layer.title(), _damage.title()), "%",
            lambda fit, attribute=_attribute: (1 - _ship_attr(fit, attribute)) * 100)

for _damage in ("em", "thermal", "kinetic", "explosive"):
    for _level in range(6):
        _FIT_PARAMETERS["fit.bombing.{}.covert_ops.{}".format(_damage, _level)] = (
            "{} bombs at Covert Ops {}".format(_damage.title(), _level), "bombs",
            lambda fit, damage=_damage, level=_level: _bombing_value(fit, damage, level))

_PRICE_PARAMETERS = (
    "price.ship", "price.fittings", "price.drones", "price.cargo", "price.character", "price.total")


def _total(value):
    return getattr(value, "total", value)


def _repair_total(value):
    return sum(getattr(value, name, 0) for name in ("shield", "armor", "hull", "capacitor"))


def _ship_attr(fit, name):
    return fit.ship.getModifiedItemAttr(name)


def _bombing_value(fit, damage, level):
    from service.bombing import getBombingStats
    return getBombingStats(fit)[(damage, level)]


def _hardpoints(fit, hardpoint):
    from eos.const import FittingHardpoint
    kind = FittingHardpoint.TURRET if hardpoint == "turret" else FittingHardpoint.MISSILE
    return fit.getHardpointsUsed(kind)


def _primitive(value):
    value = _total(value)
    if isinstance(value, Enum):
        return value.name
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if hasattr(value, "name"):
        return value.name
    return str(value)


def _attribute_info(parameter_id, prefix, attr):
    info = getattr(attr, "info", None)
    label = getattr(attr, "displayName", None) or getattr(attr, "name", None) or parameter_id.rsplit(".", 1)[-1]
    unit_obj = getattr(attr, "unit", None)
    unit = getattr(unit_obj, "displayName", None) or getattr(unit_obj, "name", None)
    description = getattr(info, "description", None) if info is not None else getattr(attr, "description", None)
    return ParameterInfo(parameter_id, label, prefix, "number", unit, description, False)


class Reference:
    """Read-only public reference. The underlying eos object is never returned."""
    __slots__ = ("_api", "_token", "kind", "id", "name", "_locked")

    def __init__(self, api, token, kind, public_id, name):
        object.__setattr__(self, "_api", api)
        object.__setattr__(self, "_token", token)
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "id", _primitive(public_id))
        object.__setattr__(self, "name", str(name or ""))
        object.__setattr__(self, "_locked", True)

    def __setattr__(self, key, value):
        if getattr(self, "_locked", False):
            raise AttributeError("public references are immutable")
        object.__setattr__(self, key, value)

    def read(self, parameter_id):
        return self._api._read(self._token, parameter_id)

    def value(self, parameter_id, default=None):
        result = self.read(parameter_id)
        return result.value if result.status == "ready" and result.value is not None else default

    def parameters(self):
        return self._api._parameters(self._token)

    def children(self, collection_id):
        return self._api._children(self._token, collection_id)

    def __repr__(self):
        return "Reference(kind={!r}, id={!r}, name={!r})".format(self.kind, self.id, self.name)


class DataAPI:
    COLLECTIONS = {
        "ship": "ship", "character": "character", "modules": "module", "drones": "drone",
        "fighters": "fighter", "cargo": "cargo", "implants": "implant", "boosters": "booster",
        "projected_modules": "projected_module", "projected_drones": "projected_drone",
        "projected_fighters": "projected_fighter",
    }

    def __init__(self, manager=None, script_id="interactive", script_version="0"):
        self._manager = manager
        self._script_id = script_id
        self._script_version = script_version
        self._objects = {}
        self._reference_cache = {}
        self._schema_cache = {}
        self._next_token = 0

    def _wrap(self, obj, kind):
        if obj is None:
            return None
        cache_key = (kind, id(obj))
        cached = self._reference_cache.get(cache_key)
        if cached is not None:
            return cached
        self._next_token += 1
        token = self._next_token
        self._objects[token] = (obj, kind)
        item = getattr(obj, "item", None)
        public_id = getattr(obj, "ID", None)
        if public_id is None:
            public_id = getattr(item, "ID", None)
        if kind == "fit":
            name = getattr(obj, "name", "")
        elif kind == "character":
            name = getattr(obj, "name", None) or getattr(obj, "savedName", "")
            public_id = getattr(obj, "ID", None) or getattr(obj, "savedName", name)
        else:
            name = (getattr(item, "name", None) or getattr(obj, "name", None) or
                    getattr(obj, "displayName", None) or getattr(obj, "rawName", ""))
        reference = Reference(self, token, kind, public_id, name)
        self._reference_cache[cache_key] = reference
        return reference

    def active_fit(self):
        try:
            from gui.mainFrame import MainFrame
            frame = getattr(MainFrame, "_MainFrame__instance", None)
            fit_id = frame.getActiveFit() if frame is not None else None
        except Exception:
            fit_id = None
        return self.fit(fit_id)

    def open_fits(self):
        ids = []
        try:
            from gui.mainFrame import MainFrame
            frame = getattr(MainFrame, "_MainFrame__instance", None)
            if frame is None:
                return ()
            for page in frame.fitMultiSwitch._pages:
                getter = getattr(page, "getActiveFit", None)
                if getter is not None and getter() is not None:
                    ids.append(getter())
        except Exception:
            pass
        return tuple(reference for reference in (self.fit(fit_id) for fit_id in ids) if reference is not None)

    def fit(self, fit_id):
        if fit_id is None:
            return None
        from service.fit import Fit
        return self._wrap(Fit.getInstance().getFit(fit_id), "fit")

    def item(self, type_id):
        import eos.db
        return self._wrap(eos.db.getItem(type_id), "item")

    def mutaplasmid(self, type_id):
        import eos.db
        return self._wrap(eos.db.getMutaplasmid(type_id), "mutaplasmid")

    def transient_api(self):
        return DataAPI(self._manager, self._script_id, self._script_version)

    def capabilities(self):
        return CAPABILITIES

    def has_capability(self, capability):
        return capability in self.capabilities()

    def entity_kinds(self):
        return ENTITY_INFOS

    def field(self, parameter_id):
        return Field(parameter_id)

    def query(self, kind):
        known = {info.kind for info in ENTITY_INFOS if info.top_level}
        if kind not in known:
            raise ValueError("unknown or relationship-only entity kind '{}'".format(kind))
        return Query(kind)

    def column(self, id, label=None, value_type="any", unit=None, description=None):
        if not isinstance(id, str) or not id:
            raise ValueError("column id must be a non-empty string")
        if not isinstance(label, (str, type(None))) or not isinstance(unit, (str, type(None))):
            raise TypeError("column label and unit must be strings or None")
        if not isinstance(description, (str, type(None))):
            raise TypeError("column description must be a string or None")
        if value_type not in ("any", "string", "integer", "number", "boolean"):
            raise ValueError("unsupported column value type '{}'".format(value_type))
        return QueryColumn(id, label or id.replace("_", " ").title(), value_type, unit, description)

    def row(self, values, reference=None):
        if not isinstance(values, dict) or not all(isinstance(key, str) and key for key in values):
            raise TypeError("row values must be a mapping with string keys")
        if reference is not None and not isinstance(reference, Reference):
            raise TypeError("row reference must be a public reference or None")
        return DatasetRowSpec(tuple(values.items()), reference)

    def dataset(self, columns, rows, warnings=()):
        from service.scripting.experiments import _result_row
        columns = tuple(columns)
        if not columns or not all(isinstance(column, QueryColumn) for column in columns):
            raise TypeError("dataset columns must be created with data.column()")
        if len({column.id for column in columns}) != len(columns):
            raise ValueError("dataset column IDs must be unique")
        rows = tuple(rows)
        if len(rows) > DATASET_LIMIT_MAX:
            raise ValueError("datasets may contain at most {} rows".format(DATASET_LIMIT_MAX))
        result_rows = []
        for row in rows:
            if isinstance(row, DatasetRowSpec):
                values, reference = row.mapping(), row.reference
            elif isinstance(row, dict):
                values, reference = row, None
            else:
                raise TypeError("dataset rows must be mappings or values from data.row()")
            result_rows.append(_result_row(columns, values, reference))
        return QueryResult("ready", columns, tuple(result_rows), len(result_rows),
                           warnings=tuple(str(item) for item in warnings), completed_count=len(result_rows))

    def sweep(self, name, source):
        if not isinstance(name, str) or not name:
            raise ValueError("sweep name must be a non-empty string")
        if not isinstance(source, Query):
            try:
                source = tuple(source)
            except TypeError:
                raise TypeError("sweep source must be a query or iterable")
        return Sweep(name, source)

    def product(self, *sweeps):
        if not sweeps or not all(isinstance(sweep, Sweep) for sweep in sweeps):
            raise TypeError("product() expects one or more sweeps")
        if len({sweep.name for sweep in sweeps}) != len(sweeps):
            raise ValueError("product sweep names must be unique")
        return ProductSweep(tuple(sweeps))

    def experiment(self, id, fit, variants, columns, configure, collect, inputs=None,
                   max_variants=EXPERIMENT_LIMIT_DEFAULT):
        if not isinstance(id, str) or not id:
            raise ValueError("experiment id must be a non-empty string")
        if not isinstance(variants, (Sweep, ProductSweep)):
            raise TypeError("variants must be created with data.sweep() or data.product()")
        columns = tuple(columns)
        if not columns or not all(isinstance(column, QueryColumn) for column in columns):
            raise TypeError("experiment columns must be created with data.column()")
        if len({column.id for column in columns}) != len(columns):
            raise ValueError("experiment column IDs must be unique")
        if not callable(configure) or not callable(collect):
            raise TypeError("configure and collect must be callable")
        if (not isinstance(max_variants, int) or isinstance(max_variants, bool) or
                not 1 <= max_variants <= EXPERIMENT_LIMIT_MAX):
            raise ValueError("max_variants must be between 1 and {}".format(EXPERIMENT_LIMIT_MAX))
        inputs = {} if inputs is None else inputs
        if not isinstance(inputs, dict) or not all(isinstance(key, str) and key for key in inputs):
            raise TypeError("experiment inputs must be a mapping with string keys")
        normalized_inputs = tuple(sorted((key, self._input_value(value)) for key, value in inputs.items()))
        fit_id, fit_name = self._fit_selector(fit)
        return Experiment(self._script_id, self._script_version, id, fit_id, fit_name,
                          variants, columns, configure, collect, normalized_inputs, max_variants)

    def mutation_analysis(self, id, baseline, candidates, mutaplasmids, attributes,
                          mode="independent", min_trials=1_000_000,
                          max_trials=MUTATION_TRIALS_MAX, relative_ci=0.005, seed=0):
        if not isinstance(id, str) or not id:
            raise ValueError("mutation analysis id must be a non-empty string")

        def type_id(value, kind):
            if isinstance(value, Reference):
                if value._api is not self or value.kind != kind:
                    raise TypeError("{} reference must come from this data API".format(kind))
                value = value.id
            if not isinstance(value, int) or isinstance(value, bool):
                raise TypeError("{} values must be type IDs or references".format(kind))
            return value

        baseline_id = type_id(baseline, "item")
        candidate_ids = tuple(dict.fromkeys(type_id(value, "item") for value in candidates))
        mutaplasmid_ids = tuple(dict.fromkeys(type_id(value, "mutaplasmid") for value in mutaplasmids))
        attributes = tuple(dict.fromkeys(attributes))
        if not candidate_ids or not mutaplasmid_ids or not attributes:
            raise ValueError("candidates, mutaplasmids, and attributes must not be empty")
        if not all(isinstance(value, str) and value for value in attributes):
            raise TypeError("attributes must contain non-empty attribute names")
        if mode not in ("independent", "joint"):
            raise ValueError("mode must be independent or joint")
        for value, name in ((min_trials, "min_trials"), (max_trials, "max_trials")):
            if not isinstance(value, int) or isinstance(value, bool):
                raise TypeError("{} must be an integer".format(name))
        if not MUTATION_TRIALS_MIN <= min_trials <= max_trials <= MUTATION_TRIALS_MAX:
            raise ValueError("trials must satisfy {} <= min_trials <= max_trials <= {}".format(
                MUTATION_TRIALS_MIN, MUTATION_TRIALS_MAX))
        if not isinstance(relative_ci, (int, float)) or isinstance(relative_ci, bool) or not 0 < relative_ci <= 0.5:
            raise ValueError("relative_ci must be greater than 0 and at most 0.5")
        if not isinstance(seed, int) or isinstance(seed, bool):
            raise TypeError("seed must be an integer")
        return MutationAnalysis(
            self._script_id, self._script_version, id, baseline_id, candidate_ids,
            mutaplasmid_ids, attributes, mode, min_trials, max_trials,
            float(relative_ci), seed)

    @staticmethod
    def _input_value(value):
        if isinstance(value, (str, int, float, bool, type(None))):
            return value
        if isinstance(value, (tuple, list)):
            return tuple(DataAPI._input_value(item) for item in value)
        raise TypeError("experiment inputs must contain only primitives or primitive sequences")

    def _fit_selector(self, fit):
        if isinstance(fit, Reference):
            if fit._api is not self or fit.kind != "fit":
                raise TypeError("fit reference must come from this data API and refer to a fit")
            return (fit.id, None) if isinstance(fit.id, int) else (None, fit.name)
        if isinstance(fit, int) and not isinstance(fit, bool):
            return fit, None
        if isinstance(fit, str) and fit.strip():
            return None, fit.strip()
        raise TypeError("fit must be a saved fit ID, name, or fit reference")

    def schema(self, kind=None):
        if kind is not None and kind not in {info.kind for info in ENTITY_INFOS}:
            raise ValueError("unknown entity kind '{}'".format(kind))
        if kind in self._schema_cache:
            return self._schema_cache[kind]
        fields = list(CORE_FIELDS)
        fields.extend(FieldInfo(key, label, ("fit",),
                                "boolean" if key == "fit.capacitor.stable" else "number", unit)
                      for key, (label, unit, _) in _FIT_PARAMETERS.items())
        fields.extend(FieldInfo(key, key.replace(".", " ").title(), ("fit",), "number", "ISK", asynchronous=True)
                      for key in _PRICE_PARAMETERS)
        fields.extend((
            FieldInfo("item.attribute.raw.<name>", "Raw item attribute", ("item", "entity"), "number"),
            FieldInfo("item.attribute.display.<name>", "Display item attribute", ("item", "entity"), "number"),
            FieldInfo("entity.attribute.base.raw.<name>", "Raw base attribute", ("entity",), "number"),
            FieldInfo("entity.attribute.base.display.<name>", "Display base attribute", ("entity",), "number"),
            FieldInfo("entity.attribute.modified.raw.<name>", "Raw modified attribute", ("entity",), "number"),
            FieldInfo("entity.attribute.modified.display.<name>", "Display modified attribute", ("entity",), "number"),
        ))
        if kind in ("item", "ship", "module", "drone", "fighter", "cargo", "implant", "booster",
                    "projected_module", "projected_drone", "projected_fighter"):
            try:
                from eos.db import get_gamedata_session
                from eos.gamedata import AttributeInfo
                for attribute in get_gamedata_session().query(AttributeInfo).all():
                    unit_obj = getattr(attribute, "unit", None)
                    unit = getattr(unit_obj, "displayName", None) or getattr(unit_obj, "name", None)
                    label = getattr(attribute, "displayName", None) or attribute.name
                    description = getattr(attribute, "description", None)
                    prefixes = (("item.attribute.raw.", "Raw "), ("item.attribute.display.", ""))
                    if kind != "item":
                        prefixes += (("entity.attribute.base.raw.", "Raw base "),
                                     ("entity.attribute.base.display.", "Base "),
                                     ("entity.attribute.modified.raw.", "Raw modified "),
                                     ("entity.attribute.modified.display.", "Modified "))
                    for prefix, label_prefix in prefixes:
                        fields.append(FieldInfo(prefix + attribute.name, label_prefix + label, (kind,), "number", unit,
                                                description, high_is_good=getattr(attribute, "highIsGood", None)))
            except Exception:
                pass
        if kind is None:
            result = tuple(fields)
        else:
            result = tuple(info for info in fields if "all" in info.kinds or kind in info.kinds or
                           (kind not in {"item", "fit", "character", "damage_pattern", "target_profile"} and "entity" in info.kinds))
        self._schema_cache[kind] = result
        return result

    def execute(self, operation, progress=None, cancel=None):
        if isinstance(operation, Experiment):
            return execute_experiment(self, operation, progress=progress, cancel=cancel)
        if isinstance(operation, MutationAnalysis):
            return execute_mutation_analysis(self, operation, progress=progress, cancel=cancel)
        if not isinstance(operation, Query):
            raise TypeError("execute() expects a query, experiment, or mutation analysis created by the data API")
        query = operation
        try:
            source_kind = query.root_kind or query.kind
            references = tuple(self._wrap(obj, source_kind) for obj in self._source(source_kind))
            for relation_id, target_kind in query.traversals:
                references = tuple(child for reference in references for child in reference.children(relation_id))
                if any(reference.kind != target_kind for reference in references):
                    raise ValueError("relation '{}' does not produce '{}' references".format(relation_id, target_kind))
            requested = query.required_fields()
            if any(field_id.startswith("price.") for field_id in requested) and self._manager is not None:
                price_references = self._prefilter_price_references(query, references)
                if len(price_references) > 10000:
                    raise ValueError("price query matches more than 10,000 entities; add catalog filters first")
                self._manager.ensure_prices(price_references)
            return self._execute_rows(query, references)
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception as ex:
            return QueryResult("error", error=str(ex))

    def _prefilter_price_references(self, query, references):
        derived = {item.id: item.expression for item in query.derived}

        def fields_for(expression, seen=None):
            seen = set() if seen is None else seen
            result = set()
            for field_id in expression.fields():
                if field_id in derived and field_id not in seen:
                    seen.add(field_id)
                    result.update(fields_for(derived[field_id], seen))
                else:
                    result.add(field_id)
            return result

        cheap_filters = [expression for expression in query.filters
                         if not any(field_id.startswith("price.") for field_id in fields_for(expression))]
        if not cheap_filters:
            return references
        filtered = []
        for reference in references:
            cache = {}

            def read(field_id):
                if field_id not in cache:
                    cache[field_id] = (derived[field_id].evaluate(read) if field_id in derived
                                       else reference.read(field_id))
                return cache[field_id]

            include = True
            for expression in cheap_filters:
                value = expression.evaluate(read)
                if value.status == "ready" and not value.value:
                    include = False
                    break
            if include:
                filtered.append(reference)
        return tuple(filtered)

    def _source(self, kind):
        import eos.db
        if kind in ("item", "mutaplasmid", "category", "group", "market_group", "meta_group"):
            from eos.db import get_gamedata_session
            from eos.gamedata import Category, DynamicItem, Group, Item, MarketGroup, MetaGroup
            model = {"item": Item, "category": Category, "group": Group,
                     "market_group": MarketGroup, "meta_group": MetaGroup,
                     "mutaplasmid": DynamicItem}[kind]
            values = get_gamedata_session().query(model).all()
            try:
                from service.market import Market
                market = Market.getInstance()
                if kind == "item":
                    values = [item for item in values if market.getPublicityByItem(item)]
                elif kind == "mutaplasmid":
                    values = [item for item in values if market.getPublicityByItem(item.item)]
                elif kind == "group":
                    values = [group for group in values if market.getPublicityByGroup(group)]
                elif kind == "category":
                    values = [category for category in values if getattr(category, "published", False)]
                elif kind == "market_group":
                    values = [group for group in values if group.ID in market.SHOWN_MARKET_GROUPS]
            except Exception:
                if kind == "item":
                    values = [item for item in values if getattr(item, "published", False)]
                elif kind == "mutaplasmid":
                    values = [item for item in values if getattr(item.item, "published", False)]
            return values
        if kind == "fit":
            values = eos.db.getFitList()
            try:
                from service.fit import Fit
                service = Fit.getInstance()
                return [service.getFit(value.ID) or value for value in values]
            except Exception:
                return values
        if kind == "character":
            return eos.db.getCharacterList()
        if kind == "damage_pattern":
            from eos.saveddata.damagePattern import DamagePattern
            return DamagePattern.getBuiltinList() + eos.db.getDamagePatternList()
        if kind == "target_profile":
            from eos.saveddata.targetProfile import TargetProfile
            return TargetProfile.getBuiltinList() + eos.db.getTargetProfileList()
        if kind == "implant_set":
            return eos.db.getImplantSetList()
        raise ValueError("unsupported entity source '{}'".format(kind))

    def _execute_rows(self, query, references):
        derived = {item.id: item for item in query.derived}
        cache = {}

        def read(reference, field_id):
            key = (reference._token, field_id)
            if key in cache:
                return cache[key]
            if field_id in derived:
                value = derived[field_id].expression.evaluate(lambda requested: read(reference, requested))
                if value.unit is None and derived[field_id].unit is not None:
                    value = ParameterValue(value.value, value.status, derived[field_id].unit, value.error)
            else:
                value = reference.read(field_id)
            cache[key] = value
            return value

        filtered = []
        loading = False
        for reference in references:
            include = True
            for expression in query.filters:
                result = expression.evaluate(lambda requested: read(reference, requested))
                loading = loading or result.status == "loading"
                if result.status == "ready" and not result.value:
                    include = False
                    break
            if include:
                filtered.append(reference)
        aggregate_ids = {item.id for item in query.aggregates}
        for field_id, descending, nulls in reversed(tuple(
                ordering for ordering in query.orderings if ordering[0] not in aggregate_ids)):
            def sort_value(reference, requested=field_id):
                result = read(reference, requested)
                value = result.value if result.status == "ready" else None
                comparable = value if isinstance(value, (int, float, str, bool)) else str(value)
                return type(comparable).__name__, comparable
            present = [reference for reference in filtered if read(reference, field_id).value is not None]
            missing = [reference for reference in filtered if read(reference, field_id).value is None]
            present.sort(key=sort_value, reverse=descending)
            filtered = missing + present if nulls == "first" else present + missing
        total_count = len(filtered)

        if query.groups or query.aggregates:
            rows, aggregate_loading = self._aggregate_rows(query, filtered, read)
            loading = loading or aggregate_loading
            for field_id, descending, nulls in reversed(tuple(
                    ordering for ordering in query.orderings if ordering[0] in aggregate_ids or ordering[0] in query.groups)):
                present = [row for row in rows if row.value(field_id) is not None]
                missing = [row for row in rows if row.value(field_id) is None]
                present.sort(key=lambda row, requested=field_id: (
                    type(row.value(requested)).__name__, row.value(requested)), reverse=descending)
                rows = missing + present if nulls == "first" else present + missing
            total_count = len(rows)
            page = rows[query.offset:query.offset + query.row_limit]
            columns = self._columns(query, derived, grouped=True)
        else:
            page_refs = filtered[query.offset:query.offset + query.row_limit]
            selected = query.selections or ("identity.name",)
            page = []
            for reference in page_refs:
                cells = tuple((field_id, read(reference, field_id)) for field_id in selected)
                loading = loading or any(value.status == "loading" for _, value in cells)
                page.append(QueryRow(reference, cells))
            columns = self._columns(query, derived)
        truncated = query.offset + len(page) < total_count
        next_cursor = query.offset + len(page) if truncated else None
        warnings = (("Result truncated; request the next page with cursor {}.".format(next_cursor),) if truncated else ())
        status = "loading" if loading else "ready"
        completed_count = 0 if loading else total_count
        return QueryResult(status, columns, tuple(page), total_count,
                           truncated, next_cursor, warnings, completed_count=completed_count)

    def _aggregate_rows(self, query, references, read):
        buckets = OrderedDict()
        for reference in references:
            key = tuple(read(reference, field_id).value for field_id in query.groups)
            buckets.setdefault(key, []).append(reference)
        if not query.groups and not buckets:
            buckets[()] = []
        rows = []
        loading = False
        for key, members in buckets.items():
            cells = [(field_id, ParameterValue(value)) for field_id, value in zip(query.groups, key)]
            for aggregate in query.aggregates:
                if aggregate.function == "count" and aggregate.field_id is None:
                    values = [1] * len(members)
                else:
                    resolved = [read(reference, aggregate.field_id) for reference in members]
                    loading = loading or any(value.status == "loading" for value in resolved)
                    values = [value.value for value in resolved if value.status == "ready"]
                cells.append((aggregate.id, ParameterValue(
                    aggregate_value(aggregate.function, values, aggregate.percentile))))
            rows.append(QueryRow(None, tuple(cells)))
        return rows, loading

    def _columns(self, query, derived, grouped=False):
        selected = query.groups + tuple(item.id for item in query.aggregates) if grouped else (query.selections or ("identity.name",))
        schema = {info.id: info for info in self.schema(query.kind)}
        aggregate_map = {item.id: item for item in query.aggregates}
        columns = []
        for field_id in selected:
            if field_id in derived:
                item = derived[field_id]
                columns.append(QueryColumn(item.id, item.label, "number", item.unit))
            elif field_id in aggregate_map:
                item = aggregate_map[field_id]
                columns.append(QueryColumn(item.id, item.id.replace("_", " ").title(), "number"))
            else:
                info = schema.get(field_id)
                columns.append(QueryColumn(field_id, info.label if info else field_id, info.value_type if info else "any",
                                           info.unit if info else None))
        return tuple(columns)

    def parameters(self, subject_or_scope=None):
        if isinstance(subject_or_scope, Reference):
            return subject_or_scope.parameters()
        scope = subject_or_scope if isinstance(subject_or_scope, str) else None
        infos = [ParameterInfo(key, label, "fit", "boolean" if key == "fit.capacitor.stable" else "number", unit)
                 for key, (label, unit, _) in _FIT_PARAMETERS.items()]
        infos.extend(ParameterInfo(key, key.replace(".", " ").title(), "fit", "number", "ISK", asynchronous=True)
                     for key in _PRICE_PARAMETERS)
        infos.extend((
            ParameterInfo("identity.id", "ID", "all", "integer"),
            ParameterInfo("identity.name", "Name", "all", "string"),
            ParameterInfo("identity.kind", "Kind", "all", "string"),
            ParameterInfo("entity.quantity", "Quantity", "entity", "integer"),
            ParameterInfo("entity.state", "State", "entity", "string"),
            ParameterInfo("entity.slot", "Slot", "entity", "string"),
            ParameterInfo("entity.type_id", "Type ID", "entity", "integer"),
            ParameterInfo("entity.name", "Entity name", "entity", "string"),
            ParameterInfo("item.type_id", "Type ID", "item", "integer"),
            ParameterInfo("item.name", "Item name", "item", "string"),
            ParameterInfo("item.group", "Group", "item", "string"),
            ParameterInfo("item.category", "Category", "item", "string"),
            ParameterInfo("item.meta_group", "Meta group", "item", "string"),
            ParameterInfo("price.market", "Market price", "item", "number", "ISK", asynchronous=True),
        ))
        return tuple(info for info in infos if scope is None or info.scope in (scope, "all"))

    def _object(self, token):
        return self._objects[token]

    def _parameters(self, token):
        obj, kind = self._object(token)
        valid_scopes = {"all"}
        if kind == "fit":
            valid_scopes.add("fit")
        elif kind == "item":
            valid_scopes.add("item")
        elif kind == "character":
            valid_scopes.add("character")
        else:
            valid_scopes.update(("entity", "item"))
        result = [info for info in self.parameters() if info.scope in valid_scopes]
        item = obj if kind == "item" else getattr(obj, "item", None)
        if kind == "fit":
            item = getattr(getattr(obj, "ship", None), "item", None)
        if item is not None:
            for name, attr in getattr(item, "attributes", {}).items():
                result.append(_attribute_info("item.attribute.raw.{}".format(name), "item", attr))
                result.append(_attribute_info("item.attribute.display.{}".format(name), "item", attr))
        modified = getattr(obj, "itemModifiedAttributes", None)
        if kind == "fit":
            modified = getattr(getattr(obj, "ship", None), "itemModifiedAttributes", None)
        if modified is not None:
            original = getattr(modified, "original", {})
            for name, attr in original.items():
                result.append(_attribute_info("entity.attribute.base.raw.{}".format(name), "entity", attr))
                result.append(_attribute_info("entity.attribute.base.display.{}".format(name), "entity", attr))
                result.append(_attribute_info("entity.attribute.modified.raw.{}".format(name), "entity", attr))
                result.append(_attribute_info("entity.attribute.modified.display.{}".format(name), "entity", attr))
        if kind == "character":
            for skill in getattr(obj, "skills", ()):
                result.append(ParameterInfo("character.skill.{}.level".format(skill.itemID),
                                            "{} level".format(getattr(skill.item, "name", skill.itemID)),
                                            "character", "integer"))
        unique = OrderedDict((info.id, info) for info in result)
        return tuple(unique.values())

    def _read(self, token, parameter_id):
        try:
            obj, kind = self._object(token)
            value, unit = self._resolve(obj, kind, parameter_id)
            return ParameterValue(_primitive(value), "ready", unit)
        except RuntimeError as ex:
            if str(ex) == "prices are loading":
                return ParameterValue(None, "loading", "ISK")
            return ParameterValue(None, "error", error=str(ex))
        except LookupError as ex:
            return ParameterValue(None, "unavailable", error=str(ex))
        except Exception as ex:
            return ParameterValue(None, "error", error=str(ex))

    def _resolve(self, obj, kind, parameter_id):
        if parameter_id == "identity.id":
            public_id = getattr(obj, "ID", None)
            if public_id is None:
                public_id = getattr(getattr(obj, "item", None), "ID", None)
            return public_id, None
        if parameter_id == "identity.name":
            return (getattr(obj, "name", None) or getattr(obj, "displayName", None) or
                    getattr(obj, "rawName", None) or getattr(obj, "savedName", None) or
                    getattr(getattr(obj, "item", None), "name", None)), None
        if parameter_id == "identity.kind":
            return kind, None
        if parameter_id in _FIT_PARAMETERS:
            if kind != "fit":
                raise LookupError("parameter is not available for this reference")
            _, unit, resolver = _FIT_PARAMETERS[parameter_id]
            return resolver(obj), unit
        if parameter_id.startswith("price."):
            if parameter_id == "price.market" and kind != "fit":
                return self._item_price(obj), "ISK"
            if kind != "fit":
                raise LookupError("fit price categories are available on fits")
            return self._fit_price(obj, parameter_id), "ISK"
        if parameter_id.startswith("character.skill.") and parameter_id.endswith(".level"):
            if kind != "character":
                raise LookupError("skill parameters are available on characters")
            type_id = int(parameter_id.split(".")[2])
            skill = next((skill for skill in obj.skills if skill.itemID == type_id), None)
            if skill is None:
                raise LookupError("character does not contain skill {}".format(type_id))
            return skill.level, None
        item = obj if kind == "item" else getattr(obj, "item", None)
        entity = obj
        if kind == "fit":
            entity = obj.ship
            item = entity.item
        if parameter_id.startswith("item.attribute."):
            suffix = parameter_id[len("item.attribute."):]
            if suffix.startswith("display."):
                display, name = True, suffix[len("display."):]
            elif suffix.startswith("raw."):
                display, name = False, suffix[len("raw."):]
            else:
                raise LookupError("item attributes must use the raw or display field form")
            attr = getattr(item, "attributes", {}).get(name) if item is not None else None
            if attr is None:
                raise LookupError("unknown item attribute '{}'".format(name))
            value = self._display_attribute(attr.value, attr) if display else attr.value
            return value, self._unit(attr)
        if parameter_id.startswith("entity.attribute.base."):
            suffix = parameter_id[len("entity.attribute.base."):]
            if suffix.startswith("display."):
                display, name = True, suffix[len("display."):]
            elif suffix.startswith("raw."):
                display, name = False, suffix[len("raw."):]
            else:
                raise LookupError("base attributes must use the raw or display field form")
            if not hasattr(entity, "getItemBaseAttrValue"):
                raise LookupError("base attributes are unavailable")
            attr = getattr(item, "attributes", {}).get(name) if item is not None else None
            value = entity.getItemBaseAttrValue(name, None)
            if display:
                value = self._display_attribute(value, attr)
            return value, self._unit(attr) if attr is not None else None
        if parameter_id.startswith("entity.attribute.modified."):
            suffix = parameter_id[len("entity.attribute.modified."):]
            if suffix.startswith("display."):
                display, name = True, suffix[len("display."):]
            elif suffix.startswith("raw."):
                display, name = False, suffix[len("raw."):]
            else:
                raise LookupError("modified attributes must use the raw or display field form")
            if not hasattr(entity, "getModifiedItemAttr"):
                raise LookupError("modified attributes are unavailable")
            attr = getattr(item, "attributes", {}).get(name) if item is not None else None
            value = entity.getModifiedItemAttr(name, None)
            if display:
                value = self._display_attribute(value, attr)
            return value, self._unit(attr) if attr is not None else None
        enum_fields = {
            "entity.state": ("state", FittingModuleState),
            "entity.slot": ("slot", FittingSlot),
        }
        if parameter_id in enum_fields:
            attribute, enum_type = enum_fields[parameter_id]
            value = getattr(entity, attribute, None)
            if value is None:
                return None, None
            try:
                value = enum_type(value).name
            except (TypeError, ValueError):
                value = getattr(value, "name", value)
            return str(value).lower(), None
        direct = {
            "entity.quantity": "amount",
        }
        if parameter_id in direct:
            return getattr(entity, direct[parameter_id], None), None
        if parameter_id == "item.group":
            return getattr(getattr(item, "group", None), "name", None), None
        if parameter_id == "item.group_id":
            return getattr(getattr(item, "group", None), "ID", None), None
        if parameter_id in ("item.type_id", "entity.type_id"):
            return getattr(item, "ID", None), None
        if parameter_id in ("item.name", "entity.name"):
            return getattr(item, "name", None), None
        if parameter_id == "item.category":
            return getattr(getattr(item, "category", None), "name", None), None
        if parameter_id == "item.category_id":
            return getattr(getattr(item, "category", None), "ID", None), None
        if parameter_id == "item.market_group":
            return getattr(getattr(item, "marketGroup", None), "name", None), None
        if parameter_id == "item.market_group_id":
            return getattr(item, "marketGroupID", None), None
        if parameter_id == "item.meta_group":
            return getattr(getattr(item, "metaGroup", None), "name", None), None
        if parameter_id == "item.meta_group_id":
            return getattr(getattr(item, "metaGroup", None), "ID", None), None
        if parameter_id == "item.published":
            return bool(getattr(item, "published", False)), None
        if parameter_id == "item.is_module":
            return getattr(getattr(item, "category", None), "ID", None) == 7, None
        if parameter_id == "item.mutaplasmid_count":
            return len(getattr(item, "mutaplasmids", ())), None
        if parameter_id == "mutaplasmid.result_type_id":
            if kind != "mutaplasmid":
                raise LookupError("mutaplasmid fields are available on mutaplasmids")
            return getattr(getattr(obj, "resultingItem", None), "ID", None), None
        mutation_fields = {
            "mutation.minimum_multiplier": "min",
            "mutation.maximum_multiplier": "max",
            "mutation.high_is_good": "highIsGood",
        }
        if parameter_id in mutation_fields:
            if kind != "mutation_attribute":
                raise LookupError("mutation fields are available on mutation attributes")
            return getattr(obj, mutation_fields[parameter_id], None), None
        item_scalar_fields = {"item.meta_level": "metaLevel", "item.variation_parent_id": "variationParentTypeID",
                              "item.race_id": "raceID", "item.faction_id": "factionID"}
        if parameter_id in item_scalar_fields:
            return getattr(item, item_scalar_fields[parameter_id], None), None
        if parameter_id == "taxonomy.published":
            return bool(getattr(obj, "published", False)), None
        if parameter_id == "taxonomy.parent_id":
            return getattr(obj, "parentGroupID", None), None
        fit_scalar_fields = {"fit.ship_type_id": "shipID", "fit.notes": "notes", "fit.created": "created",
                             "fit.modified": "modified", "fit.system_security": "systemSecurity",
                             "fit.pilot_security": "pilotSecurity"}
        if parameter_id in fit_scalar_fields:
            if kind != "fit":
                raise LookupError("fit fields are available on fits")
            return getattr(obj, fit_scalar_fields[parameter_id], None), None
        if parameter_id == "profile.builtin":
            return bool(getattr(obj, "builtin", False)), None
        damage_fields = {"damage.em": "emAmount", "damage.thermal": "thermalAmount",
                         "damage.kinetic": "kineticAmount", "damage.explosive": "explosiveAmount"}
        if parameter_id in damage_fields:
            value = getattr(obj, damage_fields[parameter_id], None)
            return value * 100 if value is not None and value <= 1 else value, "%"
        target_fields = {"target.signature_radius": ("signatureRadius", "m"),
                         "target.velocity": ("maxVelocity", "m/s"), "target.radius": ("radius", "m"),
                         "target.hp": ("hp", "HP")}
        if parameter_id in target_fields:
            attr_name, unit = target_fields[parameter_id]
            value = getattr(obj, attr_name, None)
            return None if isinstance(value, float) and value == float("inf") else value, unit
        target_resonance = {"target.resonance.em": "emAmount", "target.resonance.thermal": "thermalAmount",
                            "target.resonance.kinetic": "kineticAmount",
                            "target.resonance.explosive": "explosiveAmount"}
        if parameter_id in target_resonance:
            value = getattr(obj, target_resonance[parameter_id], None)
            return value * 100 if value is not None and value <= 1 else value, "%"
        if parameter_id == "implant_set.size":
            return len(getattr(obj, "implants", ())), None
        raise LookupError("unknown parameter '{}'".format(parameter_id))

    @staticmethod
    def _unit(attr):
        unit = getattr(attr, "unit", None)
        return getattr(unit, "displayName", None) or getattr(unit, "name", None)

    @staticmethod
    def _display_attribute(value, attr):
        if value is None or attr is None:
            return value
        unit = getattr(attr, "unit", None)
        translations = getattr(unit, "translations", {}) if unit is not None else {}
        converter = translations.get(getattr(unit, "name", None), (None,))[0]
        if callable(converter):
            return converter(value)
        return value

    def _item_price(self, obj):
        item = getattr(obj, "item", None)
        if item is None and hasattr(obj, "attributes") and hasattr(obj, "ID"):
            item = obj
        if item is None:
            raise LookupError("market price requires an item-backed entity")
        item_id = item.ID
        if self._manager is not None and item_id in self._manager.price_loading:
            raise RuntimeError("prices are loading")
        if self._manager is not None and item_id in self._manager.price_errors:
            raise RuntimeError("price fetch failed")
        from eos.saveddata.price import PriceStatus
        if item.price.status in (PriceStatus.fetchFail, PriceStatus.fetchTimeout):
            raise RuntimeError("price fetch failed")
        if item.price.status in (PriceStatus.initialized, PriceStatus.notSupported):
            raise LookupError("price is unavailable")
        return item.price.price

    def _fit_price(self, fit, parameter_id):
        groups = {
            "price.ship": [fit.ship],
            "price.fittings": [module for module in fit.modules if not getattr(module, "isEmpty", False)],
            "price.drones": list(fit.drones) + list(fit.fighters),
            "price.cargo": list(fit.cargo),
            "price.character": list(fit.boosters) + list(fit.appliedImplants),
        }
        if parameter_id == "price.total":
            from service.settings import MarketPriceSettings
            settings = MarketPriceSettings.getInstance()
            selected = groups["price.ship"] + groups["price.fittings"]
            if settings.get("drones"):
                selected += groups["price.drones"]
            if settings.get("cargo"):
                selected += groups["price.cargo"]
            if settings.get("character"):
                selected += groups["price.character"]
        else:
            selected = groups.get(parameter_id)
        if selected is None:
            raise LookupError("unknown price category")
        loading = getattr(self._manager, "price_loading", set()) if self._manager is not None else set()
        if any(getattr(entity.item, "ID", None) in loading for entity in selected):
            raise RuntimeError("prices are loading")
        errors = getattr(self._manager, "price_errors", set()) if self._manager is not None else set()
        if any(getattr(entity.item, "ID", None) in errors for entity in selected):
            raise RuntimeError("price fetch failed")
        total = 0
        for entity in selected:
            from eos.saveddata.price import PriceStatus
            status = entity.item.price.status
            if status in (PriceStatus.fetchFail, PriceStatus.fetchTimeout):
                raise RuntimeError("price fetch failed")
            if status in (PriceStatus.initialized, PriceStatus.notSupported):
                raise LookupError("price is unavailable")
            amount = getattr(entity, "amount", 1)
            total += (entity.item.price.price or 0) * amount
        return total

    def _children(self, token, collection_id):
        obj, kind = self._object(token)
        if kind == "fit" and collection_id in self.COLLECTIONS:
            if collection_id == "ship":
                values = (obj.ship,)
            elif collection_id == "character":
                values = (obj.character,)
            elif collection_id == "implants":
                values = tuple(obj.appliedImplants)
            else:
                values = tuple(getattr(obj, collection_id if collection_id != "projected_modules" else "projectedModules", ()))
                if collection_id == "projected_drones":
                    values = tuple(obj.projectedDrones)
                elif collection_id == "projected_fighters":
                    values = tuple(obj.projectedFighters)
            if collection_id == "modules":
                values = tuple(value for value in values if not getattr(value, "isEmpty", False))
            return tuple(self._wrap(value, self.COLLECTIONS[collection_id]) for value in values if value is not None)
        if kind == "fit" and collection_id in ("mode", "damage_pattern", "target_profile"):
            value = getattr(obj, {"damage_pattern": "damagePattern", "target_profile": "targetProfile"}.get(collection_id, collection_id), None)
            return (self._wrap(value, collection_id),) if value is not None else ()
        if kind in ("module", "drone", "fighter", "projected_module", "projected_drone", "projected_fighter") and collection_id in ("item", "charge"):
            value = getattr(obj, collection_id, None)
            return (self._wrap(value, collection_id),) if value is not None else ()
        if kind in ("fighter", "projected_fighter") and collection_id == "abilities":
            return tuple(self._wrap(value, "fighter_ability") for value in getattr(obj, "abilities", ()))
        if kind == "character" and collection_id == "skills":
            return tuple(self._wrap(value, "skill") for value in getattr(obj, "skills", ()))
        if kind == "character" and collection_id == "fits":
            return tuple(self._wrap(value, "fit") for value in getattr(obj, "fits", ()))
        if kind == "implant_set" and collection_id == "implants":
            return tuple(self._wrap(value, "implant") for value in getattr(obj, "implants", ()))
        if kind == "item":
            if collection_id in ("group", "category", "market_group", "meta_group"):
                attr = {"market_group": "marketGroup", "meta_group": "metaGroup"}.get(collection_id, collection_id)
                value = getattr(obj, attr, None)
                return (self._wrap(value, collection_id),) if value is not None else ()
            if collection_id == "variations":
                from service.market import Market
                return tuple(self._wrap(value, "item") for value in Market.getInstance().getVariationsByItems((obj,)))
            if collection_id == "effects":
                return tuple(self._wrap(value, "effect") for value in getattr(obj, "effects", {}).values())
            if collection_id == "requirements":
                return tuple(self._wrap(value, "item") for value in getattr(obj, "requiredSkills", {}).keys())
            if collection_id == "mutaplasmids":
                return tuple(self._wrap(value, "mutaplasmid") for value in getattr(obj, "mutaplasmids", ()))
        if kind == "mutaplasmid":
            if collection_id in ("item", "result"):
                value = getattr(obj, "item" if collection_id == "item" else "resultingItem", None)
                return (self._wrap(value, "item"),) if value is not None else ()
            if collection_id == "applicable_items":
                return tuple(self._wrap(value, "item") for value in getattr(obj, "applicableItems", ()))
            if collection_id == "attributes":
                return tuple(self._wrap(value, "mutation_attribute") for value in getattr(obj, "attributes", ()))
        if kind == "category":
            values = getattr(obj, "groups" if collection_id == "groups" else "items", ())
            if collection_id == "items":
                values = [item for group in getattr(obj, "groups", ()) for item in getattr(group, "items", ())]
            return tuple(self._wrap(value, "group" if collection_id == "groups" else "item") for value in values)
        if kind == "group" and collection_id in ("category", "items"):
            values = (getattr(obj, "category", None),) if collection_id == "category" else getattr(obj, "items", ())
            return tuple(self._wrap(value, "category" if collection_id == "category" else "item") for value in values if value is not None)
        if kind in ("market_group", "meta_group") and collection_id in ("parent", "children", "items"):
            values = (getattr(obj, "parent", None),) if collection_id == "parent" else getattr(obj, collection_id, ())
            target_kind = "market_group" if collection_id != "items" else "item"
            return tuple(self._wrap(value, target_kind) for value in values if value is not None)
        return ()
