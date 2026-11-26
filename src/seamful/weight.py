"""The weight of an app, and of a change: how much there is to understand and to carry."""

import json
import re
import shutil
import tempfile
import tomllib
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from seamful import bones, gitops, manifest
from seamful.appmap import AppMap
from seamful.errors import SeamfulError
from seamful.extract import extract, settings, source_files
from seamful.project import Project, part_path_problem, under


@dataclass(frozen=True)
class Weight:
    parts: int  # declared parts that have code
    connections: int  # the names in the `uses` of every part and of every rule
    outside: int  # outside services
    functions: int  # exported functions and methods
    dependencies: int  # direct runtime dependencies
    lines: int  # non-blank lines in the source files of the package and of the parts outside it
    uses: int  # use cases, those for later apart

    def as_data(self) -> dict:
        return asdict(self)


NOTHING = Weight(0, 0, 0, 0, 0, 0, 0)
# (field, singular, plural) in the order they are printed
WORDS = (
    ("parts", "part", "parts"),
    ("connections", "connection", "connections"),
    ("outside", "outside service", "outside services"),
    ("functions", "function", "functions"),
    ("dependencies", "dependency", "dependencies"),
    ("lines", "line", "lines"),
    ("uses", "use case", "use cases"),
)


def normalise(requirement: str) -> str:
    """The distribution name of a requirement such as `typer>=0.12`, normalised; a name that
    is a path, such as `github.com/spf13/cobra`, as written."""
    match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", requirement)
    if match and requirement[match.end() :].startswith("/"):
        return requirement.split()[0]
    return re.sub(r"[-_.]+", "-", match.group(1)).lower() if match else requirement.strip()


def lookup(read, where: str | None):
    """What a layout's `file:dotted.key` points at in a file a language reads (`go.mod`,
    `Cargo.toml`), or else a TOML or JSON file; None when the layout does not say, or the
    file or the key is missing. `read(path)` gives a file's text or None."""
    if not where:
        return None
    file, _, key = where.partition(":")
    text = read(file)
    if text is None:
        return None
    try:
        value = settings(file, read)
        if value is None and file.endswith(".json"):
            value = json.loads(text)
        elif value is None and file.endswith(".toml"):
            value = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, json.JSONDecodeError) as error:
        raise SeamfulError(f"{file}: {error}") from None
    for part in key.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    return value


def dependencies(read, layout: dict | None) -> list[str]:
    """The direct runtime dependencies the language recipe's `dependencies` points at, as
    normalised names."""
    value = lookup(read, (layout or {}).get("dependencies"))
    value = list(value) if isinstance(value, dict) else value  # a package.json names them as keys
    if not isinstance(value, list):
        return []
    return sorted({normalise(item) for item in value if isinstance(item, str)})


def reader(root: Path):
    """A `read` for `dependencies` over the files of a tree."""

    def read(relative: str) -> str | None:
        path = root / relative
        return path.read_text(encoding="utf-8") if path.is_file() else None

    return read


def lines_of(path: Path) -> int:
    """The lines of a file that are not blank: the one count of lines, for the app, a part,
    code in no part and source the tool does not read."""
    text = path.read_text(encoding="utf-8", errors="replace")
    return sum(1 for line in text.splitlines() if line.strip())


def source_lines(root: Path, layout: dict, relative: str) -> dict[str, int]:
    """Path -> its lines, for the source file at `relative` or every source file under that
    folder, in the layout's language."""
    return {
        path.relative_to(root).as_posix(): lines_of(path)
        for path in source_files(layout, root / relative)
    }


def part_lines(
    root: Path, layout: dict | None, declared: bones.Bones, app_map: AppMap
) -> dict[str, int]:
    """Path -> its lines, for every source file of the app: those under the module root, and
    those of each part whose code is at a path outside the package. A file the map skipped
    because it is not valid source counts toward nothing."""
    if not layout:
        return {}
    counted = source_lines(root, layout, layout["module_root"])
    for spec in declared.code.values():
        if spec.path is not None and not part_path_problem(spec.path, layout["module_root"]):
            counted |= source_lines(root, layout, spec.path)
    skipped = {unreadable.file for unreadable in app_map.unreadable}
    return {path: lines for path, lines in counted.items() if path not in skipped}


