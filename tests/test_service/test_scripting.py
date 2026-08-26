import json
import os
import pickle
import sys
import types

import pytest

from service.scripting.discovery import discover
from service.scripting.service import ScriptingService
from service.scripting.data import DataAPI
from service.scripting.models import ParameterValue, QueryResult
from service.scripting.query import QUERY_LIMIT_MAX
from service.scripting.widgets import WidgetFactories, comparison, validate_tree


def write(path, text):
    path.write_text(text, encoding="utf-8")


def metadata(extension_id="org.example.test"):
    return {
        "id": extension_id,
        "name": "Test",
        "version": "1.0.0",
    }


def test_discovery_does_not_execute_loose_script(tmp_path):
    marker = tmp_path / "executed"
    write(tmp_path / "test.py", "SCRIPT_METADATA = {!r}\nopen({!r}, 'w').close()\n".format(
        metadata(), str(marker)))
    candidates = discover(str(tmp_path))
    assert len(candidates) == 1
    assert candidates[0].valid
    assert not marker.exists()


@pytest.mark.parametrize("body, message", (
    ("SCRIPT_METADATA = make_metadata()", "malformed node or string"),
    ("SCRIPT_METADATA = {'id': 'x'}", "missing required"),
    ("SCRIPT_METADATA = {}", "missing required"),
))
def test_invalid_loose_metadata(tmp_path, body, message):
    write(tmp_path / "bad.py", body)
    candidate = discover(str(tmp_path))[0]
    assert candidate.status == "invalid"
    assert message in candidate.error


def test_folder_validation_requires_entry_point(tmp_path):
    extension = tmp_path / "extension"
    extension.mkdir()
    write(extension / "manifest.json", json.dumps(metadata()))
    candidate = discover(str(tmp_path))[0]
    assert candidate.status == "invalid"
    assert "missing entry point" in candidate.error


def test_discovery_accepts_unversioned_metadata(tmp_path):
    write(tmp_path / "test.py", "SCRIPT_METADATA = {!r}\n".format(metadata()))
    assert discover(str(tmp_path))[0].valid


def test_discovery_rejects_obsolete_version_metadata(tmp_path):
    value = metadata()
    value["api_version"] = 2
    write(tmp_path / "test.py", "SCRIPT_METADATA = {!r}\n".format(value))
    candidate = discover(str(tmp_path))[0]
    assert candidate.status == "invalid"
    assert "not used by the alpha" in candidate.error


def test_duplicate_ids_invalidate_every_candidate(tmp_path):
    for name in ("first.py", "second.py"):
        write(tmp_path / name, "SCRIPT_METADATA = {!r}\n".format(metadata()))
    candidates = discover(str(tmp_path))
    assert {candidate.status for candidate in candidates} == {"duplicate"}
    assert all("first.py" in candidate.error and "second.py" in candidate.error for candidate in candidates)


def test_discovered_scripts_are_available_without_enablement(tmp_path):
    write(tmp_path / "test.py", "SCRIPT_METADATA = {!r}\n".format(metadata()))
    service = ScriptingService(str(tmp_path), {"recent_ids": []})
    candidates = service.refresh()
    assert [(candidate.id, candidate.status) for candidate in candidates] == [
        ("org.example.test", "available")]
    assert service.recent_ids == ()


def test_folder_relative_import_is_fresh_on_every_run(tmp_path):
    extension = tmp_path / "extension"
    extension.mkdir()
    write(extension / "manifest.json", json.dumps(metadata()))
    write(extension / "helper.py", "TITLE = 'From helper'\n")
    write(extension / "main.py", """
from .helper import TITLE
def run(pyfa):
    return pyfa.ui.window(title=TITLE, render=lambda context: pyfa.ui.text('ok'))
""")
    service = ScriptingService(str(tmp_path), {"recent_ids": []})
    original_path = list(os.sys.path)
    service.refresh()
    first = service.prepare_run("org.example.test")
    service.commit_run(first)
    assert first.window.title == "From helper"
    write(extension / "helper.py", "TITLE = 'Fresh helper'\n")
    second = service.prepare_run("org.example.test")
    assert second.window.title == "Fresh helper"
    assert service.commit_run(second) is first
    service.close_run(first)
    assert service.sessions == (second,)
    assert os.sys.path == original_path
    service.close_run(second)


