from dataclasses import dataclass, field, replace
from itertools import product

from service.scripting.models import ParameterValue, QueryColumn, QueryRow, QueryResult
from service.scripting.query import Query
from service.scripting.fit_cloning import clone_fit_for_experiment


EXPERIMENT_LIMIT_DEFAULT = 100
EXPERIMENT_LIMIT_MAX = 1000
DATASET_LIMIT_MAX = 10000
CAPABILITIES = frozenset((
    "data.dataset",
    "data.experiment",
    "data.experiment.product",
    "data.fit_draft.local_inputs",
    "ui.progress",
))


def _primitive(value, label="value"):
    if not isinstance(value, (str, int, float, bool, type(None))):
        raise TypeError("{} must be a primitive value".format(label))
    return value


def _validate_cell(column, value):
    if isinstance(value, ParameterValue):
        if value.status != "ready" or value.value is None:
            return
        value = value.value
    if value is None or column.value_type == "any":
        _primitive(value, column.id)
        return
    matches = {
        "string": lambda item: isinstance(item, str),
        "integer": lambda item: isinstance(item, int) and not isinstance(item, bool),
        "number": lambda item: isinstance(item, (int, float)) and not isinstance(item, bool),
        "boolean": lambda item: isinstance(item, bool),
    }
    if not matches[column.value_type](value):
        raise TypeError("{} must be {} or None".format(column.id, column.value_type))


def _item(value):
    import eos.db
    if isinstance(value, int) and not isinstance(value, bool):
        item = eos.db.getItem(value)
    elif getattr(value, "kind", None) == "item":
        item = eos.db.getItem(value.id)
    else:
        raise TypeError("item must be a catalog item reference or type ID")
    if item is None:
        raise ValueError("catalog item was not found")
    return item


@dataclass(frozen=True)
class DatasetRowSpec:
    values: tuple
    reference: object = None

    def mapping(self):
        return dict(self.values)


@dataclass(frozen=True)
class Sweep:
    name: str
    source: object


@dataclass(frozen=True)
class ProductSweep:
    sweeps: tuple


@dataclass(frozen=True)
class Variant:
    values: tuple

    def __getitem__(self, name):
        for key, value in self.values:
            if key == name:
                return value
        raise KeyError(name)

    def get(self, name, default=None):
        try:
            return self[name]
        except KeyError:
            return default


@dataclass(frozen=True)
class Experiment:
    script_id: str
    script_version: str
    id: str
    fit_id: int = None
    fit_name: str = None
    variants: object = None
    columns: tuple = field(default_factory=tuple)
    configure: object = None
    collect: object = None
    inputs: tuple = field(default_factory=tuple)
    max_variants: int = EXPERIMENT_LIMIT_DEFAULT
    orderings: tuple = field(default_factory=tuple)

    def order_by(self, column_id, descending=False, nulls="last"):
        if column_id not in {column.id for column in self.columns}:
            raise ValueError("unknown experiment column '{}'".format(column_id))
        if nulls not in ("first", "last"):
            raise ValueError("nulls must be 'first' or 'last'")
        return replace(self, orderings=self.orderings + ((column_id, bool(descending), nulls),))

    def cache_key(self):
        return (
            "experiment", self.script_id, self.script_version, self.id,
            self.fit_id, self.fit_name, repr(self.variants), self.columns,
            self.inputs, self.max_variants, self.orderings,
        )


class _Lease:
    def __init__(self):
        self.active = True

    def check(self):
        if not self.active:
            raise RuntimeError("transient fitting object is no longer available")


class SnapshotReference:
    __slots__ = ("_reference", "_lease")

    def __init__(self, reference, lease):
        self._reference = reference
        self._lease = lease

    @property
    def kind(self):
        self._lease.check()
        return self._reference.kind

    @property
    def id(self):
        self._lease.check()
        return self._reference.id

    @property
    def name(self):
        self._lease.check()
        return self._reference.name

    def read(self, parameter_id):
        self._lease.check()
        return self._reference.read(parameter_id)

    def value(self, parameter_id, default=None):
        value = self.read(parameter_id)
        return value.value if value.status == "ready" and value.value is not None else default

    def parameters(self):
        self._lease.check()
        return self._reference.parameters()

    def children(self, collection_id):
        self._lease.check()
        return tuple(SnapshotReference(value, self._lease)
                     for value in self._reference.children(collection_id))


class FitSnapshot(SnapshotReference):
    pass


