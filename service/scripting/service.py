import hashlib
import importlib
import importlib.util
import os
import sys
import traceback
import types
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import config
from logbook import Logger

from service.scripting.data import DataAPI, Reference
from service.scripting.discovery import discover
from service.scripting.models import QueryResult, ScriptInfo, ScriptSession, WindowSpec
from service.scripting.widgets import WidgetFactories


pyfalog = Logger(__name__)
ROOT_PACKAGE = "_pyfa_user_scripts"


class ScriptLog:
    def __init__(self, extension_id):
        self._id = extension_id

    def _write(self, level, message, *args, **kwargs):
        prefix = "[script:{}] ".format(self._id)
        getattr(pyfalog, level)(prefix + str(message), *args, **kwargs)

    def debug(self, message, *args, **kwargs):
        self._write("debug", message, *args, **kwargs)

    def info(self, message, *args, **kwargs):
        self._write("info", message, *args, **kwargs)

    def warning(self, message, *args, **kwargs):
        self._write("warning", message, *args, **kwargs)

    warn = warning

    def error(self, message, *args, **kwargs):
        self._write("error", message, *args, **kwargs)

    def exception(self, message, *args, **kwargs):
        self._write("error", "{}\n{}".format(message, traceback.format_exc()), *args, **kwargs)


class ScriptUI(WidgetFactories):
    def __init__(self, script_id, run_id, default_title):
        self._script_id = script_id
        self._run_id = run_id
        self._default_title = default_title

    def window(self, render, title=None, initial_size=(1000, 700)):
        if not callable(render):
            raise TypeError("window render must be callable")
        if title is None:
            title = self._default_title
        if not isinstance(title, str) or not title:
            raise TypeError("window title must be a non-empty string or None")
        if (not isinstance(initial_size, (tuple, list)) or len(initial_size) != 2 or
                any(not isinstance(value, int) or isinstance(value, bool) for value in initial_size)):
            raise TypeError("initial_size must contain integer width and height")
        width, height = initial_size
        if not 480 <= width <= 5000 or not 320 <= height <= 5000:
            raise ValueError("initial_size must be between 480x320 and 5000x5000")
        return WindowSpec(self._script_id, self._run_id, title, render, (width, height))


class PyfaFacade:
    __slots__ = ("script", "log", "data", "ui", "capabilities")

    def __init__(self, manager, candidate, run_id):
        metadata = candidate.metadata
        self.script = ScriptInfo(metadata.id, metadata.name, metadata.version, metadata.description,
                                 metadata.author, candidate.source_type, candidate.path)
        self.log = ScriptLog(metadata.id)
        self.data = DataAPI(manager, metadata.id, metadata.version)
        self.ui = ScriptUI(metadata.id, run_id, metadata.name)
        self.capabilities = self.data.capabilities()

    def has_capability(self, capability):
        return capability in self.capabilities


