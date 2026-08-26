from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Tuple


VALUE_STATUSES = frozenset(("ready", "loading", "unavailable", "error"))


@dataclass(frozen=True)
class ParameterInfo:
    id: str
    label: str
    scope: str
    value_type: str
    unit: Optional[str] = None
    description: Optional[str] = None
    asynchronous: bool = False


@dataclass(frozen=True)
class FieldInfo:
    id: str
    label: str
    kinds: Tuple[str, ...]
    value_type: str
    unit: Optional[str] = None
    description: Optional[str] = None
    asynchronous: bool = False
    filterable: bool = True
    sortable: bool = True
    aggregatable: bool = True
    high_is_good: Optional[bool] = None


@dataclass(frozen=True)
class EntityInfo:
    kind: str
    label: str
    top_level: bool = True
    relations: Tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ParameterValue:
    value: Any = None
    status: str = "ready"
    unit: Optional[str] = None
    error: Optional[str] = None

    def __post_init__(self):
        if self.status not in VALUE_STATUSES:
            raise ValueError("invalid parameter status: {}".format(self.status))
        if self.value is not None and not isinstance(self.value, (str, int, float, bool)):
            raise TypeError("parameter values must be primitives or None")


@dataclass(frozen=True)
class QueryColumn:
    id: str
    label: str
    value_type: str = "any"
    unit: Optional[str] = None
    description: Optional[str] = None


@dataclass(frozen=True)
class QueryRow:
    reference: Any
    cells: Tuple[Tuple[str, ParameterValue], ...]

    def read(self, column_id):
        for key, value in self.cells:
            if key == column_id:
                return value
        return ParameterValue(status="unavailable", error="unknown result column '{}'".format(column_id))

    def value(self, column_id, default=None):
        result = self.read(column_id)
        return result.value if result.status == "ready" and result.value is not None else default


@dataclass(frozen=True)
class QueryResult:
    status: str
    columns: Tuple[QueryColumn, ...] = field(default_factory=tuple)
    rows: Tuple[QueryRow, ...] = field(default_factory=tuple)
    total_count: int = 0
    truncated: bool = False
    next_cursor: Optional[int] = None
    warnings: Tuple[str, ...] = field(default_factory=tuple)
    error: Optional[str] = None
    completed_count: int = 0


@dataclass(frozen=True)
class AxisSpec:
    label: Optional[str] = None
    unit: Optional[str] = None
    scale: str = "linear"
    minimum: Optional[float] = None
    maximum: Optional[float] = None


@dataclass(frozen=True)
class ScriptMetadata:
    id: str
    name: str
    version: str
    description: Optional[str] = None
    author: Optional[str] = None


@dataclass
class ScriptCandidate:
    path: str
    source_type: str
    entry_point: Optional[str] = None
    metadata: Optional[ScriptMetadata] = None
    status: str = "valid"
    error: Optional[str] = None
    traceback: Optional[str] = None

    @property
    def id(self):
        return self.metadata.id if self.metadata is not None else None

    @property
    def valid(self):
        return self.status == "valid"


@dataclass(frozen=True)
class ScriptInfo:
    id: str
    name: str
    version: str
    description: Optional[str]
    author: Optional[str]
    source_type: str
    path: str


@dataclass(frozen=True)
class Widget:
    kind: str
    values: Tuple[Any, ...] = field(default_factory=tuple)
    children: Tuple["Widget", ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class WindowSpec:
    script_id: str
    run_id: str
    title: str
    render: Callable
    initial_size: Tuple[int, int] = (1000, 700)


@dataclass
class ScriptSession:
    candidate: ScriptCandidate
    module: Any
    facade: Any
    window: WindowSpec
    namespace: str
    run_id: str