def test_loose_script_source_is_fresh_on_every_run(tmp_path):
    script = tmp_path / "test.py"
    write(script, """
SCRIPT_METADATA = {'id': 'org.example.test', 'name': 'Test', 'version': '1'}
def run(pyfa):
    return pyfa.ui.window(title='First title', render=lambda context: pyfa.ui.text('ok'))
""")
    service = ScriptingService(str(tmp_path), {"recent_ids": []})
    service.refresh()
    first = service.prepare_run("org.example.test")
    service.commit_run(first)

    write(script, """
SCRIPT_METADATA = {'id': 'org.example.test', 'name': 'Test', 'version': '1'}
def run(pyfa):
    return pyfa.ui.window(title='Fresh title', render=lambda context: pyfa.ui.text('ok'))
""")
    second = service.prepare_run("org.example.test")
    assert second.window.title == "Fresh title"
    assert service.commit_run(second) is first
    service.close_run(first)
    service.close_run(second)


def test_bundled_500mn_example_runs_against_current_api():
    service = ScriptingService("examples/scripts", {"recent_ids": []})
    service.refresh()
    candidate = next(item for item in service.candidates if item.id == "org.pyfa.500mn-mwd")
    session = service.prepare_run(candidate.id)
    service.commit_run(session)
    assert session.candidate.status == "running"
    assert session.window.title == "Machariel MWD Cap Life"
    assert session.facade.has_capability("data.experiment")
    service.close_run(session)


def test_failed_rerun_keeps_previous_session(tmp_path):
    write(tmp_path / "bad.py", """
SCRIPT_METADATA = {'id': 'org.example.bad', 'name': 'Bad', 'version': '1'}
def run(pyfa):
    return pyfa.ui.window(render=lambda context: pyfa.ui.text('working'))
""")
    service = ScriptingService(str(tmp_path), {"recent_ids": []})
    service.refresh()
    working = service.prepare_run("org.example.bad")
    service.commit_run(working)
    write(tmp_path / "bad.py", """
SCRIPT_METADATA = {'id': 'org.example.bad', 'name': 'Bad', 'version': '1'}
def run(pyfa):
    raise RuntimeError('run exploded')
""")
    with pytest.raises(RuntimeError, match="run exploded"):
        service.prepare_run("org.example.bad")
    assert service.sessions == (working,)
    assert service.candidates[0].status == "run failed"
    assert "run exploded" in service.candidates[0].traceback
    service.refresh()
    assert service.candidates[0].status == "run failed"
    service.close_run(working)


def test_run_requires_one_valid_window_definition(tmp_path):
    write(tmp_path / "bad.py", """
SCRIPT_METADATA = {'id': 'org.example.bad', 'name': 'Bad', 'version': '1'}
def run(pyfa):
    return pyfa.ui.text('not a window')
""")
    service = ScriptingService(str(tmp_path), {"recent_ids": []})
    service.refresh()
    with pytest.raises(RuntimeError, match=r"ui\.window"):
        service.prepare_run("org.example.bad")
    assert service.sessions == ()


def test_successful_runs_update_bounded_recents(tmp_path):
    for index in range(12):
        extension_id = "org.example.script{}".format(index)
        write(tmp_path / "script{}.py".format(index), """
SCRIPT_METADATA = {{'id': '{0}', 'name': 'Script {1}', 'version': '1'}}
def run(pyfa):
    return pyfa.ui.window(render=lambda context: pyfa.ui.text('ok'))
""".format(extension_id, index))
    service = ScriptingService(str(tmp_path), {"recent_ids": []})
    service.refresh()
    for index in range(12):
        session = service.prepare_run("org.example.script{}".format(index))
        service.commit_run(session)
    assert len(service.recent_ids) == 10
    assert service.recent_ids[0] == "org.example.script11"
    assert service.recent_ids[-1] == "org.example.script2"
    service.shutdown()