class ScriptingService:
    _instance = None

    @classmethod
    def getInstance(cls):
        if cls._instance is None:
            cls._instance = ScriptingService()
        return cls._instance

    @classmethod
    def initialize(cls, directory=None):
        service = cls.getInstance()
        if directory is not None:
            service.directory = directory
        service.refresh()
        return service

    def __init__(self, directory=None, settings=None):
        self.directory = directory or os.path.join(config.savePath, "scripts")
        if settings is None:
            from service.settings import SettingsProvider
            settings = SettingsProvider.getInstance().getSettings(
                "pyfaScriptingSettings", {"recent_ids": [], "table_columns": {}})
        self.settings = settings
        try:
            recent_ids = self.settings["recent_ids"]
        except (KeyError, TypeError):
            recent_ids = None
        if not isinstance(recent_ids, list):
            self.settings["recent_ids"] = []
        try:
            table_columns = self.settings["table_columns"]
        except (KeyError, TypeError):
            table_columns = None
        if not isinstance(table_columns, dict):
            self.settings["table_columns"] = {}
        self.candidates = []
        self._sessions = {}
        self._prepared_sessions = {}
        self._facades = {}
        self._run_counter = 0
        self.price_loading = set()
        self.price_attempted = set()
        self.price_errors = set()
        self._subscribers = []
        self._query_executor = None
        self._query_results = {}
        self._query_inflight = set()
        self._query_generations = {}
        self._query_operations = {}
        self._query_dependencies = {}
        self._query_cancellations = {}
        self.data = DataAPI(self)

    @property
    def recent_ids(self):
        return tuple(self.settings["recent_ids"] or ())

    def hidden_table_columns(self, script_id, table_key, columns):
        """Return valid persisted hidden columns without exposing settings to scripts."""
        table_columns = self.settings["table_columns"]
        script_settings = table_columns.get(script_id, {}) if isinstance(table_columns, dict) else {}
        hidden = script_settings.get(table_key, ()) if isinstance(script_settings, dict) else ()
        if not isinstance(hidden, (tuple, list)):
            return ()
        return tuple(column for column in columns if column in hidden)

    def set_hidden_table_columns(self, script_id, table_key, hidden):
        """Persist a presentation preference immediately and atomically in memory."""
        if not all(isinstance(value, str) and value for value in (script_id, table_key)):
            raise TypeError("script and table keys must be non-empty strings")
        hidden = tuple(dict.fromkeys(hidden))
        if not all(isinstance(column, str) and column for column in hidden):
            raise TypeError("hidden columns must be non-empty strings")
        table_columns = self.settings["table_columns"]
        table_columns = dict(table_columns) if isinstance(table_columns, dict) else {}
        script_settings = table_columns.get(script_id, {})
        script_settings = dict(script_settings) if isinstance(script_settings, dict) else {}
        if hidden:
            script_settings[table_key] = list(hidden)
        else:
            script_settings.pop(table_key, None)
        if script_settings:
            table_columns[script_id] = script_settings
        else:
            table_columns.pop(script_id, None)
        self.settings["table_columns"] = table_columns
        save = getattr(self.settings, "save", None)
        if callable(save):
            save()

    def refresh(self):
        previous = {(candidate.id, candidate.path): candidate for candidate in self.candidates}
        candidates = discover(self.directory)
        for candidate in candidates:
            if candidate.status != "valid":
                pyfalog.warning("Script discovery rejected {}: {}", candidate.path, candidate.error)
                continue
            session = self._sessions.get(candidate.id)
            old = previous.get((candidate.id, candidate.path))
            if old is not None and old.status == "run failed":
                candidate.status = "run failed"
                candidate.error = old.error
                candidate.traceback = old.traceback
                if session is not None and session.candidate.path == candidate.path:
                    session.candidate = candidate
            elif session is not None and session.candidate.path == candidate.path:
                candidate.status = "running"
                session.candidate = candidate
            else:
                candidate.status = "available"
        self.candidates = candidates
        return tuple(self.candidates)

    @staticmethod
    def _ensure_root_package():
        if ROOT_PACKAGE not in sys.modules:
            package = types.ModuleType(ROOT_PACKAGE)
            package.__path__ = []
            package.__package__ = ROOT_PACKAGE
            sys.modules[ROOT_PACKAGE] = package

    @staticmethod
    def _module_component(candidate, run_id):
        digest = hashlib.sha256(candidate.path.encode("utf-8")).hexdigest()[:12]
        return "extension_{}_{}".format(digest, run_id.replace("-", "_"))

    @staticmethod
    def _clear_bytecode(candidate):
        if candidate.source_type != "folder":
            try:
                os.remove(importlib.util.cache_from_source(candidate.entry_point))
            except OSError:
                pass
            return
        root = candidate.path
        for directory, _names, files in os.walk(root):
            if os.path.basename(directory) != "__pycache__":
                continue
            for filename in files:
                if filename.endswith(".pyc"):
                    try:
                        os.remove(os.path.join(directory, filename))
                    except OSError:
                        pass

    def _load_module(self, candidate, run_id):
        self._ensure_root_package()
        importlib.invalidate_caches()
        self._clear_bytecode(candidate)
        component = self._module_component(candidate, run_id)
        namespace = "{}.{}".format(ROOT_PACKAGE, component)
        if candidate.source_type == "folder":
            package_name = namespace
            package = types.ModuleType(package_name)
            package.__path__ = [candidate.path]
            package.__package__ = package_name
            package.__file__ = candidate.entry_point
            sys.modules[package_name] = package
            module_name = package_name + ".main"
            spec = importlib.util.spec_from_file_location(module_name, candidate.entry_point)
        else:
            module_name = namespace
            spec = importlib.util.spec_from_file_location(module_name, candidate.entry_point)
        if spec is None or spec.loader is None:
            raise ImportError("could not create an import specification")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        return module, namespace

    @staticmethod
    def _unload_namespace(namespace):
        for name in tuple(sys.modules):
            if name == namespace or name.startswith(namespace + "."):
                sys.modules.pop(name, None)

    def prepare_run(self, extension_id):
        self.refresh()
        candidate = next((item for item in self.candidates if item.id == extension_id), None)
        if candidate is None:
            raise LookupError("script '{}' is not installed".format(extension_id))
        if candidate.status in ("invalid", "duplicate"):
            raise RuntimeError(candidate.error or "script is not runnable")
        self._run_counter += 1
        run_id = "{}-{}".format(extension_id, self._run_counter)
        facade = PyfaFacade(self, candidate, run_id)
        namespace = None
        try:
            module, namespace = self._load_module(candidate, run_id)
            run = getattr(module, "run", None)
            if not callable(run):
                raise AttributeError("script must export run(pyfa)")
            window = run(facade)
            if not isinstance(window, WindowSpec):
                raise TypeError("run(pyfa) must return pyfa.ui.window(...)")
            if window.script_id != extension_id or window.run_id != run_id:
                raise ValueError("window definition belongs to another script run")
        except (KeyboardInterrupt, SystemExit):
            if namespace is not None:
                self._unload_namespace(namespace)
            raise
        except Exception as ex:
            if namespace is not None:
                self._unload_namespace(namespace)
            candidate.status = "run failed"
            candidate.error = str(ex)
            candidate.traceback = traceback.format_exc()
            pyfalog.error("Failed to run script {}:\n{}", extension_id, candidate.traceback)
            raise RuntimeError(candidate.error) from ex
        session = ScriptSession(candidate, module, facade, window, namespace, run_id)
        self._prepared_sessions[run_id] = session
        self._facades[run_id] = facade
        return session

    def commit_run(self, session):
        if self._prepared_sessions.pop(session.run_id, None) is not session:
            raise RuntimeError("script run is no longer pending")
        old = self._sessions.get(session.candidate.id)
        self._sessions[session.candidate.id] = session
        session.candidate.status = "running"
        session.candidate.error = None
        session.candidate.traceback = None
        recent = [item for item in self.recent_ids if item != session.candidate.id]
        self.settings["recent_ids"] = [session.candidate.id] + recent[:9]
        pyfalog.info("Running script {}", session.candidate.id)
        return old

    def discard_run(self, session):
        self._prepared_sessions.pop(session.run_id, None)
        self._facades.pop(session.run_id, None)
        self._cancel_session_queries(session.run_id)
        self._unload_namespace(session.namespace)

    def close_run(self, session):
        if self._sessions.get(session.candidate.id) is session:
            self._sessions.pop(session.candidate.id, None)
            if session.candidate.status == "running":
                session.candidate.status = "available"
        self._facades.pop(session.run_id, None)
        self._cancel_session_queries(session.run_id)
        self._unload_namespace(session.namespace)

    @property
    def sessions(self):
        return tuple(self._sessions.values())

    def shutdown(self):
        for session in tuple(self._sessions.values()):
            self.close_run(session)
        for session in tuple(self._prepared_sessions.values()):
            self.discard_run(session)
        if self._query_executor is not None:
            for cancellation in self._query_cancellations.values():
                cancellation.set()
            self._query_executor.shutdown(wait=False, cancel_futures=True)
            self._query_executor = None

    def subscribe(self, callback):
        if callback not in self._subscribers:
            self._subscribers.append(callback)

    def unsubscribe(self, callback):
        if callback in self._subscribers:
            self._subscribers.remove(callback)

    def notify_changed(self):
        try:
            import wx
            if not wx.IsMainThread():
                wx.CallAfter(self.notify_changed)
                return
        except (ImportError, AttributeError):
            pass
        for callback in tuple(self._subscribers):
            try:
                callback()
            except Exception:
                pyfalog.error("Scripting data-change subscriber failed:\n{}", traceback.format_exc())

    def execute_query(self, query, run_id=None):
        operation_key = self._operation_key(query, run_id)
        self._query_operations[operation_key] = query
        dependency = self._operation_dependency(query)
        if dependency is not None:
            self._query_dependencies[operation_key] = dependency
        generation = self._query_generations.get(operation_key, 0)
        key = (operation_key, generation)
        result = self._query_results.get(key)
        if result is not None:
            return result
        placeholder = QueryResult("loading")
        if key not in self._query_inflight:
            self._query_inflight.add(key)
            self._query_results[key] = placeholder
            if self._query_executor is None:
                self._query_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="pyfa-script-query")
            cancellation = Event()
            self._query_cancellations[key] = cancellation
            facade = self._facades.get(run_id)
            api = facade.data if facade is not None else self.data

            def publish(partial, query_key=key, query_generation=generation,
                        query_operation_key=operation_key):
                if (query_operation_key not in self._query_operations or
                        query_generation != self._query_generations.get(query_operation_key, 0)):
                    return
                self._query_results[query_key] = partial
                self.notify_changed()

            def execute(operation):
                return api.execute(operation, publish, cancellation)

            # Keep the conventional Executor.submit(callable, operation)
            # shape. Besides making test executors straightforward, this
            # prevents the progress/cancellation plumbing from becoming part
            # of the executor contract.
            future = self._query_executor.submit(execute, query)

            def completed(done, query_key=key, query_generation=generation,
                          query_operation_key=operation_key):
                try:
                    result = done.result()
                except Exception as ex:
                    result = QueryResult("error", error=str(ex))
                self._query_inflight.discard(query_key)
                self._query_cancellations.pop(query_key, None)
                # A fit or price change may invalidate an operation while its
                # worker is still running. Never republish that stale result;
                # the current generation is allowed to start its own worker.
                if (query_operation_key in self._query_operations and
                        query_generation == self._query_generations.get(query_operation_key, 0)):
                    self._query_results[query_key] = result
                    self.notify_changed()

            future.add_done_callback(completed)
        # Price completion can invalidate a loading result on another thread
        # between scheduling the worker and this return. The worker will publish
        # a fresh result and notify the panel; returning loading is correct here.
        return self._query_results.get(key, placeholder)

    @staticmethod
    def _operation_key(operation, run_id=None):
        cache_key = getattr(operation, "cache_key", None)
        return run_id, repr(cache_key() if callable(cache_key) else operation)

    def _cancel_session_queries(self, run_id):
        operation_keys = {key for key in self._query_operations if key[0] == run_id}
        for operation_key in operation_keys:
            generation = self._query_generations.get(operation_key, 0)
            key = (operation_key, generation)
            cancellation = self._query_cancellations.pop(key, None)
            if cancellation is not None:
                cancellation.set()
            self._query_inflight.discard(key)
            self._query_operations.pop(operation_key, None)
            self._query_dependencies.pop(operation_key, None)
            self._query_generations.pop(operation_key, None)
            for result_key in tuple(self._query_results):
                if result_key[0] == operation_key:
                    self._query_results.pop(result_key, None)

    def invalidate_queries(self, loading_only=False, fit_ids=None):
        operation_keys = set(self._query_operations)
        if fit_ids is not None:
            fit_ids = frozenset(fit_ids)
            operation_keys = {
                key for key in operation_keys
                if self._operation_depends_on_fits(
                    key, self._query_operations[key], fit_ids)
            }
        for operation_key in operation_keys:
            old_generation = self._query_generations.get(operation_key, 0)
            old_key = (operation_key, old_generation)
            old_result = self._query_results.get(old_key)
            cancellation = self._query_cancellations.get(old_key)
            if cancellation is not None:
                cancellation.set()
            new_generation = old_generation + 1
            self._query_generations[operation_key] = new_generation
            for key in tuple(self._query_results):
                if key[0] == operation_key:
                    self._query_results.pop(key, None)
            if loading_only and old_result is not None and old_result.status != "loading":
                self._query_results[(operation_key, new_generation)] = old_result

    def _operation_depends_on_fits(self, operation_key, operation, fit_ids):
        from service.scripting.query import Query
        from service.scripting.experiments import Experiment
        from service.scripting.mutations import MutationAnalysis

        if isinstance(operation, Experiment):
            previous = self._query_dependencies.get(operation_key)
            current = self._operation_dependency(operation)
            # FIT_CHANGED is also emitted when the user merely selects a fit.
            # An experiment needs recalculation only when the saved fitting inputs
            # have a new modification version, not when it becomes active.
            if previous is not None:
                return previous[0] in fit_ids and current != previous
            return current is not None and current[0] in fit_ids
        if isinstance(operation, Query):
            return (operation.root_kind or operation.kind) == "fit"
        if isinstance(operation, MutationAnalysis):
            return False
        return True

    @staticmethod
    def _operation_dependency(operation):
        from service.scripting.experiments import Experiment

        if not isinstance(operation, Experiment):
            return None
        import eos.db
        with eos.db.sd_lock:
            if operation.fit_id is not None:
                source = eos.db.getFit(operation.fit_id)
            else:
                requested_name = operation.fit_name.casefold()
                matches = [fit for fit in eos.db.getFitList()
                           if str(getattr(fit, "name", "")).casefold() == requested_name]
                source = matches[0] if len(matches) == 1 else None
            dependency = ((getattr(source, "ID", None), getattr(source, "modified", None))
                          if source is not None else None)
        if source is None:
            return None
        return dependency

    def ensure_prices(self, references):
        entities = []
        for reference in references:
            if not isinstance(reference, Reference):
                raise TypeError("ensure_prices expects public references")
            obj, kind = reference._api._object(reference._token)
            if kind == "fit":
                entities.extend([obj.ship] + [entity for collection in (
                    obj.modules, obj.drones, obj.fighters, obj.cargo, obj.boosters, obj.appliedImplants)
                    for entity in collection if not getattr(entity, "isEmpty", False)])
            else:
                entities.append(obj)
        items = set()
        for entity in entities:
            item = getattr(entity, "item", None)
            if item is None and hasattr(entity, "price") and hasattr(entity, "ID"):
                item = entity
            if item is not None:
                items.add(item)
        from eos.saveddata.price import PriceStatus
        new_items = {item for item in items
                     if item.ID not in self.price_loading
                     and item.price.status != PriceStatus.notSupported
                     and ((item.price.status == PriceStatus.initialized and item.ID not in self.price_attempted)
                          or (item.price.status != PriceStatus.initialized and not item.price.isValid()))}
        if not new_items:
            return
        ids = {item.ID for item in new_items}
        self.price_loading.update(ids)

        def completed(_prices):
            self.price_loading.difference_update(ids)
            self.price_attempted.update(ids)
            self.invalidate_queries(loading_only=True)
            self.notify_changed()

        from service.price import Price
        try:
            Price.getInstance().getPrices(new_items, completed, fetchTimeout=30)
        except Exception:
            self.price_loading.difference_update(ids)
            self.price_attempted.update(ids)
            self.price_errors.update(ids)
            self.invalidate_queries(loading_only=True)
            pyfalog.error("Unable to queue script price request:\n{}", traceback.format_exc())
            self.notify_changed()


def initialize(directory=None):
    return ScriptingService.initialize(directory)


def shutdown():
    if ScriptingService._instance is not None:
        ScriptingService._instance.shutdown()
