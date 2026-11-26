"""Code in no part: the source files git tracks, in the layout's language, that are not in
the package, not tests, not seamful's own, and not at the path of a part. Grouped by
top-level folder, each a warning."""

from pathlib import Path, PurePosixPath

from seamful import weight
from seamful.appmap import Finding
from seamful.bones import Bones
from seamful.extract import is_test, language_of
from seamful.project import SEAMFUL, under

TOP_LEVEL = "(top level)"
# source the tool may not read: listed by `seamful map` when the layout's language is
# another, never a finding
UNREAD = (".py", ".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".css", ".html")
UNREAD += (".swift", ".kt", ".rs", ".go", ".sh", ".sql")


def groups(root: Path, layout: dict | None, declared: Bones, tracked: list[str]) -> list[dict]:
    """{folder, files, lines, paths} for each top-level folder that holds code in no part, by name;
    the files directly in the project root come first, as `(top level)`. A folder is written
    `nodes/`. Nothing without a language recipe, which says where the package is."""
    language = language_of(layout)
    if language is None:
        return []
    apart = [layout["module_root"], SEAMFUL]
    apart += [spec.path for spec in declared.code.values() if spec.path is not None]
    found: dict[str, dict[str, int]] = {}
    for path in tracked:
        if (
            not language.is_source(path)
            or is_test(path, layout)
            or any(under(path, folder) for folder in apart)
            or not (root / path).is_file()
        ):
            continue
        found.setdefault(_folder(path), {})[path] = weight.lines_of(root / path)
    return _by_folder(found)


def title(layout: dict | None) -> str:
    """The language of the layout, as a message names it."""
    language = language_of(layout)
    return language.title if language else "source"


def _folder(path: str) -> str:
    parts = PurePosixPath(path).parts
    return TOP_LEVEL if len(parts) == 1 else parts[0] + "/"


def _by_folder(found: dict[str, dict[str, int]]) -> list[dict]:
    """The files found, path -> lines, by folder: how many, their lines, and their paths."""
    return [
        {"folder": folder, "files": len(lines), "lines": sum(lines.values()), "paths": list(lines)}
        for folder, lines in sorted(found.items(), key=lambda item: (item[0] != TOP_LEVEL, item[0]))
    ]


def unread(root: Path, tracked: list[str], layout: dict | None = None) -> list[dict]:
    """{folder, files, lines, paths} for each top-level folder that holds source the tool does not
    read: the tracked files, seamful's own apart, whose name ends in one of `UNREAD` and that
    are not source in the layout's language. A test of that language is read, so it is none."""
    language = language_of(layout)
    found: dict[str, dict[str, int]] = {}
    for path in tracked:
        mine = language and path.endswith(language.suffixes)
        if (
            path.endswith(UNREAD)
            and not mine
            and not path.startswith(SEAMFUL)
            and (root / path).is_file()
        ):
            found.setdefault(_folder(path), {})[path] = weight.lines_of(root / path)
    return _by_folder(found)


def files_text(count: int) -> str:
    return f"{count:,} {'file' if count == 1 else 'files'}"


def lines_text(count: int) -> str:
    return f"{count:,} {'line' if count == 1 else 'lines'}"


def findings(found: list[dict], layout: dict | None = None) -> list[Finding]:
    """One warning for each group of `groups`, in the layout's language."""
    warnings = []
    for group in found:
        folder = group["folder"]
        one = group["files"] == 1
        warnings.append(
            Finding(
                "code-outside",
                "warn",
                f"{'the top level' if folder == TOP_LEVEL else folder} holds "
                f"{group['files']:,} {title(layout)} {'file' if one else 'files'} "
                f"({lines_text(group['lines'])}) that {'belongs' if one else 'belong'} to no part",
                None if folder == TOP_LEVEL else folder.rstrip("/"),
                folder,
            )
        )
    return warnings