def test_widget_validation_and_comparisons():
    ui = WidgetFactories()
    tree = ui.column(ui.text("hello"), ui.compare("DPS", 120, 100, "DPS"))
    assert validate_tree(tree) is tree
    assert comparison(120, 100) == {"left": 120, "right": 100, "delta": 20, "percent": 20}
    assert comparison(1, 0)["percent"] is None
    assert comparison("a", "b") == {"equal": False}
    assert comparison(True, False) == {"equal": False}
    assert comparison("1", 1) is None
    assert ui.search_select("item", "Item", ((1, "One"),), default=1).kind == "search_select"
    multi = ui.multi_select("items", "Items", ((1, "One"), (2, "Two")), default=(1, 2))
    assert multi.kind == "multi_select"
    assert multi.values[3] == (1, 2)
    with pytest.raises(ValueError, match="unique"):
        ui.multi_select("items", "Items", ((1, "One"), (1, "Again")))
    table = ui.data_table(QueryResult("ready", columns=(
        type("Column", (), {"id": "name"})(),)), column_visibility_key="results")
    assert table.values[-1] == "results"
    with pytest.raises(TypeError, match="column_visibility_key"):
        ui.data_table(QueryResult("ready"), columns=("name",), column_visibility_key="")


def test_table_column_preferences_are_namespaced_normalized_and_saved(tmp_path):
    class SavedSettings(dict):
        def __init__(self, values):
            super().__init__(values)
            self.save_count = 0

        def save(self):
            self.save_count += 1

    settings = SavedSettings({"recent_ids": [], "table_columns": {}})
    first = ScriptingService(str(tmp_path), settings)
    first.set_hidden_table_columns("org.example.one", "results", ("price", "missing"))
    first.set_hidden_table_columns("org.example.two", "results", ("name",))
    assert settings.save_count == 2

    restarted = ScriptingService(str(tmp_path), settings)
    assert restarted.hidden_table_columns(
        "org.example.one", "results", ("name", "price", "new")) == ("price",)
    assert restarted.hidden_table_columns(
        "org.example.two", "results", ("name", "price")) == ("name",)
    assert restarted.hidden_table_columns(
        "org.example.one", "other", ("name", "price")) == ()


def test_table_column_preferences_survive_settings_file_reload(tmp_path):
    from service.settings import Settings

    location = tmp_path / "pyfaScriptingSettings"
    settings = Settings(str(location), {"recent_ids": [], "table_columns": {}})
    service = ScriptingService(str(tmp_path / "scripts"), settings)
    service.set_hidden_table_columns("org.example.script", "results", ("price",))

    with location.open("rb") as stream:
        reloaded_values = pickle.load(stream)
    restarted = ScriptingService(str(tmp_path / "scripts"), reloaded_values)
    assert restarted.hidden_table_columns(
        "org.example.script", "results", ("name", "price")) == ("price",)


@pytest.mark.parametrize("value", (None, [], "invalid"))
def test_malformed_table_column_settings_are_reset(tmp_path, value):
    settings = {"recent_ids": [], "table_columns": value}
    ScriptingService(str(tmp_path), settings)
    assert settings["table_columns"] == {}


def test_price_requests_are_nonblocking_and_deduplicated(tmp_path, monkeypatch):
    from eos.saveddata.price import PriceStatus

    class FakePrice:
        status = PriceStatus.initialized

        @staticmethod
        def isValid():
            return False

    class FakeItem:
        ID = 42
        name = "Test item"
        price = FakePrice()

    class Fetcher:
        calls = []

        def getPrices(self, items, callback, fetchTimeout=30):
            self.calls.append((items, callback, fetchTimeout))

    fetcher = Fetcher()
    fake_price_module = types.ModuleType("service.price")
    fake_price_module.Price = type("Price", (), {"getInstance": staticmethod(lambda: fetcher)})
    monkeypatch.setitem(sys.modules, "service.price", fake_price_module)
    service = ScriptingService(str(tmp_path), {"recent_ids": []})
    reference = service.data._wrap(FakeItem(), "item")
    notifications = []
    service.subscribe(lambda: notifications.append(True))

    service.ensure_prices((reference,))
    service.ensure_prices((reference,))
    assert len(fetcher.calls) == 1
    assert service.price_loading == {42}

    fetcher.calls[0][1]([])
    assert service.price_loading == set()
    assert service.price_attempted == {42}
    assert notifications == [True]