class DraftEntity:
    __slots__ = ("_draft", "_obj", "_collection")

    def __init__(self, draft, obj, collection):
        self._draft = draft
        self._obj = obj
        self._collection = collection

    def _check(self):
        self._draft._lease.check()

    def _reference(self):
        kinds = {
            "modules": "module", "drones": "drone", "fighters": "fighter",
            "cargo": "cargo", "implants": "implant", "character_implants": "implant",
            "boosters": "booster",
        }
        return self._draft._api._wrap(self._obj, kinds[self._collection._name])

    def read(self, parameter_id):
        self._check()
        return self._reference().read(parameter_id)

    def value(self, parameter_id, default=None):
        result = self.read(parameter_id)
        return result.value if result.status == "ready" and result.value is not None else default

    def parameters(self):
        self._check()
        return self._reference().parameters()

    @property
    def type_id(self):
        self._check()
        return getattr(getattr(self._obj, "item", None), "ID", None)

    @property
    def name(self):
        self._check()
        return getattr(getattr(self._obj, "item", None), "name", "")

    @property
    def group(self):
        self._check()
        return getattr(getattr(getattr(self._obj, "item", None), "group", None), "name", None)

    @property
    def category(self):
        self._check()
        return getattr(getattr(getattr(self._obj, "item", None), "category", None), "name", None)

    @property
    def slot(self):
        self._check()
        slot = getattr(self._obj, "slot", None)
        return getattr(slot, "name", str(slot) if slot is not None else None).lower() if slot is not None else None

    @property
    def amount(self):
        self._check()
        return getattr(self._obj, "amount", 1)

    @amount.setter
    def amount(self, value):
        self._check()
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValueError("amount must be a non-negative integer")
        self._obj.amount = value

    @property
    def active(self):
        self._check()
        return bool(getattr(self._obj, "active", False))

    @active.setter
    def active(self, value):
        self._check()
        if not isinstance(value, bool):
            raise TypeError("active must be boolean")
        if not hasattr(self._obj, "active"):
            raise TypeError("this fitting entity does not have an active state")
        self._obj.active = value

    def replace(self, item):
        self._check()
        item = _item(item)
        if self._collection._name == "modules":
            from eos.saveddata.module import Module
            collection = self._draft._fit.modules
            position = collection.index(self._obj)
            replacement = Module(item)
            collection.replace(position, replacement)
            if replacement not in collection or getattr(replacement, "isInvalid", False):
                raise ValueError("{} is not valid for this fitting collection".format(item.name))
            replacement.owner = self._draft._fit
            self._obj = replacement
            return self
        if self._collection._name == "drones":
            from eos.saveddata.drone import Drone
            collection = self._collection._fit_collection()
            position = collection.index(self._obj)
            replacement = Drone(item)
            replacement.amount = self._obj.amount
            replacement.amountActive = self._obj.amountActive
            replacement.projectionRange = self._obj.projectionRange
            collection[position] = replacement
            if hasattr(replacement, "owner"):
                replacement.owner = self._draft._fit
            self._obj = replacement
            return self
        rebase = getattr(self._obj, "rebase", None)
        if not callable(rebase):
            raise TypeError("this fitting entity cannot be replaced")
        rebase(item)
        if getattr(self._obj, "isInvalid", False):
            raise ValueError("{} is not valid for this fitting collection".format(item.name))
        return self

    def set_state(self, state, clamp=False):
        self._check()
        from eos.const import FittingModuleState
        if not hasattr(self._obj, "state"):
            raise TypeError("this fitting entity does not have a module state")
        states = {value.name.lower(): value for value in FittingModuleState}
        if state not in states:
            raise ValueError("state must be offline, online, active, or overheated")
        proposed = states[state]
        if clamp:
            proposed = self._obj.getMaxState(proposedState=proposed)
        elif not self._obj.isValidState(proposed):
            raise ValueError("{} is not a valid state for {}".format(state, self.name))
        self._obj.state = proposed
        return self

    def set_max_state(self, overheat=False):
        return self.set_state("overheated" if overheat else "active", clamp=True)

    def set_charge(self, item):
        self._check()
        charge = _item(item)
        if not hasattr(self._obj, "isValidCharge") or not self._obj.isValidCharge(charge):
            raise ValueError("{} is not a valid charge for {}".format(charge.name, self.name))
        self._obj.charge = charge
        return self

    def clear_charge(self):
        self._check()
        if not hasattr(self._obj, "charge"):
            raise TypeError("this fitting entity does not accept charges")
        self._obj.charge = None
        return self

    def set_active_amount(self, value):
        self._check()
        if not hasattr(self._obj, "amountActive"):
            raise TypeError("this fitting entity does not have an active amount")
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValueError("active amount must be a non-negative integer")
        self._obj.amountActive = value
        return self

    def set_ability(self, effect_id, active=True):
        self._check()
        abilities = getattr(self._obj, "abilities", None)
        if abilities is None:
            abilities = getattr(self._obj, "sideEffects", None)
        match = next((ability for ability in abilities or ()
                      if getattr(ability, "effectID", None) == effect_id), None)
        if match is None:
            raise ValueError("ability or side effect {} was not found".format(effect_id))
        match.active = bool(active)
        return self

    def set_mutation_value(self, attribute, value):
        self._check()
        mutators = getattr(self._obj, "mutators", None)
        if mutators is None:
            raise TypeError("this fitting entity does not support mutations")
        matches = [mutator for mutator in mutators.values()
                   if str(getattr(getattr(mutator, "attribute", None), "name", "")) == str(attribute)
                   or getattr(getattr(mutator, "attribute", None), "ID", None) == attribute]
        if len(matches) != 1:
            raise ValueError("mutation attribute '{}' was not found".format(attribute))
        matches[0].value = float(value)
        return self

    def set_spool(self, amount, spool_type=None):
        self._check()
        if not hasattr(self._obj, "spoolAmount"):
            raise TypeError("this fitting entity does not support spool settings")
        self._obj.spoolAmount = amount
        if spool_type is not None:
            from eos.const import SpoolType
            types = {value.name.lower(): value for value in SpoolType}
            if spool_type not in types:
                raise ValueError("unknown spool type '{}'".format(spool_type))
            self._obj.spoolType = types[spool_type]
        return self

    def set_rah_pattern(self, em, thermal, kinetic, explosive):
        self._check()
        if not hasattr(self._obj, "rahPatternOverride"):
            raise TypeError("this fitting entity does not support a RAH pattern")
        from eos.utils.stats import DmgTypes
        self._obj.rahPatternOverride = DmgTypes(em=em, thermal=thermal, kinetic=kinetic, explosive=explosive)
        return self


