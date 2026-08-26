# Python scripting in Pyfa

Pyfa's scripting engine lets trusted Python scripts query Pyfa data, run
read-only fitting experiments, and display results in resizable standalone
windows. Scripts run inside Pyfa with the same filesystem, account, and
network permissions as Pyfa. There is no security sandbox: inspect and trust a
script before enabling it.

This page is the starting point for the complete scripting reference:

- [UI elements and windows](scripting/ui.md)
- [Data, entities, fields, and queries](scripting/data.md)
- [Datasets and fitting experiments](scripting/experiments.md)
- [Bundled examples and recipes](scripting/examples.md)
- [`scripting-api.pyi`](scripting-api.pyi), for editor completion and
  static type checking

Installed builds expose the same offline pages through **Scripts → Scripting
Documentation**.

## Install and run a script

1. Open **Scripts → Open Scripts Folder**.
2. Copy an extension folder or a loose `.py` script into that directory.
3. Open **Scripts → Script Hub** and select **Refresh**.
4. Select the script and press **Run**, or double-click it.

Scripts are never imported or executed at startup. Refresh reads metadata only.
Run loads the current source and opens one floating, resizable result window.
Edit a script and run it again to atomically reload it without restarting Pyfa;
the previous working window is retained if the new run fails.

Bundled examples live under `examples/scripts`. Copy the entire example folder
to the Scripts directory. Copying only its `main.py` makes it a loose script,
which requires a literal top-level `SCRIPT_METADATA` value.

## Extension formats

The recommended format is a folder extension:

```text
<saved-data>/scripts/
  org.example.my-script/
    manifest.json
    main.py
    helpers.py
```

`manifest.json` contains literal JSON metadata:

```json
{
  "id": "org.example.my-script",
  "name": "My Script",
  "version": "1.0.0",
  "description": "An optional description.",
  "author": "Optional Author"
}
```

A loose file uses the equivalent literal declaration:

```python
SCRIPT_METADATA = {
    "id": "org.example.my-script",
    "name": "My Script",
    "version": "1.0.0",
}
```

Metadata is parsed without executing the script. IDs are 3–128 lowercase
letters, digits, dots, underscores, or hyphens; the first character must be a
letter or digit. Folder and loose extensions share one ID namespace, and every
copy of a duplicated ID is rejected.

Folder extensions may use relative imports such as
`from .helpers import calculate`. Loose extensions are single-file extensions.
Third-party packages and native extensions are not guaranteed to be present in
packaged Pyfa builds.

## Run contract

Every script exports `run(pyfa)` and returns exactly one window definition:

```python
def render(context):
    fit = context.active_fit
    if fit is None:
        return pyfa.ui.text("Open a fit to use this window.")
    return pyfa.ui.stat("DPS", fit.read("fit.dps.total"), "DPS")


def run(pyfa_facade):
    global pyfa
    pyfa = pyfa_facade
    return pyfa.ui.window(
        title="My Overview",
        render=render,
        initial_size=(1000, 700),
    )
```

`title` defaults to the metadata name and `initial_size` defaults to 1000×700.
Pyfa validates import, `run()`, and the window definition before replacing an
existing run. Closing or replacing the window cancels its owned work and unloads
its module namespace. Put calculations in queries or experiments invoked from
the render callback; `run()` itself executes on the UI thread and must return
quickly.

The supported API is intentionally read-only. Do not import Pyfa internals such
as `gui`, `eos`, `service`, wxPython, SQLAlchemy models, or price-provider code.
Those modules are private even though trusted Python code cannot be prevented
from importing them.

## The public facade

`run(pyfa)` receives:

| Member | Meaning |
| --- | --- |
| `pyfa.script` | Immutable `id`, `name`, `version`, `description`, `author`, `source_type`, and `path`. |
| `pyfa.log` | `debug`, `info`, `warning`/`warn`, `error`, and `exception`. |
| `pyfa.data` | Read-only data, queries, datasets, and experiments. |
| `pyfa.ui` | Window definition and declarative UI factories. |
| `pyfa.capabilities` | Frozen set of supported capabilities. |
| `pyfa.has_capability(name)` | Tests a capability before using an optional feature. |

The scripting system is an unreleased alpha: there are no API
version promises or compatibility layers yet. The documented surface is the
only current contract and may change while prototyping continues.

Copy the packaged `docs/scripting-api.pyi` file into an extension development
project for completion and type checking. It describes objects Pyfa supplies;
scripts do not import it at runtime.

## Rendering and asynchronous work

`render(context)` runs on the wx main thread and returns one declarative widget
tree. `context` exposes:

- `data`, the extension's versioned data API.
- `active_fit` and `open_fits`, evaluated when accessed.
- `state.get(key, default)` and `state.set(key, value)` for window-local,
  session-only primitive state.
- `refresh()` to request a coalesced rerender.
- `ensure_prices(references)` to request nonblocking market prices.
- `execute(query_or_experiment_or_mutation_analysis)` to receive a `QueryResult`.

Queries and experiments may initially return `status == "loading"`. Return a
widget using that result; Pyfa rerenders the window as work completes. Never
busy-wait or run fitting calculations in `render()`.

## Errors and troubleshooting

- **missing top-level literal SCRIPT_METADATA**: the file is directly inside
  the Scripts directory. Add literal metadata or copy its containing extension
  folder instead.
- **run failed**: inspect Error Details in the Script Hub and the Pyfa log. A
  previously working run remains open.
- **Unable to render this script window**: the render callback raised an error;
  the full traceback is in the latest Pyfa log.
- **Loading never finishes**: check the traceback first, then verify that the
  query is executed through `context.execute()` and the source fit still exists.
- **Price values stay loading/unavailable**: verify Pyfa's configured market
  source and system. Apply cheap catalog filters before selecting price fields.

Use meaningful metadata versions for distributed script releases. Local edits
do not require a version change because every hot rerun receives a fresh cache.
