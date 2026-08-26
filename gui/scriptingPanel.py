from collections import OrderedDict
import hashlib
import traceback

import wx

from gui.bitmap_loader import BitmapLoader
from gui.utils.numberFormatter import formatAmount
from service.scripting.models import ParameterValue
from service.scripting.service import ScriptingService
from service.scripting.widgets import comparison, validate_tree


class WindowState:
    def __init__(self):
        self._values = {}

    def get(self, key, default=None):
        return self._values.get(key, default)

    def set(self, key, value):
        if not isinstance(key, str):
            raise TypeError("state keys must be strings")
        if isinstance(value, list):
            value = tuple(value)
        if isinstance(value, tuple):
            if any(item is not None and not isinstance(item, (str, int, float, bool)) for item in value):
                raise TypeError("state sequence values must be primitive")
        elif value is not None and not isinstance(value, (str, int, float, bool)):
            raise TypeError("state values must be primitive or flat primitive tuples")
        self._values[key] = value


class RenderContext:
    def __init__(self, panel, service, session):
        self._panel = panel
        self._service = service
        self._session = session
        self.data = session.facade.data
        self.state = WindowState()

    @property
    def active_fit(self):
        return self.data.active_fit()

    @property
    def open_fits(self):
        return self.data.open_fits()

    def refresh(self):
        self._panel.request_refresh()

    def ensure_prices(self, references):
        self._service.ensure_prices(references)

    def execute(self, query):
        return self._service.execute_query(query, self._session.run_id)


def _display(value, unit=None):
    if isinstance(value, ParameterValue):
        if value.status != "ready" or value.value is None:
            return "—"
        unit = unit or value.unit
        value = value.value
    if value is None:
        return "—"
    if isinstance(value, float):
        text = formatAmount(value, 4, 0, 9, currency=unit == "ISK")
    else:
        text = str(value)
    return "{} {}".format(text, unit).rstrip() if unit else text


def _expand_visible_tree(tree, root):
    """Expand descendants without expanding a hidden root item."""
    child, cookie = tree.GetFirstChild(root)
    while child.IsOk():
        if tree.ItemHasChildren(child):
            tree.Expand(child)
            _expand_visible_tree(tree, child)
        child, cookie = tree.GetNextChild(root, cookie)


def _reference_target(reference):
    """Resolve a reference through the data facade which created it."""
    return reference._api._object(reference._token)


def _choice_popup_size(content_width, row_height, item_count, min_width, max_height, max_width):
    """Size a selector popup against the display, never its layout parent."""
    width = max(min_width, content_width + 28)
    height = max(row_height + 6, row_height * max(1, item_count) + 6)
    if max_width > 0:
        width = min(width, max_width)
    if max_height > 0:
        height = min(height, max_height)
    return width, height


def _table_visibility_key(columns, explicit=None):
    if explicit is not None:
        return explicit
    digest = hashlib.sha256(repr(tuple(columns)).encode("utf-8")).hexdigest()[:20]
    return "columns-{}".format(digest)


def _normalized_hidden_columns(columns, hidden):
    hidden = set(hidden) if isinstance(hidden, (tuple, list, set, frozenset)) else set()
    return tuple(column for column in columns if column in hidden)


def _sorted_column_choices(entries, sort_field="name", descending=False):
    if sort_field == "enabled":
        by_name = sorted(entries, key=lambda entry: (entry[1].casefold(), entry[0]))
        return tuple(sorted(by_name, key=lambda entry: bool(entry[2]),
                            reverse=bool(descending)))
    return tuple(sorted(entries, key=lambda entry: (entry[1].casefold(), entry[0]),
                        reverse=bool(descending)))


class _ScriptChoicePopup(wx.ComboPopup):
    """Top-level list popup used instead of GTK's parent-clipped wx.Choice."""

    def __init__(self, labels, selection, on_select):
        super().__init__()
        self.labels = tuple(labels)
        self.selection = selection
        self.on_select = on_select
        self.control = None

    def Init(self):
        pass

    def Create(self, parent):
        self.control = wx.ListBox(parent, choices=self.labels,
                                  style=wx.LB_SINGLE | wx.BORDER_SIMPLE)
        if 0 <= self.selection < len(self.labels):
            self.control.SetSelection(self.selection)
        self.control.Bind(wx.EVT_LISTBOX, self._selected)
        return True

    def GetControl(self):
        return self.control

    def SetStringValue(self, value):
        try:
            self.selection = self.labels.index(value)
        except ValueError:
            return
        if self.control is not None:
            self.control.SetSelection(self.selection)

    def GetStringValue(self):
        if 0 <= self.selection < len(self.labels):
            return self.labels[self.selection]
        return ""

    def GetAdjustedSize(self, minWidth, prefHeight, maxHeight):
        del prefHeight
        if self.control is None:
            return wx.Size(minWidth, maxHeight)
        text_width = max((self.control.GetTextExtent(label).width for label in self.labels), default=0)
        row_height = self.control.GetTextExtent("Ag").height + 12
        display_index = wx.Display.GetFromWindow(self.GetComboCtrl())
        display_area = (wx.Display(display_index).GetClientArea()
                        if display_index != wx.NOT_FOUND else wx.GetClientDisplayRect())
        width, height = _choice_popup_size(
            text_width, row_height, len(self.labels), minWidth,
            min(maxHeight, display_area.height) if maxHeight > 0 else display_area.height,
            display_area.width,
        )
        return wx.Size(width, height)

    def _selected(self, event):
        self.selection = event.GetSelection()
        combo = self.GetComboCtrl()
        if combo is not None and 0 <= self.selection < len(self.labels):
            combo.SetText(self.labels[self.selection])
        self.Dismiss()
        self.on_select(self.selection)