class DraftCollection:
    __slots__ = ("_draft", "_name")

    def __init__(self, draft, name):
        self._draft = draft
        self._name = name

    def _objects(self):
        self._draft._lease.check()
        values = self._fit_collection()
        if self._name == "modules":
            values = tuple(value for value in values if not getattr(value, "isEmpty", False))
        return tuple(values)

    def _fit_collection(self):
        if self._name == "character_implants":
            return self._draft._fit.character.implants
        return getattr(self._draft._fit, self._name)

    def __iter__(self):
        return iter(tuple(DraftEntity(self._draft, value, self) for value in self._objects()))

    def __len__(self):
        return len(self._objects())

    def where(self, **criteria):
        supported = {"type_id", "name", "group", "category", "slot"}
        if set(criteria) - supported:
            raise ValueError("unknown draft selector(s): {}".format(", ".join(sorted(set(criteria) - supported))))
        return tuple(entity for entity in self
                     if all(getattr(entity, key) == value for key, value in criteria.items()))

    def one(self, **criteria):
        matches = self.where(**criteria)
        if len(matches) != 1:
            raise ValueError("expected one {} match; found {}".format(self._name, len(matches)))
        return matches[0]

    def remove(self, entity):
        self._draft._lease.check()
        if (not isinstance(entity, DraftEntity) or
                entity._collection._draft is not self._draft or
                entity._collection._name != self._name):
            raise TypeError("remove() expects an entity from this collection")
        self._fit_collection().remove(entity._obj)

    def add(self, item, amount=None, active_amount=None, active=True):
        self._draft._lease.check()
        item = _item(item)
        from eos.saveddata.booster import Booster
        from eos.saveddata.cargo import Cargo
        from eos.saveddata.drone import Drone
        from eos.saveddata.fighter import Fighter
        from eos.saveddata.implant import Implant
        from eos.saveddata.module import Module
        classes = {"modules": Module, "drones": Drone, "fighters": Fighter, "cargo": Cargo,
                   "implants": Implant, "character_implants": Implant, "boosters": Booster}
        obj = classes[self._name](item)
        if amount is not None and hasattr(obj, "amount"):
            obj.amount = amount
        if active_amount is not None and hasattr(obj, "amountActive"):
            obj.amountActive = active_amount
        if hasattr(obj, "active"):
            obj.active = bool(active)
        collection = self._fit_collection()
        collection.append(obj)
        if obj not in collection:
            raise ValueError("{} could not be added to {}".format(item.name, self._name))
        if hasattr(obj, "owner"):
            obj.owner = self._draft._fit
        return DraftEntity(self._draft, obj, self)


