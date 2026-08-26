import inspect
from pathlib import Path
import re
import types

import pytest

from gui.scriptingDocumentation import DOCUMENT_PATHS, read_scripting_document
from gui.scriptingPanel import (
    ScriptPanel, _choice_popup_size, _expand_visible_tree, _normalized_hidden_columns,
    _reference_target, _sorted_column_choices, _table_visibility_key,
)
from scripts.generate_scripting_reference import OUTPUT, UI_METHODS, render
from service.scripting.data import DataAPI
from service.scripting.models import AxisSpec
from service.scripting.service import ScriptingService
from service.scripting.widgets import CHART_KINDS, CONTAINER_KINDS, LEAF_KINDS, WidgetFactories


ROOT = Path(__file__).resolve().parents[2]


def _walk(widget):
    yield widget
    for child in widget.children:
        yield from _walk(child)


class _State:
    def __init__(self):
        self.values = {}

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, value):
        self.values[key] = value


class _Context:
    def __init__(self):
        self.state = _State()

    def refresh(self):
        pass


class _TreeItem:
    def __init__(self, name, children=()):
        self.name = name
        self.children = tuple(children)

    def IsOk(self):
        return True


class _Tree:
    def __init__(self):
        self.expanded = []

    def GetFirstChild(self, item):
        return (item.children[0], 1) if item.children else (_InvalidTreeItem(), 0)

    def GetNextChild(self, item, cookie):
        return (item.children[cookie], cookie + 1) if cookie < len(item.children) else (_InvalidTreeItem(), cookie)

    def ItemHasChildren(self, item):
        return bool(item.children)

    def Expand(self, item):
        self.expanded.append(item.name)


class _InvalidTreeItem:
    def IsOk(self):
        return False


def test_tree_expansion_skips_hidden_root_and_expands_visible_branches():
    root = _TreeItem("hidden root", (_TreeItem("branch", (_TreeItem("leaf"),)), _TreeItem("leaf")))
    tree = _Tree()
    _expand_visible_tree(tree, root)
    assert tree.expanded == ["branch"]


def test_reference_details_use_the_originating_data_facade():
    first_api = DataAPI()
    second_api = DataAPI()
    first = types.SimpleNamespace(ID=1, name="first")
    second = types.SimpleNamespace(ID=2, name="second")
    first_api._wrap(first, "item")
    reference = second_api._wrap(second, "item")
    assert _reference_target(reference) == (second, "item")


def test_choice_popup_is_sized_by_content_and_display_not_parent():
    assert _choice_popup_size(420, 28, 8, 200, 600, 1000) == (448, 230)
    assert _choice_popup_size(1200, 28, 40, 200, 500, 900) == (900, 500)


def test_table_visibility_keys_hidden_normalization_and_column_manager_sorting():
    columns = ("name", "price", "enabled")
    assert _table_visibility_key(columns) == _table_visibility_key(columns)
    assert _table_visibility_key(columns, "explicit") == "explicit"
    assert _normalized_hidden_columns(columns, ("missing", "price")) == ("price",)

    entries = (("z", "Zulu", True), ("a", "alpha", True), ("b", "Beta", False))
    assert tuple(item[0] for item in _sorted_column_choices(entries)) == ("a", "b", "z")
    assert tuple(item[0] for item in _sorted_column_choices(entries, "name", True)) == ("z", "b", "a")
    assert tuple(item[0] for item in _sorted_column_choices(entries, "enabled")) == ("b", "a", "z")
    assert tuple(item[0] for item in _sorted_column_choices(entries, "enabled", True)) == ("a", "z", "b")


def test_destroying_rendered_children_keeps_panel_subscribed():
    class Service:
        def __init__(self):
            self.unsubscribed = []

        def unsubscribe(self, callback):
            self.unsubscribed.append(callback)

    class Event:
        def __init__(self, source):
            self.source = source
            self.skipped = False

        def GetEventObject(self):
            return self.source

        def Skip(self):
            self.skipped = True

    class Panel:
        def __init__(self):
            self.service = Service()

        def mark_dirty(self):
            pass

    panel = Panel()
    child_event = Event(object())
    ScriptPanel._destroyed(panel, child_event)
    assert child_event.skipped
    assert panel.service.unsubscribed == []

    panel_event = Event(panel)
    ScriptPanel._destroyed(panel, panel_event)
    assert panel_event.skipped
    assert panel.service.unsubscribed == [panel.mark_dirty]


def test_generated_reference_is_current_and_covers_public_registries():
    text = OUTPUT.read_text(encoding="utf-8")
    assert text == render()
    api = DataAPI()
    for info in api.entity_kinds():
        assert "`{}`".format(info.kind) in text
        for relation in info.relations:
            assert "`{}`".format(relation) in text
    for field in api.schema():
        assert "`{}`".format(field.id) in text
    for method in UI_METHODS:
        assert "`{}".format(method) in text
    for kind in CHART_KINDS:
        assert "`{}`".format(kind) in text


