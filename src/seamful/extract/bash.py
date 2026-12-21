"""Reading bash with tree-sitter. A part is a script or a folder of scripts under the root,
named by its path without `.sh` or `.bash`. A script is a `.sh` or `.bash` file, or a file
whose `#!` line names bash or sh. A script with a `#!` line is a program: it offers the
commands its top-level `case "$1"` dispatches; one without is a library: it offers its
functions, those starting with `_` apart.

A part uses another by sourcing it or by running it, through a path built from the script's
own folder (`$(dirname "$0")`, `${BASH_SOURCE%/*}`, a variable or function that holds one).
A path that goes on with a variable past a folder (`"$here/connectors/$name"`) is a load by
name of the part at that folder. A path from the working folder or `PATH` is not followed:
what it runs is outside the project. Calling another part's `_name` is a private reach."""

import os
import re
from collections import Counter
from pathlib import Path

import tree_sitter_bash
from tree_sitter import Node

from seamful.appmap import AppMap, Site, Symbol, Unreadable
from seamful.extract import sitter
from seamful.extract.contract import Reach, Span, Tree, Use
from seamful.extract.sitter import Import, inside
from seamful.extract.sitter import line as _line
from seamful.extract.sitter import nodes as _nodes
from seamful.extract.sitter import text as _text

SYNTAX = sitter.Syntax("bash", tree_sitter_bash.language(), ("compound_statement",))
SUFFIXES = (".sh", ".bash")
SKIPPED = {"node_modules"}
# a `#!` line that runs bash or sh, directly or through `env`, with its options
SHEBANG = re.compile(rb"#![ \t]*\S*/(?:env[ \t]+(?:-\S+[ \t]+)*)?(?:ba)?sh\b")
# what names the script's own folder: `$0`, `${BASH_SOURCE[0]}`, bats' `$BATS_TEST_DIRNAME`
OWN = re.compile(r"BASH_SOURCE|\$\{?0\b")
OWN_FOLDER = re.compile(r"\$\{?BATS_TEST_DIRNAME\b")
SOURCES = ("source", ".")
COMMAND = re.compile(r"[A-Za-z0-9][\w.-]*")  # a dispatched command, as a case arm says it
# where a test is: bats' `@test "name" {`, read as a function so the file parses as bash
BATS_TEST = re.compile(rb'^@test\s+(?:"[^"\n]*"|\'[^\'\n]*\')\s*\{', re.M)
WRITES = (">", ">>", "&>", "&>>", ">|")


# ---------- files ----------


def _is_script(path: Path) -> bool:
    if path.name.endswith(SUFFIXES):
        return True
    if "." in path.name or not path.is_file():
        return False
    try:
        with path.open("rb") as file:
            return bool(SHEBANG.match(file.readline(200)))
    except OSError:
        return False


def _is_program(path: Path) -> bool:
    """Whether a script is run, not sourced: it has a `#!` line."""
    try:
        with path.open("rb") as file:
            return file.read(2) == b"#!"
    except OSError:
        return False


def _stem(name: str) -> str:
    return next((name[: -len(s)] for s in SUFFIXES if name.endswith(s)), name)


def _walk(start: Path) -> list[Path]:
    return sitter.walk(start, SKIPPED.__contains__)


def _is_test_name(path: Path) -> bool:
    return path.suffix == ".bats"


def source_files(start: Path) -> list[Path]:
    """The scripts at a path, tests apart."""
    if start.is_file():
        return [start] if _is_script(start) else []
    return [p for p in _walk(start) if _is_script(p)] if start.is_dir() else []


def children(folder: Path) -> list[tuple[str, str]]:
    """(part name, file or folder name) of each script and each folder that holds one."""
    found = []
    for child in sorted(folder.iterdir()) if folder.is_dir() else ():
        if child.name.startswith(".") or child.name in SKIPPED:
            continue
        if child.is_dir() and source_files(child) or child.is_file() and _is_script(child):
            found.append((_stem(child.name), child.name))
    return found


def settings(file: str, read) -> dict | None:
    return None


# ---------- parsing ----------


def _parse(
    path: Path, relative: str, skipped: list[Unreadable] | None = None, part: str | None = None
) -> Node | None:
    return SYNTAX.parse(path, relative, skipped, part)