class FitDraft:
    __slots__ = ("_fit", "_api", "_lease")

    COLLECTIONS = ("modules", "drones", "fighters", "cargo", "implants", "character_implants", "boosters")

    def __init__(self, fit, api):
        self._fit = fit
        self._api = api
        self._lease = _Lease()

    def __getattr__(self, name):
        if name in self.COLLECTIONS:
            return DraftCollection(self, name)
        raise AttributeError(name)

    def expire(self):
        self._lease.active = False

    def set_ship(self, item):
        self._lease.check()
        item = _item(item)
        if item.category.name == "Structure":
            from eos.saveddata.citadel import Citadel
            ship = Citadel(item)
        else:
            from eos.saveddata.ship import Ship
            ship = Ship(item)
        self._fit.ship = ship
        return self

    def set_mode(self, item=None):
        self._lease.check()
        mode_item = None if item is None else _item(item)
        self._fit.mode = self._fit.ship.validateModeItem(mode_item, owner=self._fit)
        return self

    def set_character(self, character):
        self._lease.check()
        from copy import deepcopy
        import eos.db
        character_id = character.id if getattr(character, "kind", None) == "character" else character
        with eos.db.sd_lock:
            source = eos.db.getCharacter(character_id)
            if source is None:
                raise ValueError("character was not found")
            copied = deepcopy(source)
            for attribute in ("alphaCloneID", "secStatus"):
                if hasattr(source, attribute):
                    setattr(copied, attribute, getattr(source, attribute))
            for implant in getattr(source, "implants", ()):
                copied.implants.append(deepcopy(implant))
        self._fit.character = copied
        return self

    def set_skill(self, skill, level):
        self._lease.check()
        skill_id = skill.id if getattr(skill, "kind", None) in ("item", "skill") else skill
        self._fit.character.getSkill(skill_id).setLevel(level, ignoreRestrict=True)
        return self

    def set_damage_pattern(self, pattern):
        self._lease.check()
        from copy import deepcopy
        import eos.db
        if pattern is None:
            self._fit.damagePattern = None
            return self
        pattern_id = pattern.id if getattr(pattern, "kind", None) == "damage_pattern" else pattern
        with eos.db.sd_lock:
            source = eos.db.getDamagePattern(pattern_id)
            if source is None:
                raise ValueError("damage pattern was not found")
            copied = deepcopy(source)
        self._fit.damagePattern = copied
        return self

    def set_target_profile(self, profile):
        self._lease.check()
        from copy import deepcopy
        import eos.db
        if profile is None:
            self._fit.targetProfile = None
            return self
        profile_id = profile.id if getattr(profile, "kind", None) == "target_profile" else profile
        with eos.db.sd_lock:
            source = eos.db.getTargetProfile(profile_id)
            if source is None:
                raise ValueError("target profile was not found")
            copied = deepcopy(source)
        self._fit.targetProfile = copied
        return self

    def set_security(self, system=None, pilot=None):
        self._lease.check()
        if system is not None:
            self._fit.systemSecurity = system
        if pilot is not None:
            self._fit.pilotSecurity = float(pilot)
        return self

    def set_implant_location(self, location):
        self._lease.check()
        from eos.const import ImplantLocation
        locations = {value.name.lower(): value for value in ImplantLocation}
        if location not in locations:
            raise ValueError("implant location must be fit or character")
        self._fit.implantLocation = locations[location]
        return self

    def set_factor_reload(self, enabled):
        self._lease.check()
        self._fit.factorReload = bool(enabled)
        return self

    def set_ignore_restrictions(self, enabled):
        self._lease.check()
        self._fit.ignoreRestrictions = bool(enabled)
        return self


def resolve_sweeps(api, spec, max_variants=EXPERIMENT_LIMIT_MAX):
    sweeps = spec.sweeps if isinstance(spec, ProductSweep) else (spec,)
    resolved = []
    for sweep in sweeps:
        if not isinstance(sweep, Sweep):
            raise TypeError("experiment variants must be created with data.sweep() or data.product()")
        if isinstance(sweep.source, Query):
            result = api.execute(sweep.source)
            if result.status != "ready":
                return result
            values = result.rows
        else:
            values = tuple(sweep.source)
        resolved.append((sweep.name, tuple(values)))
    variant_count = 1
    for _name, values in resolved:
        variant_count *= len(values)
        if variant_count > max_variants:
            raise ValueError("experiment expands to {} variants; maximum is {}".format(
                variant_count, max_variants))
    variants = tuple(Variant(tuple(zip((item[0] for item in resolved), combination)))
                     for combination in product(*(item[1] for item in resolved)))
    return variants


