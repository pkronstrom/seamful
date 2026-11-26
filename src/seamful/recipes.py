"""Loading and finding recipes."""

import hashlib
import os
import re
import tomllib
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from seamful.errors import SeamfulError
from seamful.project import Project

IGNORED = {"__pycache__", ".DS_Store"}


@dataclass(frozen=True)
class Recipe:
    name: str
    role: str
    provides: tuple[str, ...]
    needs: tuple[str, ...]  # a trailing "?" makes one optional
    params: dict[str, str]  # declared params with defaults; "" means required
    about: dict[str, str]  # of each required param, what it is
    scaffold: tuple[dict, ...]
    commands: dict[str, list[str]]  # "test", "lint", "format" -> argument list
    # of a command that runs only when a file has a key: name -> `file:dotted.key`
    when: dict[str, str]
    layout: dict[str, str | list[str]]  # language recipes: module_root, use_tests, always_used…
    shapes: tuple[dict, ...]  # {"name", "file", "produce": "builtin:…" | argument list}
    suggest: dict  # {"parts": {...}}, in the form of .seamful/bones.toml
    path: Path
    source: str  # "local" | "path" | "bank"

    @property
    def guide(self) -> str:
        """Its guide for the person and the agent, or "" when it has none."""
        path = self.path / "guide.md"
        return path.read_text(encoding="utf-8") if path.is_file() else ""

    def kinds(self) -> tuple[str, ...]:
        return (self.name, *self.provides)


def load_recipe(path: Path, source: str) -> Recipe:
    toml_path = path / "recipe.toml"
    if not toml_path.is_file():
        raise SeamfulError(f"no recipe.toml in {path}")
    try:
        data = tomllib.loads(toml_path.read_text())
    except tomllib.TOMLDecodeError as error:
        raise SeamfulError(f"{toml_path}: {error}") from None
    for key in ("name", "role"):
        if not isinstance(data.get(key), str) or not data[key]:
            raise SeamfulError(f"{toml_path} lacks '{key}'")
    commands, when = {}, {}
    for name, command in data.get("commands", {}).items():
        if isinstance(command, dict) and set(command) == {"run", "when"}:
            command, when[name] = command["run"], command["when"]
            if not isinstance(when[name], str) or ":" not in when[name]:
                raise SeamfulError(f"{toml_path}: commands.{name}.when must be 'file:key'")
        if not _is_argv(command):
            raise SeamfulError(
                f"{toml_path}: commands.{name} must be a list of strings, "
                "or { run = [...], when = 'file:key' }"
            )
        commands[name] = command
    shapes = tuple(data.get("shape", []))
    for shape in shapes:
        if not all(isinstance(shape.get(k), str) and shape[k] for k in ("name", "file")):
            raise SeamfulError(f"{toml_path}: every [[shape]] needs a name and a file")
        produce = shape.get("produce")
        if not (isinstance(produce, str) and produce.startswith("builtin:")) and not _is_argv(
            produce
        ):
            raise SeamfulError(
                f"{toml_path}: shape {shape['name']}: produce must be 'builtin:…' "
                "or a list of strings"
            )
    params, about = {}, {}
    for key, value in data.get("params", {}).items():
        if isinstance(value, dict):
            if set(value) != {"about"} or not isinstance(value["about"], str):
                raise SeamfulError(f"{toml_path}: params.{key} is a default, or {{ about = … }}")
            params[key], about[key] = "", value["about"]
        elif str(value) == "":
            raise SeamfulError(
                f"{toml_path}: params.{key} has no default: say what it is, "
                f'{key} = {{ about = "…" }}'
            )
        else:
            params[key] = str(value)
    suggest = data.get("suggest", {})
    for section in suggest:
        if section != "parts":
            raise SeamfulError(f"{toml_path}: unknown section [suggest.{section}]; expected parts")
    return Recipe(
        name=data["name"],
        role=data["role"],
        provides=tuple(data.get("provides", [])),
        needs=tuple(data.get("needs", [])),
        params=params,
        about=about,
        scaffold=tuple(data.get("scaffold", [])),
        commands=commands,
        when=when,
        layout={
            k: [str(x) for x in v] if isinstance(v, list) else str(v)
            for k, v in data.get("layout", {}).items()
        },
        shapes=shapes,
        suggest=dict(suggest),
        path=path,
        source=source,
    )


def _is_argv(value) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(v, str) for v in value)


def _search_dirs(project: Project | None) -> list[tuple[Path, str]]:
    """Where recipes are looked for, first match first: the project's own (when there is a
    project), `$SEAMFUL_RECIPES_PATH`, the bank."""
    dirs = [(project.local_recipes_dir, "local")] if project else []
    for entry in os.environ.get("SEAMFUL_RECIPES_PATH", "").split(os.pathsep):
        if entry:
            dirs.append((Path(entry), "path"))
    dirs.append((Path(str(resources.files("seamful") / "bank")), "bank"))
    return dirs


def find_recipe(name: str, project: Project) -> Recipe:
    for directory, source in _search_dirs(project):
        if (directory / name / "recipe.toml").is_file():
            return load_recipe(directory / name, source)
    raise SeamfulError(f"no recipe named '{name}'")


def all_recipes(project: Project | None) -> list[Recipe]:
    found: dict[str, Recipe] = {}
    for directory, source in _search_dirs(project):
        if not directory.is_dir():
            continue
        for folder in sorted(directory.iterdir()):
            if folder.name not in found and (folder / "recipe.toml").is_file():
                found[folder.name] = load_recipe(folder, source)
    return list(found.values())


def recipe_files(root: Path) -> list[Path]:
    """Every file of a recipe folder, as sorted paths relative to it."""
    return sorted(
        p.relative_to(root)
        for p in root.rglob("*")
        if p.is_file() and not IGNORED & set(p.relative_to(root).parts)
    )


def digest(recipe: Recipe) -> str:
    sha = hashlib.sha256()
    for relative in recipe_files(recipe.path):
        sha.update(relative.as_posix().encode() + b"\0")
        sha.update((recipe.path / relative).read_bytes() + b"\0")
    return "sha256:" + sha.hexdigest()


_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


def substitute(text: str, params: dict[str, str]) -> str:
    return _PLACEHOLDER.sub(lambda m: params.get(m.group(1), m.group(0)), text)