def _parse_test(path: Path) -> Node | None:
    """A bats file as bash: each `@test "…" {` read as a function."""
    try:
        source = path.read_bytes()
    except OSError:
        return None
    source = BATS_TEST.sub(lambda m: b"_bats_test() {".ljust(len(m.group()), b" "), source)
    root = SYNTAX.parser.parse(source).root_node
    return None if root.has_error and not SYNTAX._in_bodies(root) else root


def _functions(root: Node) -> dict[str, Node]:
    """The functions a file defines, by name, the first of each."""
    found: dict[str, Node] = {}
    for node in _nodes(root):
        if node.type == "function_definition":
            found.setdefault(_text(node.child_by_field_name("name")), node)
    return found


def _called(node: Node | None) -> Counter[str]:
    """How often each command is called under a node, by the name it is called by."""
    found: Counter[str] = Counter()
    for inner in _nodes(node) if node is not None else ():
        if inner.type == "command_name":
            found[_text(inner)] += 1
    return found


def _first_sentence(comments: list[Node]) -> str:
    """The first sentence of the first paragraph that says something in these `#` comments,
    over its lines, or its first line when it has no sentence; not a `seam:` pointer."""
    lines = [_text(c).lstrip("#").strip() for c in comments]
    start = next((i for i, said in enumerate(lines) if said and not said.startswith("seam:")), None)
    if start is None:
        return ""
    end = next((i for i in range(start, len(lines)) if not lines[i]), len(lines))
    paragraph = " ".join(lines[start:end])
    first = re.match(r"(.+?[.!?])(\s|$)", paragraph)
    return first.group(1) if first else lines[start]


def _doc(node: Node) -> str:
    return _first_sentence(sitter.comments_above(node))


def _part_doc(roots: dict[str, Node]) -> str:
    """The first sentence of the comment block at the top of the first script, after its
    `#!` line."""
    for file in sorted(roots):
        found = []
        for node in roots[file].children:
            if node.type != "comment":
                break
            if not _text(node).startswith("#!"):
                found.append(node)
        said = _first_sentence(found)
        if said:
            return said
    return ""


# ---------- paths from the script's own folder ----------


class _Paths:
    """What in one file names a path from the file's own folder: the variables and
    functions that hold one, each -> the path under the folder."""

    def __init__(self, root: Node):
        self.functions = {
            name
            for name, node in _functions(root).items()
            if OWN.search(_text(node)) and ("dirname" in _text(node) or "%/*" in _text(node))
        }
        self.variables: dict[str, str] = {}
        assignments = [n for n in _nodes(root) if n.type == "variable_assignment"]
        for _ in range(2):  # a variable may be built from one assigned later in the file
            for node in assignments:
                value = node.child_by_field_name("value")
                said = self.resolve(value) if value is not None else None
                if said is not None and not said[1]:
                    self.variables[_text(node.child_by_field_name("name"))] = said[0]

    def _start(self, node: Node) -> str | None:
        """The path under the own folder a piece of a word names; None when it names none."""
        written = _text(node)
        if node.type == "command_substitution":
            inner = [c for c in node.named_children]
            if (
                len(inner) == 1
                and inner[0].type == "command"
                and _text(inner[0].child_by_field_name("name")) in self.functions
            ):
                return ""
            return "" if OWN.search(written) and "dirname" in written else None
        if node.type == "expansion" and OWN.search(written) and "%/*" in written:
            return ""
        if node.type in ("simple_expansion", "expansion"):
            if OWN_FOLDER.match(written):
                return ""
            names = [c for c in node.named_children if c.type == "variable_name"]
            if len(names) == 1 and len(node.named_children) == 1:
                return self.variables.get(_text(names[0]))
        return None

    def resolve(self, node: Node) -> tuple[str, bool] | None:
        """(the path under the own folder, whether it goes on with what is known only when
        it runs) for a word that starts with the own folder; None for any other."""
        pieces = _pieces(node)
        start = self._start(pieces[0]) if pieces else None
        if start is None:
            return None
        said, built = start, False
        for piece in pieces[1:]:
            if piece.type in ("word", "string_content", "raw_string"):
                said += _text(piece).strip("'")
            else:
                built = True
                break
        return said, built


def _pieces(node: Node) -> list[Node]:
    """A word as its pieces, quotes apart."""
    if node.type in ("string", "concatenation"):
        return [p for c in node.named_children for p in _pieces(c)]
    return [node]


