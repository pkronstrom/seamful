"""Reading and writing .seamful/manifest.toml."""

import tomllib
from dataclasses import asdict, dataclass, field

import tomlkit

from seamful.errors import SeamfulError
from seamful.project import Project

VERSION = 1


@dataclass
class Instance:
    id: str  # "<recipe>@project"
    recipe: str
    source: str
    digest: str
    params: dict[str, str]
    bound: dict[str, str]  # kind -> instance id, one entry per needs
    files: list[dict]  # {"path": str, "sha256": str}
    keys: list[dict]  # {"file": str, "key": str}
    deps: list[str]
    dev_deps: list[str]
    commands: dict[str, list[str]]  # params substituted, as are layout and shapes
    layout: dict[str, str | list[str]]
    shapes: list[dict]
    provides: list[str] = field(default_factory=list)  # the recipe's `provides`

    def kinds(self) -> tuple[str, ...]:
        return (self.recipe, *self.provides)


@dataclass
class Manifest:
    instances: list[Instance]

    def instance_for_kind(self, kind: str) -> Instance | None:
        for instance in self.instances:
            if kind in instance.kinds():
                return instance
        return None

    def commands(self, name: str) -> list[tuple[str, list[str]]]:
        """(instance id, argument list) for every instance with a command of this name."""
        return [(i.id, list(i.commands[name])) for i in self.instances if name in i.commands]

    def layout(self) -> dict[str, str | list[str]] | None:
        """The layout of the instance that has one (the language recipe)."""
        return next((dict(i.layout) for i in self.instances if i.layout), None)

    def shapes(self) -> list[tuple[str, dict]]:
        """(instance id, shape table) for every shape file any instance declares."""
        return [(i.id, dict(shape)) for i in self.instances for shape in i.shapes]


def load(project: Project) -> Manifest:
    try:
        data = tomllib.loads(project.manifest_path.read_text())
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise SeamfulError(f"cannot read {project.manifest_path}: {error}") from None
    return Manifest([Instance(**entry) for entry in data.get("instance", [])])


def save(project: Project, manifest: Manifest) -> None:
    doc = tomlkit.document()
    doc["version"] = VERSION
    if manifest.instances:
        doc["instance"] = [asdict(instance) for instance in manifest.instances]
    project.manifest_path.write_text(tomlkit.dumps(doc))
