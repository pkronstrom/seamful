"""Shape files: produced from the code by the tool, compared with what was agreed."""

import difflib
import subprocess
from dataclasses import dataclass

from seamful import bones, drafts, gitops, pointers
from seamful.appmap import ROOT, AppMap, Finding
from seamful.errors import SeamfulError
from seamful.extract import LANGUAGES, extract
from seamful.manifest import Manifest
from seamful.project import SHAPES, Project

INTERFACES_HEADER = "# Produced by seamful from the code. Changes only through `seamful agree`."
MAX_LINES = 10


ENTRY = "(…)"  # what stands for the parameters of a function that is called from outside


def interface_line(kind: str, name: str, signature: str, entry: bool = False) -> str:
    """A symbol as the interfaces file writes it: no description, no stub marker. An
    `entry` is called from outside the code, not by another part: its name is recorded
    and its parameters are not."""
    if kind in ("class", "type", "command"):
        return f"{kind} {name}"
    is_async = signature.startswith("async ")
    signature = ENTRY if entry else signature.removeprefix("async ")
    return f"{'async ' if is_async else ''}{name}{signature}"


def interfaces_text(app_map: AppMap, entries: frozenset[tuple[str, int]] = frozenset()) -> str:
    """The interfaces file. `entries` are the (file, line) of the functions where something
    outside starts the app."""
    lines = [INTERFACES_HEADER, ""]
    for module in sorted(app_map.modules, key=lambda m: (m.name != ROOT, m.name)):
        if module.run:
            continue  # run, not imported: it has no interface to record
        lines.append(f"[{module.name}]")
        lines += sorted(
            interface_line(
                s.kind, s.name, s.signature, s.kind == "function" and (s.file, s.line) in entries
            )
            for s in module.symbols
        )
        lines.append("")
    return "\n".join(lines)


def sections(text: str | None) -> dict[str, list[str]]:
    """The interfaces file as {module: its lines}."""
    sections: dict[str, list[str]] = {}
    current = None
    for line in (text or "").splitlines():
        if line.startswith("[") and line.endswith("]"):
            current = sections.setdefault(line[1:-1], [])
        elif current is not None and line.strip():
            current.append(line)
    return sections


def is_interfaces(produce) -> bool:
    """Whether a shape is the interfaces file a language produces from the code:
    `builtin:<language>-interfaces`."""
    return isinstance(produce, str) and produce in {f"builtin:{n}-interfaces" for n in LANGUAGES}


def path_of(shape: dict) -> str:
    """A shape file's path from the project root; a recipe's `file` is under .seamful/shapes."""
    return f"{SHAPES}/{shape['file']}"


def _run(name: str, command: list[str], project: Project) -> str:
    shown = " ".join(command)
    try:
        result = subprocess.run(
            command, cwd=project.root, capture_output=True, text=True, encoding="utf-8", check=False
        )
    except (FileNotFoundError, PermissionError):
        raise SeamfulError(f"shape {name}: cannot run `{shown}`: not found") from None
    if result.returncode != 0:
        tail = (result.stderr.strip() or result.stdout.strip()).splitlines()[-1:] or [""]
        raise SeamfulError(f"shape {name}: `{shown}` failed: {tail[0]}")
    return result.stdout


FILE = "builtin:file:"


def source_of(shape: dict) -> str | None:
    """The authored file a shape is the text of, from the project root; None for a shape
    that is produced from the code."""
    maker = shape["produce"]
    return maker[len(FILE) :] if isinstance(maker, str) and maker.startswith(FILE) else None


@dataclass(frozen=True)
class Reading:
    """What one run has read of the tree, once: the checks and the shapes are made from it."""

    found: Manifest
    declared: bones.Bones  # with the parts its rules make of the code
    app_map: AppMap
    settled: pointers.Settled  # the pointers, and the lines that break the cutter
    entries: list[dict]  # `drafts.entries`: where something outside starts the app


def read(project: Project, found: Manifest, declared: bones.Bones) -> Reading:
    app_map = extract(project.root, found)
    declared = bones.complete(declared, {m.name: m.doc for m in app_map.modules})
    settled = pointers.settle(project.root, found, declared, app_map)
    entries = drafts.entries(project.root, found, settled.of("use"))
    return Reading(found, declared, app_map, settled, entries)