# ---------- parts ----------


class _Parts(sitter.Parts):
    """The scripts and folders of scripts under the root, by path; the parts a rule makes of
    what is directly under one."""

    def __init__(self, tree: Tree):
        super().__init__(tree, source_files)
        tests = [tree.root / d for d in tree.test_dirs]
        if self.dir.is_dir():
            for name, file in children(self.dir):
                child = self.dir / file
                if child not in tests and not child.name.startswith("."):
                    self.add(name, child, [f for f in source_files(child) if not _in(f, tests)])
            for name in sorted(tree.nested):
                folder = self.dir / name
                found = [folder, *(folder.with_name(folder.name + s) for s in SUFFIXES)]
                home = next((f for f in found if f.exists() and source_files(f)), None)
                if home is not None:
                    self.add(name, home)
        self.place()

    def tests(self) -> list[Path]:
        """The `.bats` files, and every script under a tests folder of the layout."""
        found = {p for p in _walk(self.dir) if _is_test_name(p)} if self.dir.is_dir() else set()
        for folder in self.tree.test_dirs:
            start = self.root / folder
            if start.is_dir():
                found |= {p for p in _walk(start) if _is_test_name(p) or _is_script(p)}
        return sorted(found)


def _in(path: Path, folders: list[Path]) -> bool:
    return any(inside(path, folder) for folder in folders)


# ---------- the reader ----------


class _Reader(sitter.Reader):
    def __init__(self, tree: Tree):
        super().__init__(tree)
        self.parts = _Parts(tree)
        self.tested = set(self.parts.tests())

    def parse(self, path: Path) -> Node | None:
        if path in self.tested and _is_test_name(path):
            return _parse_test(path)
        return _parse(path, self.relative(path))

    def tests(self) -> list[Path]:
        return sorted(self.tested)

    def targets(self, file: Path, root: Node) -> list[tuple[Import, Path | None, str | None]]:
        """Each place a file names a path from its own folder that is in the project, as a
        word of a command: sourcing it (the names taken: the functions of it the file calls),
        running it or naming it (the name of the file or folder), or a load by name of the
        part at the folder a built path names."""
        paths = _Paths(root)
        calls = _called(root)
        found = []
        for command in (n for n in _nodes(root) if n.type == "command"):
            name = command.child_by_field_name("name")
            words = [w for w in command.children_by_field_name("argument")]
            sourced = _text(name) in SOURCES
            heads = name.named_children[:1] if name is not None and not sourced else []
            for word in [*heads, *words]:
                said = paths.resolve(word)
                if said is None:
                    continue
                spec, built = said
                written = spec.strip("/")
                path = Path(os.path.normpath(file.parent / written)) if written else file.parent
                if built:
                    path = path if spec.endswith("/") else path.parent
                if not path.exists() or not inside(path, self.parts.dir):
                    continue
                target = self.parts.part_of(path)
                named = built or path.is_dir()
                if sourced and not named:
                    defined = _functions(self.parse(path)) if path.is_file() else {}
                    names = tuple(n for n in defined if calls[n]) or (path.name,)
                else:
                    names = (written or path.name,)
                found.append((Import(spec, _line(word), names, named), path, target))
        return found

    def reach(self, owner: str | None, file: Path, said: Import, path, target) -> bool:
        """Calling a function that starts with `_` of another part it sources."""
        return (
            target is not None
            and target != owner
            and not said.built
            and any(n.startswith("_") for n in said.names)
        )

    def private_reaches(self) -> list[Reach]:
        found = []
        for owner, path in self.parts.files() + [(None, p) for p in self.tests()]:
            root = self.parse(path)
            for said, _, target in self.targets(path, root) if root else ():
                for name in said.names if self.reach(owner, path, said, None, target) else ():
                    if name.startswith("_"):
                        found.append(Reach(owner, target, name, self.relative(path), said.line))
        return sorted(found, key=lambda r: (r.file, r.line, r.name))

    def run_by_others(self) -> set[str]:
        """The parts another part runs, sources or loads by name, with the members of those
        loaded by name: something in the project starts them."""
        found = set()
        for owner, path in self.parts.files():
            root = self.parse(path)
            for said, _, target in self.targets(path, root) if root else ():
                if target is None or target == owner:
                    continue
                found.add(target)
                if said.built:
                    found |= {n for n in self.parts.names if n.startswith(target + "/")}
        return found