def test_query_expressions_are_immutable_and_safe():
    api = DataAPI()
    base = api.query("item")
    filtered = base.where(api.field("identity.name").contains("mwd"))
    derived = filtered.derive("ratio", api.field("left") / api.field("right"), unit="x")
    assert base.filters == ()
    assert len(filtered.filters) == 1
    assert derived.derived[0].expression.evaluate(
        lambda key: ParameterValue({"left": 4, "right": 2}[key])).value == 2
    unavailable = derived.derived[0].expression.evaluate(
        lambda key: ParameterValue({"left": 4, "right": 0}[key]))
    assert unavailable.status == "unavailable"
    with pytest.raises(ValueError):
        base.limit(QUERY_LIMIT_MAX + 1)


def test_500mn_catalog_query_and_display_unit_conversion():
    api = DataAPI()
    field = api.field
    query = (
        api.query("item")
        .where(field("item.group_id").eq(46))
        .where(field("identity.name").contains("500MN"))
        .derive("cap_per_second",
                field("item.attribute.display.capacitorNeed") /
                field("item.attribute.display.duration"),
                unit="GJ/s")
        .select("identity.name", "item.meta_group", "cap_per_second")
        .order_by("identity.name")
    )
    result = api.execute(query)
    assert result.status == "ready"
    assert result.total_count == 26
    assert result.completed_count == result.total_count
    assert {"Gist C-Type 500MN Microwarpdrive", "Gist B-Type 500MN Microwarpdrive",
            "Gist A-Type 500MN Microwarpdrive", "Gist X-Type 500MN Microwarpdrive"}.issubset(
                {row.value("identity.name") for row in result.rows})
    tech_one = next(row for row in result.rows if row.value("identity.name") == "500MN Microwarpdrive I")
    assert tech_one.value("cap_per_second") == 32
    assert tech_one.read("cap_per_second").unit == "GJ/s"
    item = api.item(12084)
    assert item.read("item.attribute.capacitorNeed").status == "unavailable"
    assert item.read("item.attribute.raw.capacitorNeed").status == "ready"


def test_mutaplasmid_catalog_and_fit_independent_analysis():
    api = DataAPI()
    baseline = api.item(19335)  # Core X-Type 500MN Microwarpdrive
    candidate = api.item(19329)  # Core A-Type
    family = baseline.children("variations")
    assert candidate.id in {item.id for item in family}
    assert {"Gist C-Type 500MN Microwarpdrive", "Gist X-Type 500MN Microwarpdrive"}.issubset(
        {item.name for item in family})

    mutaplasmid = candidate.children("mutaplasmids")[0]
    ranges = {item.name: item for item in mutaplasmid.children("attributes")}
    assert "capacitorNeed" in ranges
    assert ranges["capacitorNeed"].read("mutation.minimum_multiplier").value < 1
    assert ranges["capacitorNeed"].read("mutation.high_is_good").value is False
    assert mutaplasmid.children("item")[0].id == mutaplasmid.id
    assert candidate.id in {item.id for item in mutaplasmid.children("applicable_items")}

    independent = api.execute(api.mutation_analysis(
        "independent", baseline, (candidate,), (mutaplasmid,),
        ("capacitorNeed", "capacitorCapacityMultiplier"),
        min_trials=1000, max_trials=1000, relative_ci=0.5,
    ))
    assert independent.status == "ready"
    by_criterion = {row.value("criterion"): row for row in independent.rows}
    assert 0 < by_criterion["capacitorNeed"].value("success_probability") < 1
    # Capacity multiplier is a fixed base-module property. Core A's 0.97
    # penalty cannot reach Core X's 1.0, regardless of the roll.
    assert by_criterion["capacitorCapacityMultiplier"].value("success_probability") == 0
    assert by_criterion["capacitorCapacityMultiplier"].value("average_rolls") is None

    joint = api.execute(api.mutation_analysis(
        "joint", baseline, (candidate,), (mutaplasmid,),
        ("capacitorNeed", "capacitorCapacityMultiplier"),
        mode="joint",
        min_trials=1000, max_trials=1000, relative_ci=0.5,
    ))
    assert joint.status == "ready"
    assert len(joint.rows) == 1
    assert joint.rows[0].value("success_probability") == 0


