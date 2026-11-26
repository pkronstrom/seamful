"""Planning and applying a set of recipes."""

import contextlib
import hashlib
import shutil
import subprocess
import tomllib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

import tomlkit

from seamful import bones, gitops, manifest, shapes, weight
from seamful.appmap import ROOT
from seamful.errors import SeamfulError
from seamful.extract import extract, language_of
from seamful.manifest import Instance, Manifest
from seamful.project import Project
from seamful.recipes import Recipe, digest, find_recipe, recipe_files, substitute


@dataclass(frozen=True)
class PlannedOp:
    instance: str
    op: str
    target: str  # a path, "file:key", or a dependency list


@dataclass
class _Step:
    recipe: Recipe
    id: str
    params: dict[str, str]
    bound: dict[str, str]
    ops: list[PlannedOp] = field(default_factory=list)
    actions: list[tuple] = field(default_factory=list)  # what apply does, in order
    adopt: bool = False  # record the recipe only: none of its scaffold, none of its suggestions
    # with `adopt`, the parts found in the code, as `[parts]` entries to add to bones that
    # declare none yet: name -> fields
    draft: dict[str, dict] = field(default_factory=dict)

    @property
    def commit(self) -> str:
        """The subject of the commit that applying this step makes."""
        return f"scaffold: {'adopt' if self.adopt else 'add'} {self.id}"


def _instance_id(name: str) -> str:
    return f"{name}@project"


def _sub(value, params: dict[str, str]):
    if isinstance(value, str):
        return substitute(value, params)
    if isinstance(value, list):
        return [_sub(v, params) for v in value]
    if isinstance(value, dict):
        return {k: _sub(v, params) for k, v in value.items()}
    return value


def _commands(recipe: Recipe, root: Path) -> dict[str, list[str]]:
    """The recipe's commands that the project has what they need for: one with `when` only
    when that file has that key."""
    read = weight.reader(root)
    return {
        name: list(command)
        for name, command in recipe.commands.items()
        if name not in recipe.when or weight.lookup(read, recipe.when[name]) is not None
    }


def _order(recipes: list[Recipe], existing: Manifest) -> list[tuple[Recipe, dict[str, str]]]:
    """Bind every `needs` kind and order the set so providers come first."""
    bound: dict[str, dict[str, str]] = {}
    edges: dict[str, list[str]] = {}
    for recipe in recipes:
        bound[recipe.name], edges[recipe.name] = {}, []
        for need in recipe.needs:
            kind, optional = need.removesuffix("?"), need.endswith("?")
            offers = [r.name for r in recipes if r is not recipe and kind in r.kinds()]
            if len(offers) > 1:
                raise SeamfulError(
                    f"{recipe.name} needs '{kind}', offered by several: {', '.join(offers)}"
                )
            if offers:
                bound[recipe.name][kind] = _instance_id(offers[0])
                edges[recipe.name].append(offers[0])
            elif (instance := existing.instance_for_kind(kind)) is not None:
                bound[recipe.name][kind] = instance.id
            elif not optional:
                raise SeamfulError(f"{recipe.name} needs '{kind}'")

    ordered: list[str] = []
    visiting: list[str] = []

    def visit(name: str) -> None:
        if name in ordered:
            return
        if name in visiting:
            loop = [*visiting[visiting.index(name) :], name]
            raise SeamfulError(f"needs cycle: {' -> '.join(loop)}")
        visiting.append(name)
        for dependency in edges[name]:
            visit(dependency)
        visiting.pop()
        ordered.append(name)

    for recipe in recipes:
        visit(recipe.name)
    by_name = {r.name: r for r in recipes}
    return [(by_name[name], bound[name]) for name in ordered]


def _render_files(recipe: Recipe, op: dict, params: dict[str, str]) -> dict[str, str]:
    source = recipe.path / op.get("from", "templates/")
    if not source.is_dir():
        raise SeamfulError(f"{recipe.name}: no folder '{op.get('from')}' in the recipe")
    rendered = {}
    for relative in recipe_files(source):
        target = substitute(relative.as_posix(), params)
        if PurePosixPath(target).is_absolute() or ".." in PurePosixPath(target).parts:
            raise SeamfulError(f"{recipe.name} would write outside the project: {target}")
        rendered[target] = substitute((source / relative).read_text(), params)
    return rendered