# ---------- what a part offers ----------


def _dispatched(root: Node) -> list[Node]:
    """The arms of the `case "$1"` a program dispatches its commands by: at its top level,
    or in a function its top level calls (`main "$@"`)."""
    called = {
        _text(n.child_by_field_name("name")) for n in root.named_children if n.type == "command"
    }
    starts = [root] + [
        f.child_by_field_name("body")
        for name, f in _functions(root).items()
        if name in called and f.child_by_field_name("body") is not None
    ]
    for start in starts:
        for node in start.named_children:
            if node.type == "case_statement" and _text(node.child_by_field_name("value")).strip(
                '"'
            ) in ("$1", "${1}", "${1:-}"):
                return [c for c in node.named_children if c.type == "case_item"]
    return []


def _commands(item: Node) -> list[str]:
    """The commands a case arm names: its literal patterns, an option or a pattern apart."""
    return [
        _text(v).strip("'\"")
        for v in item.children_by_field_name("value")
        if COMMAND.fullmatch(_text(v).strip("'\""))
    ]


def _symbols(roots: dict[str, Node], programs: set[str]) -> list[Symbol]:
    """What a part offers: a program its commands, a library its functions."""
    found = []
    for file, root in roots.items():
        if file in programs:
            for item in _dispatched(root):
                for name in _commands(item):
                    found.append(Symbol(name, "command", "", _doc(item), False, file, _line(item)))
            continue
        for top in root.named_children:
            if top.type != "function_definition":
                continue
            name = _text(top.child_by_field_name("name"))
            if not name.startswith("_"):
                found.append(Symbol(name, "function", "()", _doc(top), False, file, _line(top)))
    return found


# ---------- writes ----------


def _temporary(root: Node) -> set[str]:
    """The variables a file sets to a file `mktemp` makes."""
    return {
        _text(n.child_by_field_name("name"))
        for n in _nodes(root)
        if n.type == "variable_assignment" and "mktemp" in _text(n.child_by_field_name("value"))
    }


def _writes(root: Node) -> list[tuple[int, str]]:
    """(line, "") for each redirect that writes a file (`>`, `>>`, `&>`), and each `tee` given
    a file; not to `/dev/…`, a file descriptor, or a file `mktemp` made."""
    temporary = _temporary(root)

    def kept(destination: Node | None) -> bool:
        if destination is None or destination.type == "number":
            return False
        said = _text(destination).strip("'\"")
        names = [n for n in _nodes(destination) if n.type == "variable_name"]
        made = any(_text(n) in temporary for n in names)
        return not said.startswith(("/dev/", "&")) and not made

    found = []
    for node in _nodes(root):
        if node.type == "file_redirect":
            operator = next((_text(c) for c in node.children if not c.is_named), "")
            if operator in WRITES and kept(node.child_by_field_name("destination")):
                found.append((_line(node), ""))
        elif node.type == "command" and _text(node.child_by_field_name("name")) == "tee":
            given = [a for a in node.children_by_field_name("argument")]
            if any(not _text(a).startswith("-") and kept(a) for a in given):
                found.append((_line(node), ""))
    return found


# ---------- the map ----------


def extract(tree: Tree) -> AppMap:
    reader = _Reader(tree)
    parts = reader.parts
    result, skipped = [], []
    for name, (home, files) in parts.every().items():
        run = name in parts.outside
        roots: dict[str, Node] = {}
        functions, where, writes = 0, [], []
        for path in files:
            relative = reader.relative(path)
            root = _parse(path, relative, skipped, name)
            if root is None:
                continue
            roots[relative] = root
            functions += sum(1 for n in _nodes(root) if n.type == "function_definition")
            writes += [(relative, *write) for write in _writes(root)]
            for said, _, target in reader.targets(path, root):
                if target is None or target == name:
                    continue
                if said.built and tree.loader_of(target) == name:
                    continue  # the load its rule allows: no use of the folder's own code
                where.append(Site(target, relative, said.line, said.built, said.names))
        programs = {reader.relative(f) for f in files if _is_program(f)}
        symbols = [] if run else _symbols(roots, programs)
        doc = _part_doc(roots)
        result.append(
            sitter.module(name, reader.relative(home), symbols, where, functions, run, writes, doc)
        )
    return sitter.app_map(result, skipped)