def produce(project: Project, reading: Reading) -> dict[str, str | None]:
    """Every shape file's text as the code gives it now: path from the project root -> text.
    None for a shape whose source file does not exist: there is nothing to record. The
    pointers are a shape of every project, once there is one or one was agreed."""
    produced = {}
    for _, shape in reading.found.shapes():
        maker = shape["produce"]
        source = source_of(shape)
        if is_interfaces(maker):
            entries = frozenset((e["file"], e["line"]) for e in reading.entries)
            produced[path_of(shape)] = interfaces_text(reading.app_map, entries)
        elif source is not None:
            file = project.root / source
            produced[path_of(shape)] = file.read_text(encoding="utf-8") if file.is_file() else None
        elif isinstance(maker, list):
            produced[path_of(shape)] = _run(shape["name"], [str(p) for p in maker], project)
        else:
            raise SeamfulError(f"shape {shape['name']}: no producer named {maker}")
    if (
        reading.settled.attached
        or any(e.kind in bones.PAIRS for e in reading.declared.misfit)
        or gitops.show_agreed(project.root, pointers.FILE) is not None
    ):
        produced[pointers.FILE] = pointers.shape_text(reading.settled, reading.declared)
    return produced


def diff_lines(before: str, after: str) -> list[str]:
    """Every changed line, prefixed `+ ` or `- `, in diff order."""
    diff = difflib.unified_diff(before.splitlines(), after.splitlines(), n=0, lineterm="")
    return [f"{line[0]} {line[1:]}" for line in list(diff)[2:] if not line.startswith("@@")]


def changed_lines(before: str, after: str) -> str:
    """Up to ten changed lines, each on its own indented line and prefixed + or -."""
    changed = diff_lines(before, after)
    shown = "".join(f"\n    {line}" for line in changed[:MAX_LINES])
    if len(changed) > MAX_LINES:
        shown += f"\n    … and {len(changed) - MAX_LINES} more"
    return shown


@dataclass(frozen=True)
class ShapeState:
    file: str
    agreed: str | None  # as last agreed
    produced: str | None  # as the code gives it now; None: its source file does not exist
    working: str | None  # the file in the working tree

    @property
    def state(self) -> str:
        """ "no source", "not agreed yet", "changed" (by the code or by hand) or "current"."""
        if self.produced is None:
            return "no source"
        if self.agreed is None:
            return "not agreed yet"
        if self.produced != self.agreed or self.edited:
            return "changed"
        return "current"

    @property
    def edited(self) -> bool:
        """The file was edited by hand: it differs from what the agreed code produces."""
        return self.produced == self.agreed and self.working not in (None, self.produced)

    def changes(self) -> list[str]:
        """The changed lines: agreed -> produced, or produced -> working when edited by hand."""
        if self.state != "changed":
            return []
        if self.edited:
            return diff_lines(self.produced, self.working)
        return diff_lines(self.agreed, self.produced)


def compare(project: Project, reading: Reading) -> list[ShapeState]:
    """Every shape file: what was agreed, what the code gives now, what is in the tree."""
    states = []
    for path, text in produce(project, reading).items():
        working_path = project.root / path
        working = working_path.read_bytes().decode("utf-8") if working_path.is_file() else None
        agreed = gitops.show_agreed(project.root, path)  # None: not agreed yet
        states.append(ShapeState(path, agreed, text, working))
    return states


def source_findings(project: Project, found: Manifest) -> list[Finding]:
    """A failure for each shape whose source file does not exist."""
    return [
        Finding(
            "shape-source-missing",
            "fail",
            f"its source {source} does not exist",
            path_of(shape),
            path_of(shape),
        )
        for _, shape in found.shapes()
        if (source := source_of(shape)) is not None and not (project.root / source).is_file()
    ]


def changed_findings(compared: list[ShapeState]) -> list[Finding]:
    """A failure for each of the compared shape files that is not what was agreed."""
    findings = []
    for shape in compared:
        if shape.state == "no source":
            continue
        if shape.state == "not agreed yet":
            message = "not agreed yet"
        elif shape.state == "current":
            continue
        elif shape.edited:
            message = "edited by hand; only `seamful agree` writes it:" + changed_lines(
                shape.produced, shape.working
            )
        else:
            message = "the code's shape differs from the agreed one:" + changed_lines(
                shape.agreed, shape.produced
            )
        findings.append(Finding("shape-changed", "fail", message, shape.file, shape.file))
    return findings