def execute_experiment(api, operation, progress=None, cancel=None):
    try:
        variants = resolve_sweeps(api, operation.variants, operation.max_variants)
        if isinstance(variants, QueryResult):
            return variants
        if len(variants) > operation.max_variants:
            raise ValueError("experiment expands to {} variants; maximum is {}".format(
                len(variants), operation.max_variants))
        import eos.db
        # The saved-data session is shared. Capture one detached template under
        # its lock, then perform every variant calculation using only detached
        # copies of that template on the worker thread.
        with eos.db.sd_lock:
            source = _resolve_fit(operation)
            template = clone_fit_for_experiment(source)
        rows = []
        warnings = []
        total = len(variants)
        for index, variant in enumerate(variants):
            if cancel is not None and cancel.is_set():
                return QueryResult("error", error="experiment cancelled", completed_count=index,
                                   total_count=total)
            reference = _variant_reference(variant)
            try:
                fit = clone_fit_for_experiment(template)
                transient_api = api.transient_api()
                draft = FitDraft(fit, transient_api)
                try:
                    operation.configure(draft, variant)
                finally:
                    draft.expire()
                fit.calculateModifiedAttributes()
                lease = _Lease()
                snapshot = FitSnapshot(transient_api._wrap(fit, "fit"), lease)
                try:
                    values = operation.collect(snapshot, variant)
                    row = _result_row(operation.columns, values, reference)
                finally:
                    lease.active = False
            except (KeyboardInterrupt, SystemExit):
                raise
            except Exception as ex:
                warnings.append("variant {}: {}".format(index + 1, ex))
                row = QueryRow(reference, tuple(
                    (column.id, ParameterValue(status="error", unit=column.unit, error=str(ex)))
                    for column in operation.columns))
            rows.append(row)
            completed = index + 1
            if progress is not None and (completed == total or completed % 10 == 0):
                progress(QueryResult("loading", operation.columns, tuple(rows), total,
                                     warnings=tuple(warnings), completed_count=completed))
        rows = _sort_rows(rows, operation.orderings)
        return QueryResult("ready", operation.columns, tuple(rows), total,
                           warnings=tuple(warnings), completed_count=total)
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception as ex:
        return QueryResult("error", error=str(ex))


def _resolve_fit(operation):
    import eos.db
    fits = eos.db.getFitList()
    if operation.fit_id is not None:
        matches = [fit for fit in fits if getattr(fit, "ID", None) == operation.fit_id]
        selector = "ID {}".format(operation.fit_id)
    else:
        requested = operation.fit_name.casefold()
        matches = [fit for fit in fits if str(getattr(fit, "name", "")).casefold() == requested]
        selector = "name '{}'".format(operation.fit_name)
    if not matches:
        raise ValueError("saved fit with {} was not found".format(selector))
    if len(matches) > 1:
        raise ValueError("saved fit name is ambiguous; use a fit ID")
    return matches[0]


def _variant_reference(variant):
    for _name, value in variant.values:
        if isinstance(value, QueryRow) and value.reference is not None:
            return value.reference
        if hasattr(value, "kind"):
            return value
    return None


def _result_row(columns, values, reference):
    if not isinstance(values, dict):
        raise TypeError("collect() must return a mapping")
    expected = {column.id for column in columns}
    if set(values) != expected:
        missing = expected - set(values)
        extra = set(values) - expected
        raise ValueError("collect() columns differ from declaration; missing={}, extra={}".format(
            sorted(missing), sorted(extra)))
    cells = []
    for column in columns:
        value = values[column.id]
        _validate_cell(column, value)
        if not isinstance(value, ParameterValue):
            value = ParameterValue(value, unit=column.unit)
        elif value.unit is None and column.unit is not None:
            value = ParameterValue(value.value, value.status, column.unit, value.error)
        cells.append((column.id, value))
    return QueryRow(reference, tuple(cells))


def _sort_rows(rows, orderings):
    rows = list(rows)
    for column_id, descending, nulls in reversed(orderings):
        def value_key(row):
            value = row.value(column_id)
            return type(value).__name__, value
        present = [row for row in rows if row.value(column_id) is not None]
        missing = [row for row in rows if row.value(column_id) is None]
        present.sort(key=value_key, reverse=descending)
        rows = missing + present if nulls == "first" else present + missing
    return rows