def test_authored_ui_reference_covers_every_factory_and_chart_kind():
    text = (ROOT / "docs" / "scripting" / "ui.md").read_text(encoding="utf-8")
    public = tuple(name for name, value in inspect.getmembers(WidgetFactories, inspect.isfunction)
                   if not name.startswith("_"))
    assert set(public) == set(UI_METHODS)
    for method in public:
        assert "`{}(".format(method) in text
    for kind in CHART_KINDS:
        assert "`{}`".format(kind) in text


def test_scripting_document_links_resolve():
    documents = (ROOT / "docs" / "scripting.md",) + tuple(
        path for path in (ROOT / "docs" / "scripting").glob("*.md"))
    pattern = re.compile(r"\[[^]]*\]\(([^)]+)\)")
    for document in documents:
        for target in pattern.findall(document.read_text(encoding="utf-8")):
            if "://" in target or target.startswith(("mailto:", "#")):
                continue
            resolved = (document.parent / target.split("#", 1)[0]).resolve()
            assert resolved.exists(), "broken link in {}: {}".format(document, target)


def test_offline_document_inventory_is_readable_and_rejects_unknown_pages():
    for relative_path in DOCUMENT_PATHS:
        assert read_scripting_document(relative_path, ROOT / "docs").strip()
    with pytest.raises(ValueError, match="unknown scripting document"):
        read_scripting_document("../README.md", ROOT / "docs")


def test_ui_gallery_runs_and_exercises_every_widget_and_chart():
    service = ScriptingService("examples/scripts", {"recent_ids": []})
    service.refresh()
    session = service.prepare_run("org.pyfa.ui-gallery")
    service.commit_run(session)
    assert session.candidate.status == "running"

    context = _Context()
    widgets = []
    for page in ("basics", "datasets"):
        context.state.set("gallery_page", page)
        widgets.extend(_walk(session.window.render(context)))
    rendered_chart_kinds = set()
    for kind in CHART_KINDS:
        context.state.set("gallery_page", "charts")
        context.state.set("chart_kind", kind)
        tree = session.window.render(context)
        widgets.extend(_walk(tree))
        rendered_chart_kinds.update(widget.values[0] for widget in _walk(tree) if widget.kind == "chart")

    assert CONTAINER_KINDS | LEAF_KINDS == {widget.kind for widget in widgets}
    assert rendered_chart_kinds == CHART_KINDS
    assert any(any(isinstance(value, AxisSpec) for value in widget.values)
               for widget in widgets if widget.kind == "chart")
    service.close_run(session)


def test_mutation_calculator_uses_one_three_panel_selector_row():
    service = ScriptingService("examples/scripts", {"recent_ids": [], "table_columns": {}})
    service.refresh()
    session = service.prepare_run("org.pyfa.mutation-baseline")

    class Context(_Context):
        def execute(self, operation):
            return session.facade.data.execute(operation)

    tree = session.window.render(Context())
    selector_rows = [widget for widget in _walk(tree) if widget.kind == "row" and
                     tuple(child.kind for child in widget.children) ==
                     ("multi_select", "multi_select", "multi_select")]
    assert len(selector_rows) == 1
    service.discard_run(session)


def test_bundled_examples_have_alpha_metadata_and_run():
    service = ScriptingService("examples/scripts", {"recent_ids": []})
    candidates = service.refresh()
    assert all(candidate.status not in ("invalid", "duplicate") for candidate in candidates)
    assert all(not hasattr(candidate.metadata, "api_version") for candidate in candidates)
    sessions = [service.prepare_run(candidate.id) for candidate in candidates]
    for session in sessions:
        service.commit_run(session)
    assert {session.candidate.id for session in service.sessions} == {
        candidate.id for candidate in candidates}
    assert all(session.window.render for session in sessions)
    service.shutdown()


def test_documented_contract_is_on_demand_and_window_based():
    documents = "\n".join((ROOT / path).read_text(encoding="utf-8") for path in (
        "docs/scripting.md", "docs/scripting/ui.md", "docs/scripting-api.pyi"))
    assert "run(pyfa)" in documents
    assert "ui.window" in documents
    assert "register_panel" not in documents
    assert "enabled (restart pending)" not in documents


def test_packaging_includes_split_docs_stub_and_examples():
    expected = ("docs/scripting", "docs/scripting-api.pyi", "examples/scripts")
    for relative in ("pyfa.spec", "dist_assets/mac/pyfa.spec", "dist_assets/win/pyfa.spec",
                     "dist_assets/linux/AppImageBuilder.yml"):
        text = (ROOT / relative).read_text(encoding="utf-8")
        for value in expected:
            assert value in text