def _overlaps(a: str, b: str) -> bool:
    """True when one dotted key is a strict ancestor of the other."""
    pa, pb = a.split("."), b.split(".")
    shorter = min(len(pa), len(pb))
    return len(pa) != len(pb) and pa[:shorter] == pb[:shorter]


def _lookup(data: dict, key: str) -> tuple[bool, object]:
    node: object = data
    for part in key.split("."):
        if not isinstance(node, dict):
            return True, node  # a value sits where a table is needed
        if part not in node:
            return False, None
        node = node[part]
    return True, node


SNAP = ".snap"  # ends the name of every file of a snapshot


def _snapshot(recipe: Recipe, folder: Path) -> None:
    """Copy the recipe into `folder`, each file with `.snap` after its name: a snapshot is a
    record, and no linter, formatter or test run of the project may take it for source."""
    for relative in recipe_files(recipe.path):
        target = folder / relative.parent / (relative.name + SNAP)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(recipe.path / relative, target)


def _adopt_text(project: Project, recipe: Recipe) -> str:
    folder = (project.snapshots_dir / recipe.name).relative_to(project.root).as_posix()
    return (
        f"writes its manifest entry and its snapshot under {folder}/; "
        "no scaffold file, key or dependency"
    )


def _parts_draft(root: Path, layout: dict) -> dict[str, dict]:
    """The parts of the package as the code has them, each as a `[parts]` entry still to
    describe: an empty purpose, and `uses` from what it imports or names in a string
    today. By name."""
    app_map = extract(root, SimpleNamespace(layout=lambda: layout))
    return {
        part.name: {"purpose": "", "uses": list(part.imports)}
        for part in app_map.modules
        if part.name != ROOT and not part.run
    }


