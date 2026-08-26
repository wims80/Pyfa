# Python Scripting Engine for Pyfa

## Summary

Implement a trusted Python-only extension system using the interpreter already bundled with Pyfa. Extensions can read a stable public catalog of fit, item, character, attribute, computed-stat, and market-price data, compare arbitrary values, and create declarative panels in the existing Stats and Additions areas.

The implementation must work in source and frozen binary distributions without requiring users to install Python, pip, or another runtime.

## Product Decisions

- Python 3 is the only supported scripting language.
- Scripts are trusted executable extensions, not sandboxed content. Show this warning before enabling them.
- The supported API is read-only in v1: scripts may inspect and compare data but may not modify fits.
- Scripts create UI through Pyfa-owned declarative components. Direct wxPython or internal Pyfa imports are unsupported, though trusted Python cannot be securely prevented from using them.
- Panels may be placed in the right-side Stats area or as tabs in Additions.
- Support both manifest-based extension folders and loose Python files.
- Discovered scripts are disabled by default. Enabling, disabling, installing, or replacing a script takes effect after restarting Pyfa.
- No hot unloading or hot execution.
- Arbitrary pip dependencies are unsupported. Folder extensions may contain pure-Python helper modules loaded under their own namespace.
- Script state is session-only in v1. Persistent script settings, custom windows, menus, graphs, fit mutations, and raw ESI access are out of scope.

## Implementation Changes

### 1. Discovery, metadata, and lifecycle

Create a scripting service under `service/scripting/` and initialize it after configuration, logging, saved-data schema setup, and eos initialization, but before `MainFrame` is constructed. This allows scripts to register panel descriptors before Stats and Additions build their pages.

Use `${config.savePath}/scripts` as the extension directory and create it automatically.

Support these formats:

```text
scripts/
  org.example.compare-fits/
    manifest.json
    main.py
    helpers.py
  simple_comparison.py
```

Folder manifests must use:

```json
{
  "id": "org.example.compare-fits",
  "name": "Compare Fits",
  "version": "1.0.0",
  "api_version": 1,
  "description": "Compares selected fit statistics.",
  "author": "Example Author"
}
```

- Require `id`, `name`, `version`, and `api_version`.
- Treat `description` and `author` as optional strings.
- Fix the entry point as `main.py`; do not make it configurable in v1.
- Validate IDs with `^[a-z0-9][a-z0-9._-]{2,127}$`.
- Reject missing entry points, invalid field types, unsupported API versions, and malformed JSON without executing code.
- Ignore unknown manifest fields for forward compatibility.

Loose `.py` files must declare the same metadata as a top-level literal:

```python
SCRIPT_METADATA = {
    "id": "org.example.simple-comparison",
    "name": "Simple Comparison",
    "version": "1.0.0",
    "api_version": 1,
}
```

Read this value with `ast.parse` and `ast.literal_eval`; do not execute a disabled script to discover its metadata. Ignore hidden files and files beginning with `_`.

Handle duplicate extension IDs by marking every conflicting candidate invalid and executing none of them. Display the conflicting paths in Preferences and logs.

Store enabled IDs in the existing settings system under `pyfaScriptingSettings`. Discovery never implies enablement. Preserve enabled IDs when an extension temporarily disappears, but show it as missing.

Load enabled scripts with `importlib` in a synthetic `_pyfa_user_scripts` namespace without permanently adding extension paths to `sys.path`. Folder extensions must support relative imports of local pure-Python helpers. Loose scripts remain single-file extensions.

Every script must export:

```python
def activate(pyfa):
    ...
```

It may optionally export:

```python
def deactivate(pyfa):
    ...
```

- Execute `activate()` transactionally: collect registrations and commit them only if activation returns successfully.
- On syntax, import, or activation failure, discard partial registrations, record the traceback, and continue launching Pyfa.
- Call successful `deactivate()` functions in reverse activation order during normal shutdown; catch and log failures.
- Do not attempt runtime unloading.
- Expose API version `1` and reject other versions with a clear status.
- Add per-script log adapters that prefix messages with the extension ID.

### 2. Stable public data API

Pass each script a `pyfa` API facade. Do not pass raw eos, SQLAlchemy, service, MainFrame, or wx objects.

Expose:

```python
pyfa.api_version
pyfa.script
pyfa.log
pyfa.data
pyfa.ui
```

Define immutable public metadata/value records:

```python
ParameterInfo(
    id,
    label,
    scope,
    value_type,
    unit,
    description,
    asynchronous,
)

ParameterValue(
    value,
    status,       # "ready", "loading", "unavailable", or "error"
    unit,
    error,
)
```

Provide the following data operations:

```python
pyfa.data.active_fit()
pyfa.data.open_fits()
pyfa.data.fit(fit_id)
pyfa.data.item(type_id)
pyfa.data.parameters(subject_or_scope=None)
```

