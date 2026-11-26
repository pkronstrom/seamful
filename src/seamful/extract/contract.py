"""What a language supplies so the tool can read it. Nothing outside `seamful.extract`
knows a language: it asks the one the recipe's layout names for what `Language` lists."""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from seamful.appmap import AppMap


@dataclass(frozen=True)
class Tree:
    """Where the code of a project is, as its layout and its bones say."""

    root: Path
    layout: dict
    # the parts inside another part's folder, by name (`plugins/sync`)
    nested: tuple[str, ...] = ()
    # the parts whose code is at a path outside the module root: name -> path
    run_parts: dict[str, str] = field(default_factory=dict)
    # the one part that may load a part by name, when a rule names one
    loader_of: Callable[[str], str] = lambda name: ""

    @property
    def module_root(self) -> str:
        return self.layout["module_root"]

    @property
    def test_dirs(self) -> list[str]:
        """The folders that hold tests: the layout's `tests`, and `use_tests` wherever it is."""
        return [self.layout[k] for k in ("use_tests", "tests") if self.layout.get(k)]


@dataclass(frozen=True)
class Use:
    """Who mentions an exported name."""

    parts: bool  # another part, a part outside the package, or the entry point
    own: bool  # a file of its own part, beyond its definition and the imports that offer it
    tests: bool  # a test file
    # a class that an exported function or method of its part takes or returns: whoever
    # calls that one meets it
    signature: bool = False


@dataclass(frozen=True)
class Reach:
    """One place where a file of one part reaches what another part keeps private."""

    source: str | None  # the part the file belongs to; ROOT: the entry point; None: a test
    target: str  # the part whose private name it is
    name: str  # the private name, or the file reached past the part's face
    file: str  # relative to the project root, posix
    line: int


# (first line, last line, the line that names it) of each function and class of a file
Span = tuple[int, int, int]


class Language(Protocol):
    """One language the tool reads. Each method answers for the tree its layout names."""

    name: str  # as a layout's `language` names it: `python`
    title: str  # as a message names it: `Python`
    described_by: str  # what describes an exported name in it: `docstring`
    suffixes: tuple[str, ...]  # of its source files

    def extract(self, tree: Tree) -> AppMap:
        """The parts: for each its files, what it exports with a signature and a line of
        description, what it imports of other parts with the names taken, file and line,
        what it loads by name, its plain writes with the table named, and its lines."""

    def export_uses(self, tree: Tree, app_map: AppMap) -> dict[tuple[str, str], Use]:
        """(part, name) -> who mentions it, for each exported function and class."""

    def tests_importing(self, tree: Tree) -> dict[str, list[str]]:
        """Part -> the test files that import it, by path."""

    def private_reaches(self, tree: Tree) -> list[Reach]:
        """Where a file reaches what another part keeps private, by file and line."""

    def imported_packages(self, root: Path, files: list[Path]) -> set[str]:
        """The packages these source files import, as their dependencies name them."""

    def imported_as(self, dependency: str) -> str:
        """How a dependency is written where it is imported."""

    def settings(self, file: str, read: Callable[[str], str | None]) -> dict | None:
        """A configuration file of this language, read into keys (`go.mod`: its `module` and
        the `require` it needs directly; `Cargo.toml`: the dependencies of its crates, with
        those of the members of its workspace); None for any other file, which is then read
        as JSON or TOML. `read(path)` gives the text of a file from the project root, or
        None."""

    def children(self, folder: Path) -> list[tuple[str, str]]:
        """(part name, file or folder name) of what directly under a folder can be a part."""

    def source_files(self, start: Path) -> list[Path]:
        """The source files at a path, tests apart: the file itself, or those under it."""

    def is_source(self, path: str) -> bool:
        """Whether a file, by its path, is source in this language and not a test."""

    def comments(self, text: str) -> list[tuple[int, bool, str]] | None:
        """(line, alone on its line, the comment from its marker on) of each comment; None
        when the text is not this language after all."""

    def definitions(self, path: Path) -> list[Span]:
        """The functions and classes of a source file."""

    def entries(self, root: Path, manifest, pointers: list) -> list[dict]:
        """{part, name, file, line, how, uses, no_use} for each function where something
        outside starts the app."""

    def started(self, root: Path, layout: dict, app_map: AppMap) -> dict[str, list[str]]:
        """Part -> the commands that start it, in words."""

    def use_test(self, folder: str, use: str) -> str:
        """Where the test of a use case lives under the folder for them."""

    test_marker: str  # what a file must hold to hold a test, as a message says it

    def holds_test(self, text: str) -> bool:
        """Whether a file's text holds a test."""

    def new_part(self, tree: Tree, name: str, purpose: str) -> dict[str, str]:
        """The files that make a declared part exist, from the module root: path -> text."""

    def parameters(self, signature: str) -> dict[str, str] | None:
        """Parameter name -> as written, and `->` -> what it returns; None when that cannot
        be told from an interfaces line's signature."""

    def follower(self, root: Path, manifest):
        """What follows calls from a `seam: use` pointer through the parts, for drafting a
        use case's path; None when this language cannot yet."""