def connections(declared: bones.Bones) -> int:
    """The connections the bones name: what each entry says its part may use or its
    outside service calls, and what each rule names, once however many members it has."""
    return sum(len(p.uses) + len(p.each.uses if p.each else ()) for p in declared.parts.values())


def ignored(
    root: Path, layout: dict | None, declared: bones.Bones, app_map: AppMap
) -> dict[str, int]:
    """Path -> its lines, for the source files of the app that git ignores and does not
    track: they are read like any other, and no agreed commit holds them."""
    listed = gitops.run(root, "ls-files", "-o", "-i", "--exclude-standard", "--directory", "-z")
    apart = [path.rstrip("/") for path in listed.stdout.split("\0") if path]
    counted = part_lines(root, layout, declared, app_map)
    return {path: lines for path, lines in counted.items() if any(under(path, a) for a in apart)}


def counted(declared: bones.Bones, app_map: AppMap) -> list[str]:
    """The declared parts that count as parts: those with code. A part with no code that
    only shows its members together is a label, and is none."""
    code = {module.name for module in app_map.modules}
    return [name for name in declared.code if name in code or not declared.label(name)]


def weigh(root: Path, found: manifest.Manifest, declared: bones.Bones, app_map: AppMap) -> Weight:
    """The weight of a tree, from its bones and the map of its code: the working tree, or an
    export of a ref."""
    layout = found.layout()
    lines = sum(part_lines(root, layout, declared, app_map).values())
    return Weight(
        parts=len(counted(declared, app_map)),
        connections=connections(declared),
        outside=len(declared.outside),
        functions=sum(
            1 for m in app_map.modules for s in m.symbols if s.kind in ("function", "method")
        ),
        dependencies=len(dependencies(reader(root), layout)),
        lines=lines,
        uses=sum(1 for use in declared.uses.values() if not use.later),
    )


def agreed(project: Project, apart: Iterable[str] = ()) -> Weight:
    """The weight of the app as last agreed; nothing when nothing is agreed yet. `apart`
    are the files git ignores: no commit holds them, so they weigh then what they weigh
    now, and are never a change."""
    commit = gitops.agreed(project.root)
    if commit is None:
        return NOTHING
    with tempfile.TemporaryDirectory(prefix="seamful-weight-") as tmp:
        gitops.export(project.root, commit, Path(tmp))
        for path in apart:
            (Path(tmp) / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(project.root / path, Path(tmp) / path)
        exported = Project(Path(tmp))
        if not exported.manifest_path.is_file():
            return NOTHING
        found = manifest.load(exported)
        try:
            declared, app_map = bones.load(exported), extract(exported.root, found)
        except SeamfulError:  # agreed bones that can no longer be read weigh nothing
            return NOTHING
        declared = bones.complete(declared, {m.name: m.doc for m in app_map.modules})
        return weigh(exported.root, found, declared, app_map)


def _count(value: int, singular: str, plural: str, sign: bool) -> str:
    number = f"{value:+,}" if sign else f"{value:,}"
    return f"{number} {singular if abs(value) == 1 else plural}"


def change_line(before: Weight, after: Weight, since: bool = False) -> str:
    """`This change:  +1 part  +2 connections …`, leaving out what did not change. With
    `since`, commits were made after the last agree, and `before` is older than this
    change: `Since the last agree:  …`."""
    shown = [
        _count(getattr(after, f) - getattr(before, f), one, many, True)
        for f, one, many in WORDS
        if getattr(after, f) != getattr(before, f)
    ]
    start = "Since the last agree:  " if since else "This change:  "
    return start + ("  ".join(shown) if shown else "the same weight")


def now_line(weight: Weight, none_agreed: bool = False) -> str:
    """`The app now:  6 parts  9 connections …`; outside services only when there are some.
    With `none_agreed` the code has parts and the bones name none: `0 agreed parts`."""
    shown = [
        _count(getattr(weight, f), one, many, False)
        for f, one, many in WORDS
        if f != "outside" or weight.outside
    ]
    if none_agreed:
        shown[0] = "0 agreed parts"
    return "The app now:  " + "  ".join(shown)
