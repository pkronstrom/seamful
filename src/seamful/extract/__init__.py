"""Extracting a map from a project's source, by the language its layout names. The
languages are in `LANGUAGES`; what each supplies is `contract.Language`."""

import importlib
from pathlib import Path

from seamful import bones
from seamful.appmap import AppMap
from seamful.extract.contract import Language, Reach, Tree, Use
from seamful.project import SEAMFUL, Project, part_path_problem, under

__all__ = ["Language", "Reach", "Tree", "Use"]

# a layout's `language` -> the module that reads it, which holds `LANGUAGE`
LANGUAGES = {
    "python": "seamful.extract.python",
    "typescript": "seamful.extract.typescript",
    "go": "seamful.extract.go",
    "rust": "seamful.extract.rust",
    "swift": "seamful.extract.swift",
    "bash": "seamful.extract.bash",
}


def language_named(name: str) -> Language | None:
    module = LANGUAGES.get(name)
    return importlib.import_module(module).LANGUAGE if module else None


def language_of(layout: dict | None) -> Language | None:
    """The language a layout names; None without a layout, or for one the tool cannot read."""
    return language_named(str((layout or {}).get("language", "")))


def language_for_file(path: str) -> Language | None:
    """The language a source file is in, by its name; None for any other file."""
    for name in LANGUAGES:
        language = language_named(name)
        if path.endswith(language.suffixes):
            return language
    return None


def settings(file: str, read) -> dict | None:
    """A configuration file as the language that has it reads it; None when no language
    reads it. `read(path)` gives the text of a file from the project root, or None."""
    for name in LANGUAGES:
        found = language_named(name).settings(file, read)
        if found is not None:
            return found
    return None


def tree_of(project_root: Path, manifest) -> Tree | None:
    """Where the code of this tree is: its layout, and what its bones say: the names of the
    parts inside another part's folder, those a rule makes parts among them, the parts whose
    code is at a path outside the module root (name -> path), with the members a rule makes
    of what is directly under one, and the one part that may load a part by name. None when
    the layout names no language the tool reads: there is nothing to read."""
    layout = manifest.layout()
    language = language_of(layout)
    if language is None:
        return None
    declared = bones.load(Project(project_root))
    run_parts = {
        name: spec.path
        for name, spec in declared.code.items()
        if spec.path is not None and part_path_problem(spec.path, layout["module_root"]) is None
    }
    nested = [name for name in declared.code if "/" in name and not declared.run(name)]
    for name, spec in declared.code.items():
        if spec.each and spec.path is None:
            folder = project_root / layout["module_root"] / name
            nested += [f"{name}/{child}" for child, _ in language.children(folder)]
        elif spec.each and name in run_parts:
            folder = project_root / spec.path
            for child, file in language.children(folder):
                run_parts[f"{name}/{child}"] = f"{spec.path}/{file}"
    return Tree(project_root, layout, tuple(nested), run_parts, declared.loader_of)


def test_dirs(layout: dict | None) -> list[str]:
    """The folders that hold tests: the layout's `tests`, and `use_tests` wherever that is."""
    return [layout[k] for k in ("use_tests", "tests") if (layout or {}).get(k)]


def extract(project_root: Path, manifest) -> AppMap:
    """The map of the code under the layout's module root; an empty map if there is none.

    `manifest` is anything with `layout() -> dict | None`.
    """
    tree = tree_of(project_root, manifest)
    return language_of(tree.layout).extract(tree) if tree else AppMap(())


def export_uses(project_root: Path, manifest, app_map: AppMap) -> dict[tuple[str, str], Use]:
    """(module, name) -> who mentions it, for each exported function and class of the
    modules that can be imported: other parts and the entry point, its own part, the tests."""
    tree = tree_of(project_root, manifest)
    return language_of(tree.layout).export_uses(tree, app_map) if tree else {}


def tests_importing(project_root: Path, manifest) -> dict[str, list[str]]:
    """Part -> the test files that import it, by path."""
    tree = tree_of(project_root, manifest)
    return language_of(tree.layout).tests_importing(tree) if tree else {}


def private_reaches(project_root: Path, manifest) -> list[Reach]:
    """Where one part, the entry point, a part outside the package, or a test reaches what
    a part of the package keeps private."""
    tree = tree_of(project_root, manifest)
    return language_of(tree.layout).private_reaches(tree) if tree else []


def is_test(path: str, layout: dict | None) -> bool:
    """Whether the file at `path` (posix, from the project root) is under a tests folder."""
    return any(under(path, folder) for folder in test_dirs(layout))


def source_files(layout: dict | None, start: Path) -> list[Path]:
    """The source files at a path in the layout's language: the file, or those under it."""
    language = language_of(layout)
    return language.source_files(start) if language else []


def imported_packages(project_root: Path, manifest, tracked: list[str]) -> set[str]:
    """The packages the app's source imports: every file under the module root, and every
    source file in `tracked` (paths git tracks) that is not a test and not seamful's own, in
    a part or not. A file that is not valid source after all, such as a template, imports
    nothing."""
    layout = manifest.layout()
    language = language_of(layout)
    if language is None:
        return set()
    inside = set(language.source_files(project_root / layout["module_root"]))
    others = {
        project_root / path
        for path in tracked
        if language.is_source(path)
        and not is_test(path, layout)
        and not path.startswith(SEAMFUL)
        and (project_root / path).is_file()
    }
    return language.imported_packages(project_root, sorted(inside | others))