def test_dataset_widgets_validate_query_results():
    ui = WidgetFactories()
    result = QueryResult("ready")
    assert ui.data_table(result).kind == "data_table"
    assert ui.tree(result).kind == "tree"
    assert ui.gauge("CPU", 50).kind == "gauge"
    axis = ui.axis("Price", "ISK", "log")
    chart = ui.chart("scatter", result, "price", "capacity", x_axis=axis)
    assert chart.kind == "chart"
    with pytest.raises(ValueError):
        ui.chart("pie", result, "price", "capacity")


def test_declared_datasets_validate_columns_and_value_types():
    api = DataAPI()
    columns = (
        api.column("name", "Name", "string"),
        api.column("score", "Score", "number", "points"),
    )
    result = api.dataset(columns, (
        api.row({"name": "A", "score": 4}),
        {"name": "B", "score": ParameterValue(2)},
    ))
    assert result.status == "ready"
    assert result.completed_count == 2
    assert result.rows[0].read("score").unit == "points"
    with pytest.raises(ValueError, match="missing"):
        api.dataset(columns, ({"name": "A"},))
    with pytest.raises(TypeError, match="must be number"):
        api.dataset(columns, ({"name": "A", "score": "high"},))


def test_grouping_aggregation_pagination_and_relationship_traversal():
    api = DataAPI()
    field = api.field
    grouped = (
        api.query("item")
        .where(field("item.group_id").eq(46))
        .where(field("identity.name").contains("500MN"))
        .group_by("item.meta_group")
        .aggregate("variants", "count")
        .order_by("variants", descending=True)
    )
    result = api.execute(grouped)
    assert result.status == "ready"
    assert sum(row.value("variants") for row in result.rows) > 10

    paged = api.execute(api.query("group").select("identity.name").page(5))
    assert len(paged.rows) == 5
    assert paged.truncated
    assert paged.next_cursor == 5

    traversed = api.execute(
        api.query("category").traverse("groups", "group")
        .where(field("identity.name").contains("Propulsion"))
        .select("identity.name")
    )
    assert traversed.status == "ready"
    assert any("Propulsion" in row.value("identity.name") for row in traversed.rows)


def test_price_requests_are_narrowed_by_catalog_filters():
    class Manager:
        price_loading = set()
        price_errors = set()

        def __init__(self):
            self.references = ()

        def ensure_prices(self, references):
            self.references = tuple(references)
            self.price_loading.update(reference.id for reference in self.references)

    manager = Manager()
    api = DataAPI(manager)
    field = api.field
    query = (
        api.query("item")
        .where(field("item.group_id").eq(46))
        .where(field("identity.name").contains("500MN"))
        .select("identity.name", "price.market")
    )
    result = api.execute(query)
    assert 10 < len(manager.references) < 100
    assert result.status == "loading"
    assert result.total_count == len(manager.references)


def test_query_cache_invalidation_during_initial_execution_is_safe(tmp_path, monkeypatch):
    service = ScriptingService(str(tmp_path), {"recent_ids": []})
    query = service.data.query("item").select("identity.name")

    class ImmediateFuture:
        def add_done_callback(self, callback):
            service.invalidate_queries(loading_only=True)

    class ImmediateExecutor:
        def submit(self, _function, _query):
            return ImmediateFuture()

    service._query_executor = ImmediateExecutor()
    result = service.execute_query(query)
    assert result.status == "loading"


def test_invalidated_inflight_query_cannot_block_or_publish_stale_result(tmp_path):
    service = ScriptingService(str(tmp_path), {"recent_ids": []})
    query = service.data.query("item").select("identity.name")

    class ControlledFuture:
        def __init__(self, result):
            self._result = result
            self._callback = None

        def add_done_callback(self, callback):
            self._callback = callback

        def result(self):
            return self._result

        def complete(self):
            self._callback(self)

    class ControlledExecutor:
        def __init__(self):
            self.futures = []

        def submit(self, _function, _query):
            future = ControlledFuture(QueryResult("ready"))
            self.futures.append(future)
            return future

    executor = ControlledExecutor()
    service._query_executor = executor
    assert service.execute_query(query).status == "loading"
    service.invalidate_queries()
    assert service.execute_query(query).status == "loading"
    assert len(executor.futures) == 2

    executor.futures[0].complete()
    assert service.execute_query(query).status == "loading"
    executor.futures[1].complete()
    assert service.execute_query(query).status == "ready"