def _plan(
    project: Project, names: list[str], params: dict[str, str], adopt: bool = False
) -> list[_Step]:
    """The steps, in order. With `adopt` the code already exists: each recipe is recorded
    and none of its scaffold runs; a recipe whose shape is the text of a file the app does
    not have is refused."""
    root = project.root
    existing = manifest.load(project)
    for name in names:
        if names.count(name) > 1:
            raise SeamfulError(f"{name} is listed twice")
    recipes = [find_recipe(name, project) for name in names]
    for recipe in recipes:
        if any(i.recipe == recipe.name for i in existing.instances):
            raise SeamfulError(f"{recipe.name} is already added")

    resolved = {i.id: i.params for i in existing.instances}
    creating: dict[str, tuple[str, str]] = {}  # path -> (instance id, text)
    keys = [(k["file"], k["key"], i.id, None) for i in existing.instances for k in i.keys]
    steps = []
    layout = existing.layout()
    # only bones that declare no part yet are drafted, and only once
    drafting = adopt and not bones.load(project).parts
    for recipe, bound in _order(recipes, existing):
        step_id = _instance_id(recipe.name)
        own: dict[str, str] = {}
        for dependency in bound.values():
            own.update(resolved.get(dependency, {}))
        for name, default in recipe.params.items():
            value = params.get(name, own.get(name, default))
            if value == "":
                more = f" `seamful recipes {recipe.name}` prints its guide." if recipe.guide else ""
                raise SeamfulError(
                    f"{recipe.name} needs --param {name}=<value>: {recipe.about[name]}.{more}"
                )
            own[name] = value
        resolved[step_id] = own
        step = _Step(recipe, step_id, own, bound, adopt=adopt)
        for shape in _sub([dict(s) for s in recipe.shapes], own) if adopt else ():
            source = shapes.source_of(shape)
            if source is not None and not (root / source).is_file():
                raise SeamfulError(
                    f"{recipe.name} is not adopted: its shape {shape['name']} is the text of "
                    f"{source}, which the app does not have"
                )
        if adopt:
            step.ops.append(PlannedOp(step_id, "adopt", _adopt_text(project, recipe)))
        layout = layout or _sub(dict(recipe.layout), own) or None
        if drafting and language_of(layout):
            drafting = False
            step.draft = _parts_draft(root, layout)
            count = len(step.draft)
            if count:
                each = "each with" if count > 1 else "with"
                target = (
                    f"{count} part{'s' if count > 1 else ''} into {bones.FILE}, "
                    f"{each} an empty purpose to fill in"
                )
                step.ops.append(PlannedOp(step_id, "draft", target))

        for raw in () if adopt else recipe.scaffold:
            op = raw.get("op")
            if op == "files":
                rendered = _render_files(recipe, raw, own)
                for path, text in rendered.items():
                    if (root / path).exists():
                        raise SeamfulError(f"{recipe.name} would create {path}, which exists")
                    if path in creating:
                        raise SeamfulError(
                            f"{path} would be created by both {creating[path][0]} and {step_id}"
                        )
                    creating[path] = (step_id, text)
                    step.ops.append(PlannedOp(step_id, "files", path))
                step.actions.append(("files", rendered))
            elif op == "set":
                file, key = substitute(raw["file"], own), substitute(raw["key"], own)
                value = _sub(raw["value"], own)
                if not file.endswith(".toml"):
                    raise SeamfulError(f"{recipe.name}: only TOML files can be set ({file})")
                for other_file, other_key, owner, other_value in keys:
                    if other_file != file:
                        continue
                    if _overlaps(key, other_key) or (
                        key == other_key and other_value is not None and other_value != value
                    ):
                        raise SeamfulError(
                            f"{recipe.name} sets {file}:{key}, which overlaps "
                            f"{other_key} set by {owner}"
                        )
                if file in creating:
                    current = tomllib.loads(creating[file][1])
                elif (root / file).exists():
                    current = tomllib.loads((root / file).read_text())
                else:
                    current = {}
                found, present = _lookup(current, key)
                if found and present != value:
                    raise SeamfulError(
                        f"{recipe.name} sets {file}:{key} to {value!r}, but it is {present!r}"
                    )
                keys.append((file, key, step_id, value))
                step.ops.append(PlannedOp(step_id, "set", f"{file}:{key}"))
                step.actions.append(("set", file, key, value))
            elif op == "deps":
                add, dev = _sub(list(raw.get("add", [])), own), _sub(list(raw.get("dev", [])), own)
                if add:
                    step.ops.append(PlannedOp(step_id, "deps", ", ".join(add)))
                if dev:
                    step.ops.append(PlannedOp(step_id, "dev-deps", ", ".join(dev)))
                step.actions.append(("deps", add, dev))
            else:
                raise SeamfulError(f"{recipe.name}: unknown scaffold op '{op}'")
        steps.append(step)
    return steps


def plan(
    project: Project, names: list[str], params: dict[str, str], adopt: bool = False
) -> list[tuple[Recipe, dict[str, str], list[PlannedOp]]]:
    return [(s.recipe, s.params, s.ops) for s in _plan(project, names, params, adopt)]


def apply(
    project: Project, names: list[str], params: dict[str, str], adopt: bool = False
) -> tuple[list[Instance], list[str], list[str]]:
    """Add the recipes, one commit each. The instances added, the parts drafted into the
    bones from the code (with `adopt`, when the bones declared none), and the subjects of
    the commits made."""
    if not gitops.is_clean(project.root):
        raise SeamfulError("working tree is not clean")
    steps = _plan(project, names, params, adopt)
    current = manifest.load(project)
    added = [_apply_step(project, current, step) for step in steps]
    return added, [name for step in steps for name in step.draft], [s.commit for s in steps]


def _set_key(path: Path, key: str, value) -> None:
    doc = tomlkit.parse(path.read_text()) if path.exists() else tomlkit.document()
    table, created = doc, None
    *parents, leaf = key.split(".")
    for part in parents:
        if part not in table:
            table[part] = tomlkit.table()
            created = created or table[part]
        table = table[part]
    table[leaf] = value
    if created is not None:
        created.add(tomlkit.nl())
    path.write_text(tomlkit.dumps(doc))