def export_uses(tree: Tree, app_map: AppMap) -> dict[tuple[str, str], Use]:
    """(part, name) -> who calls it, for each function a library offers: another part that
    sources it and calls the function, the part itself beyond its definition, or a test."""
    reader = _Reader(tree)
    parts = reader.parts
    by_parts = {name: set() for name in parts.names}
    by_tests = {name: set() for name in parts.names}
    for owner, path in [*parts.files(), *((None, p) for p in reader.tests())]:
        root = reader.parse(path)
        if root is None:
            continue
        for said, _, target in reader.targets(path, root):
            if target in parts.names and target != owner:
                (by_tests if owner is None else by_parts)[target] |= set(said.names)
    found = {}
    for module in app_map.modules:
        if module.name not in parts.names:
            continue
        roots = {f: r for f in parts.every()[module.name][1] if (r := reader.parse(f))}
        mentioned: Counter[str] = Counter()
        for root in roots.values():
            mentioned += _called(root)
        for symbol in module.symbols:
            if symbol.kind != "function":
                continue
            found[(module.name, symbol.name)] = Use(
                symbol.name in by_parts[module.name],
                mentioned[symbol.name] > 0,
                symbol.name in by_tests[module.name],
            )
    return found


def tests_importing(tree: Tree) -> dict[str, list[str]]:
    return _Reader(tree).tests_importing()


def private_reaches(tree: Tree) -> list[Reach]:
    """Where a file calls a function starting with `_` of another part it sources."""
    return _Reader(tree).private_reaches()


def imported_packages(root: Path, files: list[Path]) -> set[str]:
    """None: a program a script runs from `PATH` is not recorded as a dependency."""
    return set()


# ---------- entries ----------


def _programs(reader: _Reader) -> list[tuple[str, Path]]:
    """(part, file) of each program no other part runs: something outside starts it."""
    others = reader.run_by_others()
    return [
        (part, path)
        for part, path in reader.parts.files()
        if part not in others and _is_program(path)
    ]


def entries(root: Path, manifest, pointers: list) -> list[dict]:
    """{part, name, file, line, how, uses, no_use} for each command a program no other part
    runs dispatches, or the whole program when it dispatches none."""
    from seamful.extract import tree_of

    tree = tree_of(root, manifest)
    if tree is None:
        return []
    reader = _Reader(tree)
    found, whole = [], []
    for part, path in _programs(reader):
        parsed = reader.parse(path)
        items = _dispatched(parsed) if parsed else []
        relative = reader.relative(path)
        for item in items:
            for name in _commands(item):
                found.append((part, name, relative, item, f"the {path.name} {name} command"))
        if not items:
            whole.append(
                sitter.entry(part, path.name, relative, None, f"the {path.name} command", pointers)
            )
    return sorted([*sitter.entries(found, pointers), *whole], key=lambda e: (e["file"], e["line"]))


def started(root: Path, layout: dict, app_map: AppMap) -> dict[str, list[str]]:
    """Part -> `the <name> command` for each program no other part runs."""
    found: dict[str, list[str]] = {}
    for part, path in _programs(_Reader(Tree(root, layout))):
        found.setdefault(part, []).append(f"the {path.name} command")
    return found


def definitions(path: Path) -> list[Span]:
    return SYNTAX.definitions(path, ("function_definition",))


class Bash(sitter.Language):
    """The bash language: a part is a script or a folder of scripts; a program offers its
    commands and a library its functions; running a script is using it."""

    name = "bash"
    title = "Bash"
    described_by = "comment"
    suffixes = SUFFIXES
    test_marker = "`@test`"

    def is_source(self, path: str) -> bool:
        """A `.sh` or `.bash` file; by its path alone, a script with no suffix is not
        told apart from any other file."""
        return path.endswith(SUFFIXES)

    def use_test(self, folder: str, use: str) -> str:
        """A use case's test is a bats file under the folder for them: `tests/uses/send.bats`."""
        return f"{folder.rstrip('/')}/{use}.bats"

    def holds_test(self, text: str) -> bool:
        return bool(BATS_TEST.search(text.encode("utf-8")))

    def new_part(self, tree: Tree, name: str, purpose: str) -> dict[str, str]:
        """A library: a program needs its mode set, which a file written here does not get."""
        return {f"{name}.sh": f"# {purpose}\n"}


LANGUAGE = Bash(globals())