def test_closed_run_cancels_and_rejects_inflight_results(tmp_path):
    write(tmp_path / "script.py", """
SCRIPT_METADATA = {'id': 'org.example.session', 'name': 'Session', 'version': '1'}
def run(pyfa):
    return pyfa.ui.window(render=lambda context: pyfa.ui.text('ok'))
""")
    service = ScriptingService(str(tmp_path), {"recent_ids": []})
    service.refresh()
    session = service.prepare_run("org.example.session")
    service.commit_run(session)
    query = session.facade.data.query("item").select("identity.name")

    class Future:
        def add_done_callback(self, callback):
            self.callback = callback

        @staticmethod
        def result():
            return QueryResult("ready")

    class Executor:
        def submit(self, _function, _operation):
            self.future = Future()
            return self.future

    executor = Executor()
    service._query_executor = executor
    assert service.execute_query(query, session.run_id).status == "loading"
    cancellation = next(iter(service._query_cancellations.values()))
    service.close_run(session)
    assert cancellation.is_set()
    executor.future.callback(executor.future)
    assert service._query_results == {}


def test_unrelated_fit_change_preserves_ready_named_experiment(tmp_path, monkeypatch):
    service = ScriptingService(str(tmp_path), {"recent_ids": []})
    columns = (service.data.column("value", value_type="integer"),)
    experiment = service.data.experiment(
        id="dependency-test",
        fit="Machariel AC Muta",
        variants=service.data.sweep("value", (1,)),
        columns=columns,
        configure=lambda _draft, _variant: None,
        collect=lambda _snapshot, variant: {"value": variant["value"]},
    )

    class SavedFit:
        def __init__(self, name, modified):
            self.name = name
            self.modified = modified

    fits = {
        5: SavedFit("Unrelated fit", 1),
        6: SavedFit("Machariel AC Muta", 1),
    }
    monkeypatch.setattr("eos.db.getFit", fits.get)
    monkeypatch.setattr("eos.db.getFitList", lambda: list(fits.values()))
    fits[5].ID = 5
    fits[6].ID = 6

    class ControlledFuture:
        def __init__(self):
            self._callback = None

        def add_done_callback(self, callback):
            self._callback = callback

        @staticmethod
        def result():
            return QueryResult("ready")

        def complete(self):
            self._callback(self)

    class ControlledExecutor:
        def __init__(self):
            self.futures = []

        def submit(self, _function, _operation):
            future = ControlledFuture()
            self.futures.append(future)
            return future

    executor = ControlledExecutor()
    service._query_executor = executor
    assert service.execute_query(experiment).status == "loading"
    executor.futures[0].complete()
    assert service.execute_query(experiment).status == "ready"

    service.invalidate_queries(fit_ids=(5,))
    assert service.execute_query(experiment).status == "ready"
    assert len(executor.futures) == 1

    # Selecting the experiment's source fit emits FIT_CHANGED too, but its
    # fitting inputs have not changed and the completed graph stays valid.
    service.invalidate_queries(fit_ids=(6,))
    assert service.execute_query(experiment).status == "ready"
    assert len(executor.futures) == 1

    # A real edit advances the fit's persisted modification version.
    fits[6].modified = 2
    service.invalidate_queries(fit_ids=(6,))
    assert service.execute_query(experiment).status == "loading"
    assert len(executor.futures) == 2


