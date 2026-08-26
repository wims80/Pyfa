import math

from service.scripting.models import AxisSpec, ParameterValue, QueryResult, Widget


PRIMITIVES = (str, int, float, bool, type(None))
CONTAINER_KINDS = frozenset(("column", "row", "group"))
LEAF_KINDS = frozenset(("text", "stat", "compare", "table", "data_table", "tree", "gauge", "chart",
                        "progress", "select", "search_select", "multi_select", "checkbox", "button", "separator"))
CHART_KINDS = frozenset(("scatter", "bubble", "line", "step", "area", "bar", "hbar", "stacked_bar",
                         "histogram", "heatmap"))


def _primitive(value, label="value"):
    if not isinstance(value, PRIMITIVES):
        raise TypeError("{} must be a primitive value".format(label))
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("{} must be finite".format(label))
    return value


def _children(values):
    children = tuple(values)
    if not all(isinstance(child, Widget) for child in children):
        raise TypeError("children must be declarative widgets")
    return children


def validate_tree(widget):
    if not isinstance(widget, Widget):
        raise TypeError("render() must return a declarative widget")
    if widget.kind not in CONTAINER_KINDS | LEAF_KINDS:
        raise ValueError("unknown widget kind '{}'".format(widget.kind))
    if widget.kind not in CONTAINER_KINDS and widget.children:
        raise ValueError("leaf widgets cannot have children")
    for child in widget.children:
        validate_tree(child)
    return widget


def comparison(left, right):
    """Return display-safe comparison details used by the wx renderer and tests."""
    left = left if isinstance(left, ParameterValue) else ParameterValue(left)
    right = right if isinstance(right, ParameterValue) else ParameterValue(right)
    if left.status != "ready" or right.status != "ready" or left.value is None or right.value is None:
        return None
    if isinstance(left.value, bool) or isinstance(right.value, bool):
        if type(left.value) is not type(right.value):
            return None
        return {"equal": left.value == right.value}
    if isinstance(left.value, (int, float)) and isinstance(right.value, (int, float)):
        delta = left.value - right.value
        return {"left": left.value, "right": right.value, "delta": delta,
                "percent": delta / right.value * 100 if right.value != 0 else None}
    if type(left.value) is type(right.value) and isinstance(left.value, str):
        return {"equal": left.value == right.value}
    return None


