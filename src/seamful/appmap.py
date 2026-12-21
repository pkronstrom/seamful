"""The map model: what exists in the code, and how it stands against the bones."""

from dataclasses import dataclass

from seamful.project import BONES, part_path_problem, under

# the composition root: in Python, __init__.py and __main__.py directly under the package
# root. Only a language that has one makes a module of this name; Python's reader does
ROOT = "(root)"
ROOT_FILES = ("__init__.py", "__main__.py")


@dataclass(frozen=True)
class Symbol:
    name: str  # "add_task", or "Store.add" for a public method, "Task.title" for a field
    kind: str  # "function" | "class" | "method" | "field"; "command" a program dispatches
    signature: (
        str  # "(title: str, done: bool = False) -> Task"; ": str" for a field; "" for a class
    )
    doc: str  # first docstring line, "" if none (always for a field)
    stub: bool  # body is only a bare `raise NotImplementedError`, after a docstring or not
    file: str  # path relative to the project root, posix
    line: int


@dataclass(frozen=True)
class Site:
    """One place where a file of a module imports another module, or loads it by name."""

    target: str
    file: str  # relative to the project root, posix
    line: int
    named: bool = False  # loaded by name: a call that imports what a string names
    # what it imports there, as written; or the dotted start of the string
    names: tuple[str, ...] = ()


@dataclass(frozen=True)
class Module:
    name: str  # where it lives under the package: `cli`, `plugins/obsidian`
    path: str  # relative to the project root, posix
    symbols: tuple[Symbol, ...]  # what it exports, sorted by (file, line)
    imports: tuple[str, ...]  # other modules it imports or loads by name, sorted, unique
    functions: int = 0  # functions and methods in all its files, exported or not
    unwritten: tuple[Symbol, ...] = ()  # those of them whose body is a stub, by (file, line)
    run: bool = False  # its code is outside the package: run, not imported; no symbols
    # every line that imports one of `imports`, or loads it by name, such as
    # `import_module("app.backends.sqlite")`
    sites: tuple[Site, ...] = ()
    # (file, line, table) of each plain write to a store; the table a statement names, or ""
    writes: tuple[tuple[str, int, str], ...] = ()
    # the first line of the docstring of its file, of its `__init__.py`, or with neither of
    # the one file directly in its folder
    doc: str = ""
    loads: bool = False  # a call in it loads by name what is in its own folder
    # its files when its path does not say which: of the entry point, the `package main`
    # folders of Go, which may be several; of a Rust module, `src/foo.rs` beside `src/foo/`
    files: tuple[str, ...] = ()


@dataclass(frozen=True)
class Unreadable:
    """A source file that is not valid source after all, such as a template: skipped."""

    file: str  # relative to the project root, posix
    line: int | None  # where reading it stopped; None when it is not text
    part: str | None = None  # the part it is a file of, ROOT for the entry point; None: none
    # read after all: every error is inside a body and no `}` is missing, so its shape holds
    read: bool = False
    why: str = ""  # what in it cannot be read, when it is valid source and still cannot be


@dataclass(frozen=True)
class AppMap:
    modules: tuple[Module, ...]  # sorted by name, ROOT first
    unreadable: tuple[Unreadable, ...] = ()  # by file
    read_around: tuple[Unreadable, ...] = ()  # read around a parse error in a body, by file

    def module(self, name: str) -> Module | None:
        return next((m for m in self.modules if m.name == name), None)

    def part_of(self, path: str) -> str | None:
        """The module that holds the file at `path` (posix, from the project root): the
        one whose file it is or whose folder it is under, the deepest when several are;
        ROOT for the entry point's own files; None for a file in no part."""
        inside = [
            m for m in self.modules if m.name != ROOT and (under(path, m.path) or path in m.files)
        ]
        if inside:
            return max(inside, key=lambda m: len(m.path)).name
        root = self.module(ROOT)
        folder, _, name = path.rpartition("/")
        if root and (
            path == root.path or path in root.files or (folder == root.path and name in ROOT_FILES)
        ):
            return ROOT
        return None


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str  # "fail" | "warn" | "pending"
    message: str
    path: str | None = None
    # what it is about, the same from run to run: a part, `part: symbol`, the members of a
    # cycle, a dependency, a use case, a folder. A `[[misfit]]` entry names it in `about`.
    subject: str = ""


def _cycles(graph: dict[str, tuple[str, ...]]) -> list[list[str]]:
    """Strongly connected components with more than one member (Tarjan), in a fixed order."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    found: list[list[str]] = []

    def visit(node: str) -> None:
        index[node] = low[node] = len(index)
        stack.append(node)
        on_stack.add(node)
        for target in graph.get(node, ()):
            if target not in graph:
                continue
            if target not in index:
                visit(target)
                low[node] = min(low[node], low[target])
            elif target in on_stack:
                low[node] = min(low[node], index[target])
        if low[node] == index[node]:
            members = []
            while True:
                member = stack.pop()
                on_stack.discard(member)
                members.append(member)
                if member == node:
                    break
            if len(members) > 1:
                found.append(sorted(members))

    for node in sorted(graph):
        if node not in index:
            visit(node)
    return sorted(found)


def structure_findings(app_map: AppMap, bones, layout: dict | None = None) -> list[Finding]:
    """Where the code does not match the bones (a `seamful.bones.Bones`), apart from the
    imports the bones do not allow, which are found line by line (`seamful.pointers`).
    `layout` is the language recipe's, which says where the package is and its language."""
    from seamful.extract import language_of  # a language makes maps

    language = language_of(layout)
    title = language.title if language else "source"
    described_by = language.described_by if language else "description"
    findings = []
    for skipped in app_map.unreadable:
        # a shape must not silently leave out a file of a part; outside any part it may
        whose = "the entry point" if skipped.part == ROOT else skipped.part
        said = (
            f"{skipped.file} line {skipped.line}: {skipped.why}, which seamful cannot read"
            if skipped.why
            else f"{skipped.file} is not valid {title} "
            f"({f'line {skipped.line}' if skipped.line else 'not text'}) and was skipped"
        )
        findings.append(
            Finding(
                "unreadable",
                "fail" if skipped.part else "warn",
                said + (f": {whose}'s shape would leave it out" if skipped.part else ""),
                subject=skipped.file,
            )
        )
    code = {m.name for m in app_map.modules}
    findings += [
        Finding(
            "undeclared-module",
            "fail",
            f"{module.name} is in the code but not declared in {BONES}",
            module.path,
            module.name,
        )
        for module in app_map.modules
        if module.name != ROOT and module.name not in bones.code
    ]
    module_root = (layout or {}).get("module_root")
    for name, spec in bones.code.items():
        if name in code or bones.label(name):
            continue
        if spec.path is None:
            message = f"{name} is declared and has no code"
        elif part_path_problem(spec.path, module_root):
            continue  # reported as bones-invalid
        else:
            message = f"{name} is declared at {spec.path}, which does not exist"
        findings.append(Finding("module-missing", "fail", message, subject=name))
    graph = {m.name: m.imports for m in app_map.modules if m.name != ROOT}
    for members in _cycles(graph):
        listed = ", ".join(members)
        findings.append(Finding("cycle", "fail", f"import cycle: {listed}", subject=listed))
    for module in app_map.modules:
        for symbol in module.symbols:
            if symbol.kind != "field" and symbol.doc == "":
                findings.append(
                    Finding(
                        "missing-description",
                        "warn",
                        f"{module.name}: {symbol.name} has no {described_by} "
                        f"({symbol.file}:{symbol.line})",
                        symbol.file,
                        f"{module.name}: {symbol.name}",
                    )
                )
    return findings
