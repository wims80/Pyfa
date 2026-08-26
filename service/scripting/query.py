from dataclasses import dataclass, field, replace
import math
from statistics import median

from service.scripting.models import ParameterValue


QUERY_LIMIT_DEFAULT = 1000
QUERY_LIMIT_MAX = 10000
AGGREGATES = frozenset(("count", "sum", "min", "max", "mean", "median", "percentile"))


def _as_expression(value):
    return value if isinstance(value, Expression) else Expression("literal", (value,))


@dataclass(frozen=True, eq=False)
class Expression:
    op: str
    args: tuple = field(default_factory=tuple)

    def eq(self, value):
        return Expression("eq", (self, _as_expression(value)))

    def ne(self, value):
        return Expression("ne", (self, _as_expression(value)))

    def lt(self, value):
        return Expression("lt", (self, _as_expression(value)))

    def le(self, value):
        return Expression("le", (self, _as_expression(value)))

    def gt(self, value):
        return Expression("gt", (self, _as_expression(value)))

    def ge(self, value):
        return Expression("ge", (self, _as_expression(value)))

    def between(self, low, high):
        return self.ge(low) & self.le(high)

    def one_of(self, values):
        return Expression("one_of", (self, tuple(values)))

    def contains(self, value, case_sensitive=False):
        return Expression("contains", (self, _as_expression(value), bool(case_sensitive)))

    def starts_with(self, value, case_sensitive=False):
        return Expression("starts_with", (self, _as_expression(value), bool(case_sensitive)))

    def is_null(self):
        return Expression("is_null", (self,))

    def coalesce(self, value):
        return Expression("coalesce", (self, _as_expression(value)))

    def absolute(self):
        return Expression("abs", (self,))

    def rounded(self, digits=0):
        return Expression("round", (self, int(digits)))

    def __and__(self, other):
        return Expression("and", (self, _as_expression(other)))

    def __or__(self, other):
        return Expression("or", (self, _as_expression(other)))

    def __invert__(self):
        return Expression("not", (self,))

    def __add__(self, other):
        return Expression("add", (self, _as_expression(other)))

    def __sub__(self, other):
        return Expression("sub", (self, _as_expression(other)))

    def __mul__(self, other):
        return Expression("mul", (self, _as_expression(other)))

    def __truediv__(self, other):
        return Expression("div", (self, _as_expression(other)))

    def __pow__(self, other):
        return Expression("pow", (self, _as_expression(other)))

    def fields(self):
        if self.op == "field":
            return frozenset((self.args[0],))
        found = set()
        for arg in self.args:
            if isinstance(arg, Expression):
                found.update(arg.fields())
        return frozenset(found)

    def evaluate(self, getter):
        if self.op == "literal":
            return ParameterValue(self.args[0])
        if self.op == "field":
            return getter(self.args[0])
        values = [arg.evaluate(getter) if isinstance(arg, Expression) else arg for arg in self.args]
        for value in values:
            if isinstance(value, ParameterValue) and value.status != "ready":
                return value
        raw = [value.value if isinstance(value, ParameterValue) else value for value in values]
        try:
            return ParameterValue(_evaluate_operator(self.op, raw))
        except ZeroDivisionError:
            return ParameterValue(status="unavailable", error="division by zero")
        except (TypeError, ValueError, OverflowError) as ex:
            return ParameterValue(status="unavailable", error=str(ex))


class Field(Expression):
    def __init__(self, field_id):
        if not isinstance(field_id, str) or not field_id:
            raise ValueError("field id must be a non-empty string")
        super().__init__("field", (field_id,))

    @property
    def id(self):
        return self.args[0]


def _evaluate_operator(op, values):
    if op == "eq": return values[0] == values[1]
    if op == "ne": return values[0] != values[1]
    if op == "lt": return values[0] is not None and values[0] < values[1]
    if op == "le": return values[0] is not None and values[0] <= values[1]
    if op == "gt": return values[0] is not None and values[0] > values[1]
    if op == "ge": return values[0] is not None and values[0] >= values[1]
    if op == "one_of": return values[0] in values[1]
    if op in ("contains", "starts_with"):
        left, right, case_sensitive = values
        if left is None:
            return False
        left, right = str(left), str(right)
        if not case_sensitive:
            left, right = left.casefold(), right.casefold()
        return right in left if op == "contains" else left.startswith(right)
    if op == "is_null": return values[0] is None
    if op == "coalesce": return values[0] if values[0] is not None else values[1]
    if op == "abs": return abs(values[0])
    if op == "round": return round(values[0], values[1])
    if op == "and": return bool(values[0]) and bool(values[1])
    if op == "or": return bool(values[0]) or bool(values[1])
    if op == "not": return not bool(values[0])
    if op == "add": return values[0] + values[1]
    if op == "sub": return values[0] - values[1]
    if op == "mul": return values[0] * values[1]
    if op == "div": return values[0] / values[1]
    if op == "pow": return math.pow(values[0], values[1])
    raise ValueError("unknown expression operator '{}'".format(op))


