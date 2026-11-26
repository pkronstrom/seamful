"""What nobody uses: exports nothing calls, dependencies nothing imports, parts nothing uses.
A part that something outside the code starts is used, and so is everything it offers; a
part that an outside service calls is used. A function where something outside starts the
app (`seamful map --entries` lists them), or that carries a `seam: use` pointer, is in use,
and its part is started from outside.

All warnings: a to-do list for deleting, never a reason to fail.
"""

from pathlib import Path

from seamful import started, weight
from seamful.appmap import ROOT, AppMap, Finding
from seamful.bones import Bones, inside
from seamful.extract import Use, export_uses, imported_packages, language_of
from seamful.pointers import Pointer


def _unused(part: str, use: Use) -> str | None:
    """What is wrong with an exported name that is used like this; None when nothing is.
    A test does not keep dead code alive, and it does make a name used only inside its own
    part worth offering; so does a class being in the signature of something the part
    offers."""
    if use.parts:
        return None
    if not use.own:
        return "is called by nothing but tests" if use.tests else "is called by nothing"
    if use.tests or use.signature:
        return None
    return f"is used only inside {part}; make it private"


def _exports(
    app_map: AppMap,
    declared: Bones,
    root: Path,
    manifest,
    starters: dict,
    entered: set[tuple[str, int]],
) -> list[Finding]:
    uses = export_uses(root, manifest, app_map)
    findings = []
    for module in app_map.modules:
        if module.name in starters or declared.loader_of(module.name):
            continue  # whoever uses what it offers is outside the code, or loads it by name
        for symbol in module.symbols:
            use = uses.get((module.name, symbol.name))
            problem = _unused(module.name, use) if use else None
            if problem and (symbol.file, symbol.line) not in entered:
                findings.append(
                    Finding(
                        "unused-export",
                        "warn",
                        f"{module.name}: {symbol.name} {problem} ({symbol.file}:{symbol.line})",
                        symbol.file,
                        f"{module.name}: {symbol.name}",
                    )
                )
    return findings


def _dependencies(root: Path, manifest, tracked: list[str]) -> list[Finding]:
    layout = manifest.layout() or {}
    always = {weight.normalise(name) for name in layout.get("always_used") or []}
    imported = {weight.normalise(name) for name in imported_packages(root, manifest, tracked)}
    file = str(layout.get("dependencies", "")).partition(":")[0]
    language = language_of(layout)
    return [
        Finding(
            "unused-dependency",
            "warn",
            f"{name} is a dependency that no source file imports (as {language.imported_as(name)})",
            file or None,
            name,
        )
        for name in weight.dependencies(weight.reader(root), layout)
        if name not in always and name not in imported
    ]


def _parts(app_map: AppMap, declared: Bones, starters: dict, entered: set) -> list[Finding]:
    entry = app_map.module(ROOT)
    reached = (set(entry.imports) if entry else set()) | set(starters) | entered
    reached |= {name for part in declared.parts for name in declared.may_use(part)}
    reached |= {name for name in declared.parts if declared.loader_of(name) in reached}
    return [
        Finding(
            "unused-part",
            "warn",
            f"{name} is used by no part and not by the entry point",
            subject=name,
        )
        for name in declared.code
        if name not in reached
        and not any(inside(used, name) for used in reached)  # it holds a part that is used
        and (module := app_map.module(name)) is not None
        and not module.run  # a part outside the package is run: something outside starts it
    ]


def findings(
    root: Path,
    manifest,
    declared: Bones,
    app_map: AppMap,
    marks: list[Pointer],
    tracked: list[str],
    entries: list[dict],
) -> list[Finding]:
    """The warnings about what nobody uses. `marks` are the `seam: use` pointers, `tracked`
    the paths git tracks, `entries` the functions where something outside starts the app."""
    starters = started.started(root, manifest.layout(), app_map)
    lines = {(entry["file"], entry["line"]) for entry in entries}
    lines |= {(mark.file, line) for mark in marks for line in mark.inside}
    parts = {entry["part"] for entry in entries} | {mark.part for mark in marks}
    return (
        _exports(app_map, declared, root, manifest, starters, lines)
        + _dependencies(root, manifest, tracked)
        + _parts(app_map, declared, starters, parts)
    )
