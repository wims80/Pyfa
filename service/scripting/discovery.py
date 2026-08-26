import ast
import json
import os
import re

from service.scripting.models import ScriptCandidate, ScriptMetadata


ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,127}$")
REQUIRED_FIELDS = ("id", "name", "version")
OPTIONAL_FIELDS = ("description", "author")


def _metadata(value):
    if not isinstance(value, dict):
        raise ValueError("metadata must be an object")
    if "api_version" in value:
        raise ValueError("metadata field 'api_version' is not used by the alpha scripting API; remove it")
    for field in REQUIRED_FIELDS:
        if field not in value:
            raise ValueError("missing required metadata field '{}'".format(field))
    for field in ("id", "name", "version") + OPTIONAL_FIELDS:
        if field in value and not isinstance(value[field], str):
            raise ValueError("metadata field '{}' must be a string".format(field))
    if not ID_RE.fullmatch(value["id"]):
        raise ValueError("invalid extension id '{}'".format(value["id"]))
    return ScriptMetadata(
        id=value["id"], name=value["name"], version=value["version"],
        description=value.get("description"),
        author=value.get("author"))


def _folder_candidate(path):
    candidate = ScriptCandidate(path=path, source_type="folder", entry_point=os.path.join(path, "main.py"))
    manifest = os.path.join(path, "manifest.json")
    try:
        with open(manifest, "r", encoding="utf-8") as stream:
            candidate.metadata = _metadata(json.load(stream))
        if not os.path.isfile(candidate.entry_point):
            raise ValueError("missing entry point main.py")
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as ex:
        candidate.status = "invalid"
        candidate.error = str(ex)
    return candidate


def _literal_metadata(tree):
    found = None
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else (node.target,)
            if any(isinstance(target, ast.Name) and target.id == "SCRIPT_METADATA" for target in targets):
                if found is not None:
                    raise ValueError("SCRIPT_METADATA must be declared exactly once")
                found = ast.literal_eval(node.value)
    if found is None:
        raise ValueError(
            "missing top-level literal SCRIPT_METADATA; loose .py files require metadata, "
            "or place main.py inside an extension folder containing manifest.json")
    return found


def _loose_candidate(path):
    candidate = ScriptCandidate(path=path, source_type="loose", entry_point=path)
    try:
        with open(path, "r", encoding="utf-8") as stream:
            tree = ast.parse(stream.read(), filename=path)
        candidate.metadata = _metadata(_literal_metadata(tree))
    except (OSError, SyntaxError, ValueError, TypeError) as ex:
        candidate.status = "invalid"
        candidate.error = str(ex)
    return candidate


def discover(directory):
    """Discover extension metadata without importing or executing extension code."""
    os.makedirs(directory, exist_ok=True)
    candidates = []
    try:
        entries = sorted(os.scandir(directory), key=lambda entry: entry.name.lower())
    except OSError:
        return candidates
    for entry in entries:
        if entry.name.startswith((".", "_")):
            continue
        if entry.is_dir() and os.path.isfile(os.path.join(entry.path, "manifest.json")):
            candidates.append(_folder_candidate(entry.path))
        elif entry.is_file() and entry.name.endswith(".py"):
            candidates.append(_loose_candidate(entry.path))

    by_id = {}
    for candidate in candidates:
        if candidate.metadata is not None:
            by_id.setdefault(candidate.id, []).append(candidate)
    for extension_id, matches in by_id.items():
        if len(matches) < 2:
            continue
        paths = ", ".join(candidate.path for candidate in matches)
        for candidate in matches:
            candidate.status = "duplicate"
            candidate.error = "duplicate extension id '{}': {}".format(extension_id, paths)
    return candidates