Return immutable reference wrappers with:

```python
ref.kind
ref.id
ref.name
ref.read(parameter_id)          # ParameterValue
ref.value(parameter_id, default=None)
ref.parameters()                # tuple[ParameterInfo, ...]
ref.children(collection_id)     # tuple of reference wrappers
```

Support reference kinds for fits, ships, modules, drones, fighters, cargo, implants, boosters, characters, and static items. Fit children must include the ship, character, modules, drones, fighters, cargo, implants, boosters, projected modules, projected drones, and projected fighters where applicable.

Build a versioned parameter catalog that covers:

- Identity, type, name, quantity, state, slot, group, category, and meta information.
- Every raw static EVE item attribute using `item.attribute.<attribute_name>`.
- Base and modified attributes of fitted entities using `entity.attribute.base.<attribute_name>` and `entity.attribute.modified.<attribute_name>`.
- Attribute labels, units, and descriptions from existing eos attribute metadata.
- Every value represented by the existing built-in Stats views: fitting resources, resistances, EHP and tank, recharge, firepower, volley, mining, outgoing repairs, capacitor, targeting, mobility, bombing, and prices.
- Character skill levels using `character.skill.<type_id>.level`.
- Price categories matching the current price panel, including ship, fittings, drones/fighters, cargo, character, and total.

Resolvers must call the same eos and service calculations used by existing UI rather than recalculating formulas independently. Returned values must be primitives or `None`; do not expose mutable internal objects.

Market prices must use `service.price.Price`, including the user's configured source and system. Do not expose provider-specific APIs or describe prices as ESI data.

Expose `RenderContext.ensure_prices(references)` for nonblocking price retrieval. It must:

- Deduplicate outstanding requests.
- Return immediately.
- Represent unresolved prices as `ParameterValue(status="loading")`.
- Publish a scripting-data-changed notification on completion.
- Cause affected panels to rerender on the wx main thread.
- Surface fetch failures as unavailable/error values without crashing scripts or Pyfa.

### 3. Declarative UI API

A script registers panels during activation:

```python
pyfa.ui.register_panel(
    id="fit-comparison",
    title="Fit Comparison",
    location="additions",
    order=100,
    render=render,
)
```

- `id` must be unique within the extension and is globally namespaced with the script ID.
- `location` accepts only `"stats"` or `"additions"`.
- `order` defaults to `100`, with stable secondary ordering by script and panel ID.
- `render(context)` runs on the wx main thread and returns a declarative widget tree.
- Registrations outside activation are rejected.

Provide these host-owned factories:

```python
pyfa.ui.column(*children)
pyfa.ui.row(*children)
pyfa.ui.group(title, *children)
pyfa.ui.text(text)
pyfa.ui.stat(label, value, unit=None, tooltip=None, icon=None)
pyfa.ui.compare(label, left, right, unit=None)
pyfa.ui.table(columns, rows)
pyfa.ui.select(key, label, options, default=None)
pyfa.ui.checkbox(key, label, default=False)
pyfa.ui.button(label, handler)
pyfa.ui.separator()
```

`RenderContext` must provide:

```python
context.data
context.active_fit
context.open_fits
context.state.get(key, default=None)
context.state.set(key, value)
context.refresh()
context.ensure_prices(references)
```

- State is isolated per panel instance and lasts until Pyfa exits.
- Select and checkbox controls update their keyed state automatically before rerendering.
- Button handlers receive the current context.
- Options are `(value, label)` pairs containing primitive values.
- Widget definitions must be immutable and validated before rendering.
- `stat` and `compare` accept primitives or `ParameterValue`.
- Numeric comparisons display left, right, absolute delta, and percentage delta when the right value is nonzero.
- Text and boolean comparisons display equality/inequality.
- Loading, unavailable, division-by-zero, and mismatched-type states render a neutral placeholder rather than raising.
- Icon names refer only to a documented set of existing Pyfa bitmap IDs; unknown icons fall back to no icon.

Render widgets with existing wx controls, sizers, `TogglePanel`, `ChromeNotebook`, bitmap loading, and number-formatting helpers so scripted UI follows Pyfa styling.

Refactor the existing panel hosts:

- Stats appends enabled script panels after configured built-in stat views while retaining current built-in settings behavior.
- Additions keeps all built-in tabs and appends script tabs using dynamic ID/page mappings instead of relying solely on the static `PANES` list.
- Inactive Additions script tabs are marked dirty and rerender when selected rather than performing unnecessary work.
- Stats panels rerender when their relevant fit is active.
- Coalesce repeated refresh requests with `wx.CallAfter`.

Rerender panels on active-fit changes, fit updates/removal, character changes, and scripting price completion. A rendering or event-handler exception must replace only that panel's contents with a concise error message and log the full traceback. Other panels and Pyfa must continue operating.

### 4. Script management UI