def test_experiment_runs_variants_reports_progress_and_expires_handles(monkeypatch):
    class Source:
        ID = 7
        name = "Experiment source"
        modified = 1

    class FakeFit:
        def __init__(self):
            self.systemSecurity = 0
            self.pilotSecurity = 0
            self.factorReload = False
            self.capStable = False
            self.capState = 0

        def calculateModifiedAttributes(self):
            self.capState = self.pilotSecurity * 10

    import eos.db
    monkeypatch.setattr(eos.db, "getFitList", lambda: (Source(),))
    monkeypatch.setattr("service.scripting.experiments.clone_fit_for_experiment", lambda _source: FakeFit())

    api = DataAPI(script_id="org.example.alpha", script_version="4")
    columns = (
        api.column("level", value_type="integer"),
        api.column("duration", value_type="number", unit="s"),
    )
    drafts = []
    snapshots = []

    def configure(draft, variant):
        drafts.append(draft)
        draft.set_security(pilot=variant["level"])

    def collect(snapshot, variant):
        snapshots.append(snapshot)
        return {"level": variant["level"], "duration": snapshot.read("fit.capacitor.state")}

    operation = api.experiment(
        "security-sweep", "experiment SOURCE", api.sweep("level", (1, 3, 2)),
        columns, configure, collect, inputs={"reason": "test"},
    ).order_by("duration", descending=True)
    progress = []
    result = api.execute(operation, progress.append)
    assert result.status == "ready"
    assert result.completed_count == result.total_count == 3
    assert [row.value("level") for row in result.rows] == [3, 2, 1]
    assert progress[-1].completed_count == 3
    assert Source.modified == 1
    with pytest.raises(RuntimeError, match="no longer available"):
        drafts[0].set_factor_reload(True)
    with pytest.raises(RuntimeError, match="no longer available"):
        snapshots[0].value("fit.capacitor.state")


def test_product_sweep_is_bounded():
    api = DataAPI()
    columns = (api.column("value", value_type="integer"),)
    operation = api.experiment(
        "bounded", "fit", api.product(api.sweep("a", range(40)), api.sweep("b", range(40))),
        columns, lambda _draft, _variant: None, lambda _snapshot, _variant: {"value": 1},
        max_variants=1000,
    )
    assert api.execute(operation).status == "error"
    assert "maximum is 1000" in api.execute(operation).error


def test_module_sweep_uses_capacity_penalty_without_modifying_source(monkeypatch):
    import eos.db
    from eos.saveddata.character import Character
    from eos.saveddata.fit import Fit
    from eos.saveddata.module import Module
    from eos.saveddata.ship import Ship

    eos.db.saveddata_meta.create_all()
    source = Fit(Ship(eos.db.getItem(17738)), "Capacity source")  # Machariel
    source.character = Character("Experiment pilot", defaultLevel=5)
    fitted = Module(eos.db.getItem(12084))  # 500MN Microwarpdrive II: 0.8 capacity multiplier
    source.modules.append(fitted)
    fitted.owner = source
    monkeypatch.setattr(eos.db, "getFitList", lambda: (source,))

    api = DataAPI()
    columns = (
        api.column("name", value_type="string"),
        api.column("capacity", value_type="number", unit="GJ"),
    )

    def configure(draft, variant):
        draft.modules.one(type_id=12084).replace(variant["mwd"]).set_max_state()

    def collect(snapshot, variant):
        return {"name": variant["mwd"].name,
                "capacity": snapshot.read("fit.capacitor.capacity")}

    operation = api.experiment(
        "capacity-penalty", "capacity SOURCE",
        api.sweep("mwd", (api.item(12084), api.item(14498))),  # Tobias: 1.0 multiplier
        columns, configure, collect,
    )
    result = api.execute(operation)
    capacities = {row.value("name"): row.value("capacity") for row in result.rows}
    assert result.status == "ready"
    assert capacities["500MN Microwarpdrive II"] == 5800
    assert capacities["Tobias' Modified 500MN Microwarpdrive"] == 7250
    assert source.modules[0] is fitted
    assert source.modules[0].item.ID == 12084
    assert not eos.db.saveddata_session.new


@pytest.mark.parametrize(("state", "expected"), ((-1, "offline"), (0, "online"), (1, "active"), (2, "overheated")))
def test_saved_integer_module_states_are_exposed_as_strings(state, expected):
    entity = types.SimpleNamespace(ID=state, item=None, state=state)
    reference = DataAPI()._wrap(entity, "module")
    assert reference.read("entity.state").value == expected


def test_saved_integer_module_slots_are_exposed_as_strings():
    entity = types.SimpleNamespace(ID=1, item=None, slot=2)
    reference = DataAPI()._wrap(entity, "module")
    assert reference.read("entity.slot").value == "med"