def _uv_add(root: Path, args: list[str]) -> None:
    result = subprocess.run(
        ["uv", "add", *args], cwd=root, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        detail = result.stderr.strip().splitlines()[-1:] or [""]
        raise SeamfulError(f"uv add {' '.join(args)} failed: {detail[0]}")


def _apply_step(project: Project, current: Manifest, step: _Step) -> Instance:
    root = project.root
    created: list[str] = []  # did not exist before this step
    changed: list[str] = []  # tracked, and may be changed by this step
    snapshot = project.snapshots_dir / step.recipe.name
    manifest_before = project.manifest_path.read_bytes()
    instance = Instance(
        id=step.id,
        recipe=step.recipe.name,
        source=step.recipe.source,
        digest=digest(step.recipe),
        params=dict(step.params),
        bound=dict(step.bound),
        files=[],
        keys=[],
        deps=[],
        dev_deps=[],
        commands=_sub(_commands(step.recipe, root), step.params),
        layout=_sub(dict(step.recipe.layout), step.params),
        shapes=_sub([dict(s) for s in step.recipe.shapes], step.params),
        provides=list(step.recipe.provides),
    )

    def touch(relative: str) -> None:
        if relative in created or relative in changed:
            return
        (changed if (root / relative).exists() else created).append(relative)

    try:
        _snapshot(step.recipe, snapshot)
        for action in step.actions:
            if action[0] == "files":
                for relative, text in action[1].items():
                    target = root / relative
                    if target.exists():
                        raise SeamfulError(f"{relative} already exists")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    created.append(relative)
                    target.write_text(text)
                    sha = hashlib.sha256(target.read_bytes()).hexdigest()
                    instance.files.append({"path": relative, "sha256": sha})
            elif action[0] == "set":
                _, file, key, value = action
                touch(file)
                _set_key(root / file, key, value)
                instance.keys.append({"file": file, "key": key})
            elif action[0] == "deps":
                _, add, dev = action
                if shutil.which("uv") is None:
                    raise SeamfulError("uv is required to add dependencies")
                touch("pyproject.toml")
                touch("uv.lock")
                if add:
                    _uv_add(root, add)
                if dev:
                    _uv_add(root, ["--dev", *dev])
                instance.deps.extend(add)
                instance.dev_deps.extend(dev)
        # an adopted recipe suggests nothing: the parts are those the code has
        suggested = {"parts": step.draft} if step.adopt else _sub(step.recipe.suggest, step.params)
        if suggested:
            existed = project.bones_path.exists()
            if bones.draft(project, suggested) and bones.FILE not in (created + changed):
                (changed if existed else created).append(bones.FILE)
        current.instances.append(instance)
        manifest.save(project, current)
        paths = [p for p in created if (root / p).exists()] + changed
        paths += [
            project.manifest_path.relative_to(root).as_posix(),
            snapshot.relative_to(root).as_posix(),
        ]
        gitops.commit(root, paths, step.commit)
    except Exception as error:
        _undo(project, created, changed, snapshot, manifest_before)
        if instance in current.instances:
            current.instances.remove(instance)
        if isinstance(error, SeamfulError):
            raise
        raise SeamfulError(f"adding {step.id} failed: {error}") from error
    return instance


def _undo(
    project: Project, created: list[str], changed: list[str], snapshot: Path, before: bytes
) -> None:
    root = project.root
    manifest_rel = project.manifest_path.relative_to(root).as_posix()
    for relative in [*created, *changed, manifest_rel, snapshot.relative_to(root).as_posix()]:
        with contextlib.suppress(SeamfulError):
            gitops.git(root, "reset", "-q", "--", relative)  # unstage a half-made commit
    for relative in created:
        target = root / relative
        if target.is_file() or target.is_symlink():
            target.unlink()
        for parent in target.parents:
            if parent == root or not parent.is_dir() or any(parent.iterdir()):
                break
            parent.rmdir()
    for relative in changed:
        gitops.git(root, "checkout", "HEAD", "--", relative)
    shutil.rmtree(snapshot, ignore_errors=True)
    project.manifest_path.write_bytes(before)