class _SearchSelectDialog(wx.Dialog):
    """Resizable, display-sized catalog selector with incremental filtering."""

    def __init__(self, parent, title, options, current, placeholder):
        super().__init__(parent, title=title, style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
                         size=(720, 560))
        self.options = tuple(options)
        self.visible = []
        self.value = current
        outer = wx.BoxSizer(wx.VERTICAL)
        self.search = wx.SearchCtrl(self, style=wx.TE_PROCESS_ENTER)
        self.search.SetDescriptiveText(str(placeholder))
        self.list = wx.ListBox(self, style=wx.LB_SINGLE | wx.BORDER_SIMPLE)
        buttons = self.CreateSeparatedButtonSizer(wx.OK | wx.CANCEL)
        outer.Add(self.search, 0, wx.EXPAND | wx.ALL, 8)
        outer.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        if buttons is not None:
            outer.Add(buttons, 0, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(outer)
        self.search.Bind(wx.EVT_TEXT, self._filter)
        self.search.Bind(wx.EVT_TEXT_ENTER, self._accept)
        self.list.Bind(wx.EVT_LISTBOX_DCLICK, self._accept)
        self.Bind(wx.EVT_BUTTON, self._accept, id=wx.ID_OK)
        self._populate("")
        self.CentreOnParent()

    def _populate(self, text):
        needle = text.casefold().strip()
        self.visible = [option for option in self.options if needle in option[1].casefold()]
        self.list.Set(self.visible and [option[1] for option in self.visible] or [])
        selected = next((index for index, option in enumerate(self.visible)
                         if option[0] == self.value), wx.NOT_FOUND)
        if selected != wx.NOT_FOUND:
            self.list.SetSelection(selected)
            self.list.EnsureVisible(selected)
        elif self.visible:
            self.list.SetSelection(0)

    def _filter(self, event):
        self._populate(event.GetString())

    def _accept(self, _event):
        selected = self.list.GetSelection()
        if selected != wx.NOT_FOUND:
            self.value = self.visible[selected][0]
            self.EndModal(wx.ID_OK)


class _ColumnVisibilityDialog(wx.Dialog):
    """Manage visible table columns without changing their table order."""

    def __init__(self, parent, columns, visible):
        super().__init__(parent, title="Visible columns",
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
                         size=(600, 520))
        self.columns = tuple(columns)
        self.enabled = set(visible)
        self.sort_field = "name"
        self.descending = False
        self.rows = ()
        self._updating = False

        outer = wx.BoxSizer(wx.VERTICAL)
        explanation = wx.StaticText(
            self, label="Check the columns to display. Click a heading to sort the list.")
        self.list = wx.ListCtrl(
            self, style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_SIMPLE)
        self.list.EnableCheckBoxes(True)
        self.list.InsertColumn(0, "Column name")
        self.list.InsertColumn(1, "Enabled")

        buttons = wx.StdDialogButtonSizer()
        self.apply_button = wx.Button(self, wx.ID_OK, "Apply")
        cancel = wx.Button(self, wx.ID_CANCEL)
        buttons.AddButton(self.apply_button)
        buttons.AddButton(cancel)
        buttons.Realize()

        outer.Add(explanation, 0, wx.EXPAND | wx.ALL, 8)
        outer.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        outer.Add(buttons, 0, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(outer)

        self.list.Bind(wx.EVT_LIST_COL_CLICK, self._sort)
        self.list.Bind(wx.EVT_LIST_ITEM_CHECKED, self._checked)
        self.list.Bind(wx.EVT_LIST_ITEM_UNCHECKED, self._checked)
        self._populate()
        self.CentreOnParent()

    @property
    def visible_columns(self):
        return tuple(column_id for column_id, _label in self.columns
                     if column_id in self.enabled)

    def _populate(self):
        entries = tuple((column_id, label, column_id in self.enabled)
                        for column_id, label in self.columns)
        self.rows = _sorted_column_choices(entries, self.sort_field, self.descending)
        self._updating = True
        try:
            self.list.DeleteAllItems()
            for index, (column_id, label, enabled) in enumerate(self.rows):
                self.list.InsertItem(index, label)
                self.list.SetItem(index, 1, "Enabled" if enabled else "Disabled")
                self.list.SetItemData(index, index)
                self.list.CheckItem(index, enabled)
            self.list.SetColumnWidth(0, wx.LIST_AUTOSIZE_USEHEADER)
            self.list.SetColumnWidth(1, wx.LIST_AUTOSIZE_USEHEADER)
        finally:
            self._updating = False
        self.apply_button.Enable(bool(self.enabled))

    def _sort(self, event):
        requested = "name" if event.GetColumn() == 0 else "enabled"
        if requested == self.sort_field:
            self.descending = not self.descending
        else:
            self.sort_field = requested
            self.descending = False
        self._populate()

    def _checked(self, event):
        if self._updating or not 0 <= event.GetIndex() < len(self.rows):
            return
        column_id = self.rows[event.GetIndex()][0]
        if self.list.IsItemChecked(event.GetIndex()):
            self.enabled.add(column_id)
        else:
            self.enabled.discard(column_id)
        if self.sort_field == "enabled":
            self._populate()
        else:
            self.list.SetItem(event.GetIndex(), 1,
                              "Enabled" if column_id in self.enabled else "Disabled")
            self.apply_button.Enable(bool(self.enabled))


class ScriptPanel(wx.ScrolledWindow):
    ICONS = frozenset(("ship", "turret", "droneDPS", "volley", "capacitorInfo", "maxVelocity", "totalPrice"))

    def __init__(self, parent, session, lazy=False):
        super().__init__(parent)
        self.session = session
        self.descriptor = session.window
        self.service = ScriptingService.getInstance()
        self.context = RenderContext(self, self.service, session)
        self.SetScrollRate(5, 5)
        self.SetSizer(wx.BoxSizer(wx.VERTICAL))
        self.dirty = True
        self.lazy = lazy
        self._refresh_pending = False
        self.service.subscribe(self.mark_dirty)
        self.Bind(wx.EVT_WINDOW_DESTROY, self._destroyed)
        if not lazy:
            self.refresh()

    def _destroyed(self, event):
        # Child-window destroy events propagate to this handler while a panel is
        # being rebuilt. Only the panel's own destruction ends its subscription.
        if event.GetEventObject() is self:
            self.service.unsubscribe(self.mark_dirty)
        event.Skip()

    def mark_dirty(self):
        self.dirty = True
        if not self.lazy or self.IsShownOnScreen():
            self.request_refresh()

    def request_refresh(self):
        self.dirty = True
        if self._refresh_pending:
            return
        self._refresh_pending = True
        wx.CallAfter(self._run_scheduled_refresh)

    def _run_scheduled_refresh(self):
        self._refresh_pending = False
        if not self.lazy or self.IsShownOnScreen():
            self.refresh()

    def refresh(self):
        if not self.dirty:
            return
        self.dirty = False
        self.GetSizer().Clear(True)
        try:
            widget = validate_tree(self.descriptor.render(self.context))
            self._render(widget, self.GetSizer(), self)
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception:
            self.descriptor_error("Unable to render this script window.", traceback.format_exc())
        self.Layout()
        self.FitInside()

    def descriptor_error(self, message, detail):
        self.session.facade.log.error("Window failed:\n{}", detail)
        self.GetSizer().Add(wx.StaticText(self, wx.ID_ANY, message), 0, wx.ALL, 6)

    def _render(self, widget, sizer, parent):
        if widget.kind in ("column", "row", "group"):
            if widget.kind == "group":
                child_sizer = wx.StaticBoxSizer(wx.VERTICAL, parent, widget.values[0])
            else:
                child_sizer = wx.BoxSizer(wx.VERTICAL if widget.kind == "column" else wx.HORIZONTAL)
            for child in widget.children:
                self._render(child, child_sizer, parent)
            sizer.Add(child_sizer, 0, wx.EXPAND | wx.ALL, 3)
            return
        if widget.kind == "text":
            sizer.Add(wx.StaticText(parent, wx.ID_ANY, str(widget.values[0])), 0, wx.ALL, 3)
        elif widget.kind == "separator":
            sizer.Add(wx.StaticLine(parent), 0, wx.EXPAND | wx.ALL, 3)
        elif widget.kind == "stat":
            label, value, unit, tooltip, icon = widget.values
            row = wx.BoxSizer(wx.HORIZONTAL)
            if icon in self.ICONS:
                for suffix in ("_small", "_big"):
                    try:
                        bitmap = BitmapLoader.getStaticBitmap(icon + suffix, parent, "gui")
                        if bitmap is None:
                            continue
                        row.Add(bitmap, 0, wx.RIGHT, 4)
                        break
                    except Exception:
                        continue
            row.Add(wx.StaticText(parent, wx.ID_ANY, "{}: ".format(label)), 1, wx.RIGHT, 3)
            value_label = wx.StaticText(parent, wx.ID_ANY, _display(value, unit))
            if tooltip:
                value_label.SetToolTip(str(tooltip))
            row.Add(value_label, 0)
            sizer.Add(row, 0, wx.EXPAND | wx.ALL, 3)
        elif widget.kind == "compare":
            label, left, right, unit = widget.values
            details = comparison(left, right)
            if details is None:
                text = "{}: —".format(label)
            elif "equal" in details:
                text = "{}: {} {} {}".format(label, _display(left), "=" if details["equal"] else "≠", _display(right))
            else:
                delta = _display(details["delta"], unit)
                percent = "—" if details["percent"] is None else "{:+.2f}%".format(details["percent"])
                text = "{}: {} | {} | Δ {} ({})".format(label, _display(left, unit), _display(right, unit), delta, percent)
            sizer.Add(wx.StaticText(parent, wx.ID_ANY, text), 0, wx.ALL, 3)
        elif widget.kind == "table":
            columns, rows = widget.values
            grid = wx.FlexGridSizer(len(columns), 3, 8)
            for column in columns:
                heading = wx.StaticText(parent, wx.ID_ANY, column)
                heading.SetFont(heading.GetFont().Bold())
                grid.Add(heading)
            for row in rows:
                for value in row:
                    grid.Add(wx.StaticText(parent, wx.ID_ANY, _display(value)))
            sizer.Add(grid, 0, wx.EXPAND | wx.ALL, 3)
        elif widget.kind == "data_table":
            self._render_data_table(widget, sizer, parent)
        elif widget.kind == "tree":
            self._render_tree(widget, sizer, parent)
        elif widget.kind == "gauge":
            label, value, minimum, maximum, unit = widget.values
            ready = value.value if isinstance(value, ParameterValue) and value.status == "ready" else value
            row = wx.BoxSizer(wx.HORIZONTAL)
            row.Add(wx.StaticText(parent, wx.ID_ANY, "{}: ".format(label)), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
            gauge = wx.Gauge(parent, range=1000)
            if isinstance(ready, (int, float)):
                position = max(0, min(1000, int((ready - minimum) / (maximum - minimum) * 1000)))
                gauge.SetValue(position)
            row.Add(gauge, 1, wx.RIGHT, 4)
            row.Add(wx.StaticText(parent, wx.ID_ANY, _display(value, unit)), 0, wx.ALIGN_CENTER_VERTICAL)
            sizer.Add(row, 0, wx.EXPAND | wx.ALL, 3)
        elif widget.kind == "progress":
            result, label = widget.values
            total = max(0, int(result.total_count))
            completed = max(0, min(total, int(result.completed_count))) if total else 0
            row = wx.BoxSizer(wx.HORIZONTAL)
            if label:
                row.Add(wx.StaticText(parent, wx.ID_ANY, str(label)), 0,
                        wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
            gauge = wx.Gauge(parent, range=max(1, total))
            gauge.SetValue(completed)
            row.Add(gauge, 1, wx.RIGHT, 4)
            row.Add(wx.StaticText(parent, wx.ID_ANY, "{} / {}".format(completed, total)), 0,
                    wx.ALIGN_CENTER_VERTICAL)
            sizer.Add(row, 0, wx.EXPAND | wx.ALL, 3)
        elif widget.kind == "chart":
            self._render_chart(widget, sizer, parent)
        elif widget.kind == "select":
            key, label, options, default = widget.values
            row = wx.BoxSizer(wx.HORIZONTAL)
            row.Add(wx.StaticText(parent, wx.ID_ANY, label), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
            values = [option[0] for option in options]
            labels = [option[1] for option in options]
            current = self.context.state.get(key, default)
            selection = values.index(current) if current in values else wx.NOT_FOUND

            def changed(selected, state_key=key, option_values=values):
                try:
                    if not 0 <= selected < len(option_values):
                        return
                    self.context.state.set(state_key, option_values[selected])
                    self.request_refresh()
                except Exception:
                    self.GetSizer().Clear(True)
                    self.descriptor_error("Script control failed.", traceback.format_exc())
                    self.Layout()

            control = wx.ComboCtrl(parent, style=wx.CB_READONLY)
            popup = _ScriptChoicePopup(labels, selection, changed)
            control.SetPopupControl(popup)
            control.SetPopupMaxHeight(10000)
            if selection != wx.NOT_FOUND:
                control.SetText(labels[selection])
            row.Add(control, 1)
            sizer.Add(row, 0, wx.EXPAND | wx.ALL, 3)
        elif widget.kind == "search_select":
            key, label, options, default, placeholder = widget.values
            values = dict(options)
            current = self.context.state.get(key, default)
            row = wx.BoxSizer(wx.HORIZONTAL)
            row.Add(wx.StaticText(parent, wx.ID_ANY, label), 0,
                    wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
            display = wx.TextCtrl(parent, value=values.get(current, "No selection"),
                                  style=wx.TE_READONLY)
            choose = wx.Button(parent, label="Choose…")

            def pick(_event, state_key=key, selected=current):
                dialog = _SearchSelectDialog(self, label, options, selected, placeholder)
                try:
                    if dialog.ShowModal() == wx.ID_OK:
                        self.context.state.set(state_key, dialog.value)
                        self.request_refresh()
                finally:
                    dialog.Destroy()

            choose.Bind(wx.EVT_BUTTON, pick)
            row.Add(display, 1, wx.RIGHT, 4)
            row.Add(choose, 0)
            sizer.Add(row, 0, wx.EXPAND | wx.ALL, 3)
        elif widget.kind == "multi_select":
            key, label, options, default, searchable = widget.values
            option_by_value = dict(options)
            current = tuple(value for value in self.context.state.get(key, default)
                            if value in option_by_value)
            selected = set(current)
            box = wx.StaticBoxSizer(wx.VERTICAL, parent, label)
            search = wx.SearchCtrl(parent) if searchable else None
            if search is not None:
                search.SetDescriptiveText("Filter choices…")
                search.SetMinSize((0, -1))
                box.Add(search, 0, wx.EXPAND | wx.ALL, 4)
            choices = wx.CheckListBox(parent, style=wx.LB_EXTENDED | wx.BORDER_SIMPLE)
            choices.SetMinSize((0, 180))
            visible = []

            def populate(needle=""):
                needle = needle.casefold().strip()
                visible[:] = [option for option in options if needle in option[1].casefold()]
                choices.Set([option[1] for option in visible])
                for index, option in enumerate(visible):
                    choices.Check(index, option[0] in selected)

            def store():
                ordered = tuple(value for value, _name in options if value in selected)
                self.context.state.set(key, ordered)

            def toggled(event):
                value = visible[event.GetInt()][0]
                if choices.IsChecked(event.GetInt()):
                    selected.add(value)
                else:
                    selected.discard(value)
                store()

            def filter_choices(event):
                populate(event.GetString())

            def set_all(_event, enabled):
                for value, _name in visible:
                    if enabled:
                        selected.add(value)
                    else:
                        selected.discard(value)
                store()
                populate(search.GetValue() if search is not None else "")

            choices.Bind(wx.EVT_CHECKLISTBOX, toggled)
            if search is not None:
                search.Bind(wx.EVT_TEXT, filter_choices)
            actions = wx.BoxSizer(wx.VERTICAL)
            select_all = wx.Button(parent, label="Select visible")
            clear = wx.Button(parent, label="Clear visible")
            select_all.Bind(wx.EVT_BUTTON, lambda event: set_all(event, True))
            clear.Bind(wx.EVT_BUTTON, lambda event: set_all(event, False))
            actions.Add(select_all, 0, wx.EXPAND | wx.BOTTOM, 3)
            actions.Add(clear, 0, wx.EXPAND)
            populate()
            box.Add(choices, 1, wx.EXPAND | wx.ALL, 4)
            box.Add(actions, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 4)
            horizontal = (isinstance(sizer, wx.BoxSizer) and
                          sizer.GetOrientation() == wx.HORIZONTAL)
            sizer.Add(box, 1 if horizontal else 0, wx.EXPAND | wx.ALL, 3)
        elif widget.kind == "checkbox":
            key, label, default = widget.values
            control = wx.CheckBox(parent, label=label)
            control.SetValue(self.context.state.get(key, default))

            def checked(event, state_key=key):
                self.context.state.set(state_key, event.IsChecked())
                self.request_refresh()

            control.Bind(wx.EVT_CHECKBOX, checked)
            sizer.Add(control, 0, wx.ALL, 3)
        elif widget.kind == "button":
            label, handler = widget.values
            control = wx.Button(parent, label=label)

            def clicked(_event, callback=handler):
                try:
                    callback(self.context)
                except Exception:
                    self.GetSizer().Clear(True)
                    self.descriptor_error("Script action failed.", traceback.format_exc())
                    self.Layout()

            control.Bind(wx.EVT_BUTTON, clicked)
            sizer.Add(control, 0, wx.ALL, 3)

    def _result_message(self, result, parent, sizer):
        if result.status == "error":
            sizer.Add(wx.StaticText(parent, wx.ID_ANY, "Query failed: {}".format(result.error or "unknown error")),
                      0, wx.ALL, 5)
            return True
        if not result.rows:
            message = "Loading…" if result.status == "loading" else "No matching entities."
            sizer.Add(wx.StaticText(parent, wx.ID_ANY, message), 0, wx.ALL, 5)
            return True
        return False

    def _render_data_table(self, widget, sizer, parent):
        result, columns, selection_key, open_details, visibility_key = widget.values
        if self._result_message(result, parent, sizer):
            return
        info = {column.id: column for column in result.columns}
        table_key = _table_visibility_key(columns, visibility_key)
        script_id = self.session.candidate.id
        hidden = set(_normalized_hidden_columns(
            columns, self.service.hidden_table_columns(script_id, table_key, columns)))
        visible_columns = [column for column in columns if column not in hidden]
        if not visible_columns:
            visible_columns[:] = columns[:1]
            hidden = set(columns[1:])
        control = wx.ListCtrl(
            parent, style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_SIMPLE | wx.HSCROLL)

        rows = list(result.rows)

        def populate():
            control.DeleteAllItems()
            for row_index, row in enumerate(rows):
                for column_index, column_id in enumerate(visible_columns):
                    column = info.get(column_id)
                    text = _display(row.read(column_id), column.unit if column else None)
                    if column_index == 0:
                        control.InsertItem(row_index, text)
                    else:
                        control.SetItem(row_index, column_index, text)
                control.SetItemData(row_index, row_index)
            for column_index, column_id in enumerate(visible_columns):
                column = info.get(column_id)
                label = column.label if column else column_id
                control.SetColumnWidth(column_index, wx.LIST_AUTOSIZE)
                content_width = control.GetColumnWidth(column_index)
                header_width = control.GetTextExtent(label).width + 28
                control.SetColumnWidth(column_index, max(header_width, min(content_width, 360)))

        def rebuild_columns():
            while control.GetColumnCount():
                control.DeleteColumn(0)
            for index, column_id in enumerate(visible_columns):
                column = info.get(column_id)
                control.InsertColumn(index, column.label if column else column_id)
            populate()

        def persist_hidden():
            normalized = tuple(column for column in columns if column not in visible_columns)
            try:
                self.service.set_hidden_table_columns(script_id, table_key, normalized)
            except Exception as ex:
                wx.MessageBox(
                    "The column selection was applied, but could not be saved for the next restart:\n{}".format(ex),
                    "Unable to Save Table Columns", wx.OK | wx.ICON_WARNING, self)

        sort_state = {"column": None, "descending": False}

        def sort(event):
            if not 0 <= event.GetColumn() < len(visible_columns):
                return
            column_id = visible_columns[event.GetColumn()]
            descending = sort_state["column"] == column_id and not sort_state["descending"]
            sort_state.update(column=column_id, descending=descending)
            rows.sort(key=lambda row: (row.value(column_id) is None,
                                       type(row.value(column_id)).__name__, row.value(column_id)), reverse=descending)
            populate()

        def selected(event):
            row = rows[event.GetIndex()]
            if event is not None and selection_key and row.reference is not None:
                self.context.state.set(selection_key, row.reference.id)

        def activated(event):
            if open_details:
                self._open_reference(rows[event.GetIndex()].reference)

        def disable_column(column_id):
            if len(visible_columns) <= 1 or column_id not in visible_columns:
                return
            visible_columns.remove(column_id)
            persist_hidden()
            rebuild_columns()

        def manage_columns():
            labels = tuple((column_id, info[column_id].label if column_id in info else column_id)
                           for column_id in columns)
            dialog = _ColumnVisibilityDialog(control, labels, visible_columns)
            try:
                if dialog.ShowModal() != wx.ID_OK:
                    return
                visible_columns[:] = dialog.visible_columns
                persist_hidden()
                rebuild_columns()
            finally:
                dialog.Destroy()

        def header_menu(event):
            index = event.GetColumn()
            if not 0 <= index < len(visible_columns):
                return
            column_id = visible_columns[index]
            column = info.get(column_id)
            label = column.label if column else column_id
            menu = wx.Menu()
            disable_item = menu.Append(wx.ID_ANY, 'Disable "{}"'.format(label))
            enable_item = menu.Append(wx.ID_ANY, "Enable columns…")
            disable_item.Enable(len(visible_columns) > 1)
            menu.Bind(wx.EVT_MENU, lambda _event: disable_column(column_id), disable_item)
            menu.Bind(wx.EVT_MENU, lambda _event: manage_columns(), enable_item)
            try:
                control.PopupMenu(menu)
            finally:
                menu.Destroy()

        control.Bind(wx.EVT_LIST_COL_CLICK, sort)
        control.Bind(wx.EVT_LIST_COL_RIGHT_CLICK, header_menu)
        control.Bind(wx.EVT_LIST_ITEM_SELECTED, selected)
        control.Bind(wx.EVT_LIST_ITEM_ACTIVATED, activated)
        height = min(420, max(100, 28 + len(rows) * 23))
        control.SetMinSize((0, height))
        rebuild_columns()
        sizer.Add(control, 1, wx.EXPAND | wx.ALL, 3)
        if result.truncated:
            sizer.Add(wx.StaticText(parent, wx.ID_ANY, "Showing {} of {} rows.".format(len(rows), result.total_count)),
                      0, wx.LEFT | wx.BOTTOM, 4)

    def _render_tree(self, widget, sizer, parent):
        result, label_field, parent_field, selection_key = widget.values
        if self._result_message(result, parent, sizer):
            return
        tree = wx.TreeCtrl(parent, style=wx.TR_DEFAULT_STYLE | wx.TR_HIDE_ROOT | wx.BORDER_SIMPLE)
        root = tree.AddRoot("root")
        nodes = {}
        pending = list(result.rows)
        while pending:
            progressed = False
            for row in tuple(pending):
                parent_id = row.value(parent_field) if parent_field else None
                if parent_id is not None and parent_id not in nodes:
                    continue
                node = tree.AppendItem(nodes.get(parent_id, root), str(row.value(label_field, row.reference.name if row.reference else "—")))
                nodes[row.reference.id if row.reference else len(nodes)] = node
                tree.SetItemData(node, row.reference)
                pending.remove(row)
                progressed = True
            if not progressed:
                for row in pending:
                    node = tree.AppendItem(root, str(row.value(label_field, "—")))
                    tree.SetItemData(node, row.reference)
                break
        _expand_visible_tree(tree, root)

        def selected(event):
            reference = tree.GetItemData(event.GetItem())
            if selection_key and reference is not None:
                self.context.state.set(selection_key, reference.id)
        tree.Bind(wx.EVT_TREE_SEL_CHANGED, selected)
        tree.SetMinSize((-1, 240))
        sizer.Add(tree, 1, wx.EXPAND | wx.ALL, 3)

    def _render_chart(self, widget, sizer, parent):
        (kind, result, x_field, y_field, series_field, label_field, color_field, size_field,
         x_axis, y_axis, title, tooltip_fields, selection_key, open_details, bins) = widget.values
        if self._result_message(result, parent, sizer):
            return
        try:
            from matplotlib.backends.backend_wxagg import FigureCanvasWxAgg, NavigationToolbar2WxAgg
            from matplotlib.figure import Figure
        except Exception as ex:
            sizer.Add(wx.StaticText(parent, wx.ID_ANY, "Charts are unavailable: {}".format(ex)), 0, wx.ALL, 5)
            return

        available = []
        omitted = 0
        for row in result.rows:
            x = row.value(x_field)
            y = row.value(y_field) if y_field else None
            if not isinstance(x, (int, float, str)) or (y_field and not isinstance(y, (int, float))):
                omitted += 1
                continue
            available.append(row)
        if len(available) > 5000:
            step = max(1, len(available) // 5000)
            available = available[::step][:5000]
            omitted += result.total_count - len(available)
        if not available:
            sizer.Add(wx.StaticText(parent, wx.ID_ANY, "No chartable values are ready."), 0, wx.ALL, 5)
            return

        panel = wx.Panel(parent)
        panel_sizer = wx.BoxSizer(wx.VERTICAL)
        figure = Figure(figsize=(8.5, 5.5) if kind == "hbar" else (6.5, 4.0), tight_layout=True)
        axes = figure.add_subplot(111)
        canvas = FigureCanvasWxAgg(panel, wx.ID_ANY, figure)
        toolbar = NavigationToolbar2WxAgg(canvas)
        panel_sizer.Add(canvas, 1, wx.EXPAND)
        panel_sizer.Add(toolbar, 0, wx.EXPAND)
        panel.SetSizer(panel_sizer)
        panel.SetMinSize((-1, 390))

        groups = OrderedDict()
        for row in available:
            groups.setdefault(str(row.value(series_field, "All")) if series_field else "All", []).append(row)
        artists = []
        hbar_positions = {}
        legend_handles = None
        bar_bottoms = {}
        if kind == "hbar":
            from matplotlib import rcParams
            from matplotlib.patches import Patch

            positions = list(range(len(available)))
            names = [str(row.value(x_field)) for row in available]
            values = [row.value(y_field) for row in available]
            hbar_positions = {id(row): position for position, row in zip(positions, available)}
            colors = None
            if series_field:
                palette = rcParams["axes.prop_cycle"].by_key().get("color", ("C0",))
                if len(groups) <= len(palette):
                    group_colors = palette[:len(groups)]
                else:
                    from matplotlib import colormaps
                    color_map = colormaps["turbo"]
                    divisor = max(1, len(groups) - 1)
                    group_colors = tuple(color_map(index / divisor) for index in range(len(groups)))
                color_by_group = dict(zip(groups, group_colors))
                colors = [color_by_group[str(row.value(series_field, "All"))] for row in available]
                legend_handles = [Patch(facecolor=color, label=name)
                                  for name, color in color_by_group.items()]
            bars = axes.barh(positions, values, color=colors, alpha=0.82)
            axes.set_yticks(positions)
            axes.set_yticklabels(names, fontsize=8)
            for bar, row in zip(bars, available):
                bar.set_picker(True)
                artists.append((bar, (row,)))
        else:
            for group_name, rows in groups.items():
                xs = [row.value(x_field) for row in rows]
                ys = [row.value(y_field) for row in rows] if y_field else []
                label = group_name if series_field else None
                if kind in ("scatter", "bubble"):
                    sizes = [max(12, float(row.value(size_field, 36))) for row in rows] if size_field else 36
                    colors = [row.value(color_field) for row in rows] if color_field and all(
                        isinstance(row.value(color_field), (int, float)) for row in rows) else None
                    artist = axes.scatter(xs, ys, s=sizes, c=colors, label=label, picker=True, alpha=0.82)
                    artists.append((artist, rows))
                elif kind == "line":
                    artist, = axes.plot(xs, ys, marker="o", label=label, picker=5)
                    artists.append((artist, rows))
                elif kind == "step":
                    artist, = axes.step(xs, ys, where="mid", label=label, picker=5)
                    artists.append((artist, rows))
                elif kind == "area":
                    axes.fill_between(xs, ys, alpha=0.35, label=label)
                elif kind in ("bar", "stacked_bar"):
                    bottoms = [bar_bottoms.get(x, 0) for x in xs] if kind == "stacked_bar" else None
                    axes.bar(xs, ys, bottom=bottoms, label=label, alpha=0.82)
                    if kind == "stacked_bar":
                        for x, y, bottom in zip(xs, ys, bottoms):
                            bar_bottoms[x] = bottom + y
                elif kind == "histogram":
                    axes.hist(xs, bins=bins, label=label, alpha=0.7)
                elif kind == "heatmap":
                    x_values = list(OrderedDict.fromkeys(xs))
                    y_values = list(OrderedDict.fromkeys(ys))
                    matrix = [[float("nan") for _ in x_values] for _ in y_values]
                    for row in rows:
                        value = row.value(color_field) if color_field else 1
                        if isinstance(value, (int, float)):
                            matrix[y_values.index(row.value(y_field))][x_values.index(row.value(x_field))] = value
                    axes.imshow(matrix, aspect="auto", origin="lower")
                    axes.set_xticks(range(len(x_values)), [str(value) for value in x_values])
                    axes.set_yticks(range(len(y_values)), [str(value) for value in y_values])

        if title:
            axes.set_title(title)
        if kind == "hbar":
            # x/y describe the dataset consistently with other charts. A
            # horizontal bar chart rotates their physical matplotlib axes.
            self._configure_axis(axes, "x", y_axis, y_field)
            category_label = x_axis.label if x_axis and x_axis.label else x_field
            if x_axis and x_axis.unit:
                category_label = "{} ({})".format(category_label, x_axis.unit)
            axes.set_ylabel(category_label)
            axes.invert_yaxis()
            legend_rows = ((len(groups) + 3) // 4) if series_field else 0
            panel.SetMinSize((900, max(470, len(available) * 24 + 80 + legend_rows * 22)))
        else:
            self._configure_axis(axes, "x", x_axis, x_field)
            self._configure_axis(axes, "y", y_axis, y_field)
        if series_field and kind != "heatmap":
            if kind == "hbar":
                axes.legend(handles=legend_handles, loc="upper center", bbox_to_anchor=(0.5, -0.10),
                            ncol=min(4, len(groups)),
                            title=next((column.label for column in result.columns
                                       if column.id == series_field), series_field))
            else:
                axes.legend()
        axes.grid(True, alpha=0.2)

        annotation = axes.annotate("", xy=(0, 0), xytext=(10, 10), textcoords="offset points",
                                   bbox={"boxstyle": "round", "fc": "w", "alpha": 0.9})
        annotation.set_visible(False)

        def show_row(row, event=None):
            if row is None:
                return
            fields = (label_field,) + tooltip_fields if label_field else tooltip_fields
            text = "\n".join("{}: {}".format(field, _display(row.read(field))) for field in fields)
            if not text and row.reference is not None:
                text = row.reference.name
            annotation.xy = ((row.value(y_field), hbar_positions[id(row)]) if kind == "hbar"
                             else (row.value(x_field), row.value(y_field)))
            annotation.set_text(text)
            annotation.set_visible(True)
            if selection_key and row.reference is not None:
                self.context.state.set(selection_key, row.reference.id)
            if open_details and event is not None and getattr(event.mouseevent, "dblclick", False):
                self._open_reference(row.reference)
            canvas.draw_idle()

        def picked(event):
            match = next(((artist, rows) for artist, rows in artists if artist is event.artist), None)
            if match is None:
                return
            indices = getattr(event, "ind", ())
            show_row(match[1][indices[0] if indices else 0], event)

        def hovered(event):
            if event.inaxes != axes:
                if annotation.get_visible():
                    annotation.set_visible(False)
                    canvas.draw_idle()
                return
            for artist, rows in artists:
                contains, details = artist.contains(event)
                indices = details.get("ind", ()) if contains else ()
                if indices:
                    show_row(rows[indices[0]])
                    return
                if contains and len(rows) == 1:
                    show_row(rows[0])
                    return
            if annotation.get_visible():
                annotation.set_visible(False)
                canvas.draw_idle()

        canvas.mpl_connect("pick_event", picked)
        canvas.mpl_connect("motion_notify_event", hovered)
        sizer.Add(panel, 1, wx.EXPAND | wx.ALL, 3)
        if omitted:
            sizer.Add(wx.StaticText(parent, wx.ID_ANY, "{} rows omitted because values were unavailable or downsampled.".format(omitted)),
                      0, wx.LEFT | wx.BOTTOM, 4)

    @staticmethod
    def _configure_axis(axes, which, spec, fallback):
        if fallback is None:
            return
        label = spec.label if spec and spec.label else fallback
        if spec and spec.unit:
            label = "{} ({})".format(label, spec.unit)
        getattr(axes, "set_{}label".format(which))(label)
        if spec:
            getattr(axes, "set_{}scale".format(which))(spec.scale)
            if spec.minimum is not None or spec.maximum is not None:
                getattr(axes, "set_{}lim".format(which))(spec.minimum, spec.maximum)

    def _open_reference(self, reference):
        if reference is None:
            return
        try:
            obj, kind = _reference_target(reference)
            if kind == "item":
                from gui.itemStats import ItemStatsFrame
                frame = ItemStatsFrame(obj, ("Market", None))
                frame.Show()
        except Exception:
            self.descriptor_error("Unable to open entity details.", traceback.format_exc())