@dataclass(frozen=True)
class DerivedColumn:
    id: str
    expression: Expression
    label: str
    unit: str = None


@dataclass(frozen=True)
class Aggregate:
    id: str
    function: str
    field_id: str = None
    percentile: float = None


@dataclass(frozen=True)
class Query:
    kind: str
    root_kind: str = None
    traversals: tuple = field(default_factory=tuple)
    filters: tuple = field(default_factory=tuple)
    derived: tuple = field(default_factory=tuple)
    selections: tuple = field(default_factory=tuple)
    orderings: tuple = field(default_factory=tuple)
    groups: tuple = field(default_factory=tuple)
    aggregates: tuple = field(default_factory=tuple)
    row_limit: int = QUERY_LIMIT_DEFAULT
    offset: int = 0

    def traverse(self, relation_id, target_kind):
        if not isinstance(relation_id, str) or not relation_id or not isinstance(target_kind, str) or not target_kind:
            raise TypeError("traverse() expects a relation id and target kind")
        return replace(self, kind=target_kind, root_kind=self.root_kind or self.kind,
                       traversals=self.traversals + ((relation_id, target_kind),))

    def where(self, *expressions):
        if not expressions or not all(isinstance(item, Expression) for item in expressions):
            raise TypeError("where() expects one or more expressions")
        return replace(self, filters=self.filters + tuple(expressions))

    def derive(self, column_id, expression, label=None, unit=None):
        if not isinstance(column_id, str) or not column_id or not isinstance(expression, Expression):
            raise TypeError("derive() expects an id and expression")
        if column_id in {item.id for item in self.derived}:
            raise ValueError("duplicate derived column '{}'".format(column_id))
        spec = DerivedColumn(column_id, expression, label or column_id.replace("_", " ").title(), unit)
        return replace(self, derived=self.derived + (spec,))

    def select(self, *field_ids):
        if not field_ids or not all(isinstance(item, str) and item for item in field_ids):
            raise TypeError("select() expects field ids")
        return replace(self, selections=tuple(field_ids))

    def order_by(self, field_id, descending=False, nulls="last"):
        if nulls not in ("first", "last"):
            raise ValueError("nulls must be 'first' or 'last'")
        return replace(self, orderings=self.orderings + ((field_id, bool(descending), nulls),))

    def group_by(self, *field_ids):
        return replace(self, groups=tuple(field_ids))

    def aggregate(self, column_id, function, field_id=None, percentile=None):
        if function not in AGGREGATES:
            raise ValueError("unknown aggregate '{}'".format(function))
        if function != "count" and not field_id:
            raise ValueError("{} requires a field id".format(function))
        if function == "percentile" and (percentile is None or not 0 <= percentile <= 100):
            raise ValueError("percentile must be between 0 and 100")
        item = Aggregate(column_id, function, field_id, percentile)
        return replace(self, aggregates=self.aggregates + (item,))

    def limit(self, amount):
        if not isinstance(amount, int) or isinstance(amount, bool) or not 1 <= amount <= QUERY_LIMIT_MAX:
            raise ValueError("query limit must be between 1 and {}".format(QUERY_LIMIT_MAX))
        return replace(self, row_limit=amount)

    def page(self, size=QUERY_LIMIT_DEFAULT, cursor=None):
        cursor = 0 if cursor is None else cursor
        if not isinstance(cursor, int) or cursor < 0:
            raise ValueError("cursor must be a non-negative integer")
        return self.limit(size)._replace_offset(cursor)

    def _replace_offset(self, offset):
        return replace(self, offset=offset)

    def required_fields(self):
        result = set(self.selections) | set(self.groups)
        result.update(item[0] for item in self.orderings)
        result.update(item.field_id for item in self.aggregates if item.field_id)
        for expression in self.filters:
            result.update(expression.fields())
        for derived in self.derived:
            result.update(derived.expression.fields())
        return frozenset(result)


def aggregate_value(function, values, percentile=None):
    values = [value for value in values if value is not None]
    if function == "count": return len(values)
    if not values: return None
    if function == "sum": return sum(values)
    if function == "min": return min(values)
    if function == "max": return max(values)
    if function == "mean": return sum(values) / len(values)
    if function == "median": return median(values)
    if function == "percentile":
        ordered = sorted(values)
        position = (len(ordered) - 1) * percentile / 100
        low, high = int(math.floor(position)), int(math.ceil(position))
        return ordered[low] if low == high else ordered[low] + (ordered[high] - ordered[low]) * (position - low)
    raise ValueError("unknown aggregate '{}'".format(function))