class WidgetFactories:
    @staticmethod
    def _options(key, label, options, control):
        if not isinstance(key, str) or not key:
            raise ValueError("{} key must be a non-empty string".format(control))
        _primitive(label, "label")
        options = tuple(tuple(option) for option in options)
        if any(len(option) != 2 or not isinstance(option[0], PRIMITIVES) or
               option[0] is None or not isinstance(option[1], str) for option in options):
            raise TypeError("{} options must be (non-None primitive, label) pairs".format(control))
        if len({option[0] for option in options}) != len(options):
            raise ValueError("{} option values must be unique".format(control))
        return options

    def column(self, *children):
        return Widget("column", children=_children(children))

    def row(self, *children):
        return Widget("row", children=_children(children))

    def group(self, title, *children):
        return Widget("group", (_primitive(title, "title"),), _children(children))

    def text(self, text):
        return Widget("text", (_primitive(text, "text"),))

    def stat(self, label, value, unit=None, tooltip=None, icon=None):
        _primitive(label, "label")
        if not isinstance(value, (ParameterValue,) + PRIMITIVES):
            raise TypeError("stat value must be primitive or ParameterValue")
        for item, name in ((unit, "unit"), (tooltip, "tooltip"), (icon, "icon")):
            _primitive(item, name)
        return Widget("stat", (label, value, unit, tooltip, icon))

    def compare(self, label, left, right, unit=None):
        _primitive(label, "label")
        if not isinstance(left, (ParameterValue,) + PRIMITIVES) or not isinstance(right, (ParameterValue,) + PRIMITIVES):
            raise TypeError("comparison values must be primitive or ParameterValue")
        _primitive(unit, "unit")
        return Widget("compare", (label, left, right, unit))

    def table(self, columns, rows):
        columns = tuple(columns)
        rows = tuple(tuple(row) for row in rows)
        if not columns or not all(isinstance(column, str) for column in columns):
            raise TypeError("table columns must be non-empty strings")
        if any(len(row) != len(columns) for row in rows):
            raise ValueError("table rows must match the number of columns")
        for row in rows:
            for value in row:
                if not isinstance(value, (ParameterValue,) + PRIMITIVES):
                    raise TypeError("table cells must be primitives or ParameterValue")
        return Widget("table", (columns, rows))

    def data_table(self, result, columns=None, selection_key=None, open_details=False,
                   column_visibility_key=None):
        if not isinstance(result, QueryResult):
            raise TypeError("data_table result must come from context.execute()")
        columns = tuple(columns) if columns is not None else tuple(column.id for column in result.columns)
        if not all(isinstance(column, str) and column for column in columns):
            raise TypeError("data_table columns must be field ids")
        if selection_key is not None and (not isinstance(selection_key, str) or not selection_key):
            raise TypeError("selection_key must be a non-empty string")
        if column_visibility_key is not None and (
                not isinstance(column_visibility_key, str) or not column_visibility_key):
            raise TypeError("column_visibility_key must be a non-empty string")
        return Widget("data_table", (
            result, columns, selection_key, bool(open_details), column_visibility_key))

    def tree(self, result, label="identity.name", parent=None, selection_key=None):
        if not isinstance(result, QueryResult):
            raise TypeError("tree result must come from context.execute()")
        for value, name in ((label, "label"), (parent, "parent"), (selection_key, "selection_key")):
            if value is not None and (not isinstance(value, str) or not value):
                raise TypeError("{} must be a non-empty field id".format(name))
        return Widget("tree", (result, label, parent, selection_key))

    def gauge(self, label, value, minimum=0, maximum=100, unit=None):
        _primitive(label, "label")
        if not isinstance(value, (ParameterValue,) + PRIMITIVES):
            raise TypeError("gauge value must be primitive or ParameterValue")
        if not isinstance(minimum, (int, float)) or not isinstance(maximum, (int, float)) or maximum <= minimum:
            raise ValueError("gauge maximum must be greater than minimum")
        _primitive(unit, "unit")
        return Widget("gauge", (label, value, minimum, maximum, unit))

    def progress(self, result, label=None):
        if not isinstance(result, QueryResult):
            raise TypeError("progress result must come from context.execute()")
        _primitive(label, "label")
        return Widget("progress", (result, label))

    def axis(self, label=None, unit=None, scale="linear", minimum=None, maximum=None):
        if scale not in ("linear", "log", "symlog"):
            raise ValueError("axis scale must be linear, log, or symlog")
        for value, name in ((label, "label"), (unit, "unit"), (minimum, "minimum"), (maximum, "maximum")):
            _primitive(value, name)
        return AxisSpec(label, unit, scale, minimum, maximum)

    def chart(self, kind, result, x, y=None, series=None, label=None, color=None, size=None,
              x_axis=None, y_axis=None, title=None, tooltip=None, selection_key=None, open_details=False, bins=20):
        if kind not in CHART_KINDS:
            raise ValueError("unknown chart kind '{}'".format(kind))
        if not isinstance(result, QueryResult):
            raise TypeError("chart result must come from context.execute()")
        for value, name in ((x, "x"), (y, "y"), (series, "series"), (label, "label"), (color, "color"),
                            (size, "size"), (title, "title"), (selection_key, "selection_key")):
            if value is not None and not isinstance(value, str):
                raise TypeError("{} must be a field id or string".format(name))
        if kind not in ("histogram",) and y is None:
            raise ValueError("{} charts require a y field".format(kind))
        if x_axis is not None and not isinstance(x_axis, AxisSpec):
            raise TypeError("x_axis must be created with ui.axis()")
        if y_axis is not None and not isinstance(y_axis, AxisSpec):
            raise TypeError("y_axis must be created with ui.axis()")
        tooltip = tuple(tooltip or ())
        if not all(isinstance(item, str) for item in tooltip):
            raise TypeError("tooltip must contain field ids")
        if not isinstance(bins, int) or not 1 <= bins <= 200:
            raise ValueError("bins must be between 1 and 200")
        return Widget("chart", (kind, result, x, y, series, label, color, size, x_axis, y_axis,
                                 title, tooltip, selection_key, bool(open_details), bins))

    def select(self, key, label, options, default=None):
        options = self._options(key, label, options, "select")
        if default is not None and default not in tuple(option[0] for option in options):
            raise ValueError("select default must be one of the option values")
        return Widget("select", (key, label, options, default))

    def search_select(self, key, label, options, default=None, placeholder="Search…"):
        options = self._options(key, label, options, "search_select")
        if default is not None and default not in tuple(option[0] for option in options):
            raise ValueError("search_select default must be one of the option values")
        _primitive(placeholder, "placeholder")
        return Widget("search_select", (key, label, options, default, placeholder))

    def multi_select(self, key, label, options, default=(), searchable=True):
        options = self._options(key, label, options, "multi_select")
        try:
            default = tuple(default)
        except TypeError:
            raise TypeError("multi_select default must be an iterable of option values")
        values = {option[0] for option in options}
        if len(set(default)) != len(default) or any(value not in values for value in default):
            raise ValueError("multi_select defaults must be unique option values")
        if not isinstance(searchable, bool):
            raise TypeError("multi_select searchable must be boolean")
        return Widget("multi_select", (key, label, options, default, searchable))

    def checkbox(self, key, label, default=False):
        if not isinstance(key, str) or not key or not isinstance(default, bool):
            raise TypeError("checkbox requires a non-empty key and boolean default")
        _primitive(label, "label")
        return Widget("checkbox", (key, label, default))

    def button(self, label, handler):
        _primitive(label, "label")
        if not callable(handler):
            raise TypeError("button handler must be callable")
        return Widget("button", (label, handler))

    def separator(self):
        return Widget("separator")