Add a Scripts page to Preferences using the existing `PreferenceView` registry.

Display:

- Name, ID, version, author, source type, path, API version, enabled state, and current status.
- Validation, duplicate-ID, unsupported-version, import, and activation failures.
- A prominent warning that enabled scripts run with the user's full account and filesystem privileges.
- A checkbox for each valid discovered script.
- "Open Scripts Folder" and "Refresh List" buttons.
- A "Restart required" notice after enablement changes.

Refreshing performs metadata discovery only. It must never execute newly discovered or newly enabled scripts in the current process.

Opening the folder must use the platform-appropriate safe launcher and handle launcher failures with a dialog rather than crashing.

### 5. Documentation, example, and packaging

Add scripting documentation covering:

- Trust and security implications.
- Both installation formats.
- Enable/restart workflow.
- Complete API version 1 reference.
- Supported parameter scopes and dynamic attribute key patterns.
- Asynchronous price behavior.
- Supported declarative widgets.
- Frozen-build import limitations.
- Unsupported direct imports, arbitrary pip packages, native extensions, and hot reload.
- Compatibility policy: API v1 remains stable within Pyfa releases; incompatible changes require a new API version.

Add a complete folder-based example extension that:

- Lets the user select two open fits.
- Compares total, weapon, and drone DPS; volley; EHP; speed; align time; capacitor stability; total price; and cost per DPS.
- Compares at least one ship base attribute against its modified fitted value.
- Uses an Additions tab plus a compact Stats panel.
- Handles no fit, one fit, missing prices, zero DPS, and closed-fit cases.
- Uses a local helper module to verify namespaced relative imports.

Add a minimal loose-file example using `SCRIPT_METADATA`.

Include the scripting documentation and examples in Windows and macOS PyInstaller data lists and the Linux AppImage contents. Do not add a scripting runtime dependency: the existing bundled Python interpreter is the runtime.

## Public Interfaces

Treat these as the supported v1 compatibility surface:

- Extension metadata schema.
- `activate(pyfa)` and optional `deactivate(pyfa)`.
- The `pyfa` facade and its logging, data, UI, and panel registration methods.
- Reference wrappers, `ParameterInfo`, and `ParameterValue`.
- Parameter IDs and dynamic attribute-key patterns.
- Declarative widget factories and render-context behavior.

Everything under `gui`, `eos`, `service`, SQLAlchemy models, wxPython, and provider-specific price modules remains private and unsupported for scripts.

## Test Plan

Add focused automated tests for:

- Folder and loose-file discovery without code execution.
- Metadata validation, AST literal parsing, invalid IDs, malformed manifests, missing entry points, duplicate IDs, and unsupported API versions.
- Default-disabled behavior and persisted enablement.
- Successful activation/deactivation and transaction rollback after partial registration.
- Syntax, import, activation, render, callback, and shutdown errors being contained and logged.
- Folder-relative helper imports without changing global `sys.path`.
- Public references never exposing raw mutable eos objects.
- Parameter enumeration and resolution for representative fits, items, fitted modules, modified attributes, characters, and all built-in stat categories.
- Price loading, deduplication, success, failure, and rerender notification using a mocked price service.
- Numeric, percentage, string, boolean, unavailable, loading, zero-denominator, and type-mismatch comparisons.
- Widget-tree validation and panel ID/location conflicts.
- Stable ordering and dynamic mapping of built-in and script panels.
- No-script startup preserving existing behavior.

Run:

```text
python -m pytest tests
flake8 --exclude=.svn,CVS,.bzr,.hg,.git,__pycache__,venv,tests,.tox,build,dist,__init__.py,floatspin.py --ignore=E121,E126,E127,E128,E203,E731,F401,E722,E741 service gui eos utils config.py pyfa.py --max-line-length=165
```

Perform packaged smoke tests on Windows, macOS, and Linux:

1. Launch on a machine without a separately installed Python runtime.
2. Confirm both extension formats are discovered but disabled.
3. Enable the examples, restart, and confirm both panel placements appear.
4. Open and modify two fits and confirm comparisons update.
5. Trigger price retrieval and confirm loading and completed values.
6. Break one script and confirm Pyfa and other scripts still launch.
7. Disable scripts, restart, and confirm their UI is removed.

## Acceptance Criteria and Assumptions

- Binary users install no runtime or package manager.
- Disabled scripts are never executed.
- One failing script or panel cannot terminate normal Pyfa startup or other panels, except that trusted code can still deliberately hang or terminate the in-process application.
- Scripts can compare any documented computed parameter and any available base/modified EVE attribute across public entity references.
- Script panels visually reuse Pyfa's existing UI components and update with application data changes.
- Market prices flow through Pyfa's existing unified price service.
- Existing fits, settings, built-in Stats views, and Additions tabs remain backward compatible.
- No saved-data database migration is required; only the existing settings provider and new scripts directory are used.
