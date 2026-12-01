"""What every reader that reads its language with tree-sitter shares: the files under a
folder, parsing a file once with where reading it stopped, walking a tree, the text and line
of a node, the comments a `seam:` pointer is in and a doc comment's first sentence, the
spans of definitions, a signature on one line, where the parts are, a part as the map has
it, the types its signatures show, what is built on a reader's imports: the tests that
import a part, the private reaches, and the entries; and the language itself."""

import os
import re
from collections.abc import Callable, Iterable
from pathlib import Path

from tree_sitter import Language as Grammar
from tree_sitter import Node, Parser

from seamful import bones
from seamful.appmap import ROOT, AppMap, Module, Site, Symbol, Unreadable
from seamful.errors import SeamfulError
from seamful.extract.contract import Reach, Span

MAX_SIGNATURE = 120
# as the grammars name a comment
COMMENTS = ("comment", "line_comment", "block_comment", "multiline_comment")


# ---------- files ----------


def walk(start: Path, skipped: Callable[[str], bool] = lambda name: False) -> list[Path]:
    """Every file under a folder, sorted; not in a dot folder, nor one `skipped` names."""
    found = []
    for folder, dirs, files in os.walk(start):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not skipped(d))
        found += [Path(folder) / name for name in files]
    return sorted(found)


def inside(path: Path, folder: Path) -> bool:
    """Whether `path` is the folder, or under it."""
    return folder == path or folder in path.parents


# ---------- parsing ----------

# what a file's text parsed to, by grammar: its root node, or where reading it stopped
_PARSED: dict[tuple[str, bytes], Node | tuple[int | None]] = {}


class Syntax:
    """One grammar, named for the cache of what it parsed, with the nodes that are bodies in
    it: an error inside one leaves what the file declares as it is."""

    def __init__(self, name: str, grammar, bodies: tuple[str, ...], declaring: tuple = ()):
        self.name = name
        self.parser = Parser(Grammar(grammar))
        self.bodies = bodies
        self.declaring = declaring  # what a body under one of these declares: no body then

    def parse(
        self,
        path: Path,
        relative: str,
        skipped: list[Unreadable] | None = None,
        part: str | None = None,
    ) -> Node | None:
        """The file's tree; None for a file that is not valid in this grammar, which is
        noted in `skipped` when that is given, with the `part` it is a file of. A file whose
        errors are all inside bodies, with no `}` missing, is read, and noted as read."""
        source = path.read_bytes()
        key = (self.name, source)
        if key not in _PARSED:
            try:
                source.decode("utf-8")
            except UnicodeDecodeError:
                _PARSED[key] = (None,)
            else:
                root = self.parser.parse(source).root_node
                if not root.has_error:
                    _PARSED[key] = root
                elif self._in_bodies(root):
                    _PARSED[key] = (error_line(root), root)
                else:
                    _PARSED[key] = (error_line(root),)
        parsed = _PARSED[key]
        if isinstance(parsed, tuple):
            if skipped is not None:
                skipped.append(Unreadable(relative, parsed[0], part, len(parsed) > 1))
            return parsed[1] if len(parsed) > 1 else None
        return parsed

    def _in_bodies(self, root: Node) -> bool:
        """Whether every error and every missing token is inside a body and no `}` is
        missing: recovery that folds the declarations after a broken body into it leaves
        its `}` missing."""
        for node in nodes(root):
            if node.is_missing and node.type == "}":
                return False
            if (node.type == "ERROR" or node.is_missing) and not self._in_body(node):
                return False
        return True

    def _in_body(self, node: Node) -> bool:
        above = node.parent
        while above is not None:
            if above.type in self.bodies and (
                above.parent is None or above.parent.type not in self.declaring
            ):
                return True
            above = above.parent
        return False

    def comments(self, text: str) -> list[tuple[int, bool, str]]:
        """(line, alone on its line, the comment from its marker on) of each comment."""
        root = self.parser.parse(text.encode("utf-8")).root_node
        lines = text.splitlines()
        found = []
        for node in nodes(root):
            if node.type in COMMENTS:
                row, column = node.start_point
                before = lines[row][:column] if row < len(lines) else ""
                found.append((row + 1, not before.strip(), _text(node)))
        return found

    def definitions(self, path: Path, kinds: tuple[str, ...]) -> list[Span]:
        """The span of each node of these kinds in a file."""
        root = self.parse(path, path.as_posix())
        return [
            (line(node), node.end_point[0] + 1, line(node))
            for node in (nodes(root) if root is not None else ())
            if node.type in kinds
        ]


def error_line(node: Node) -> int:
    for inner in nodes(node):
        if inner.type == "ERROR" or inner.is_missing:
            return inner.start_point[0] + 1
    return node.start_point[0] + 1


def nodes(node: Node, skip: tuple[str, ...] = ()) -> Iterable[Node]:
    """The node and every node under it, in order; not under a node of a type in `skip`."""
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        if current.type not in skip:
            stack.extend(reversed(current.children))


def _text(node: Node | None) -> str:
    return node.text.decode("utf-8", "replace") if node is not None else ""


text = _text


def line(node: Node) -> int:
    return node.start_point[0] + 1


def one_line(written: str) -> str:
    """A signature as it would be written on one line, cut."""
    written = re.sub(r"([(<\[{])\s*\n\s*", r"\1", written)
    written = re.sub(r",?\s*\n\s*([)>\]}])", r"\1", written)
    written = " ".join(written.split())
    return written if len(written) <= MAX_SIGNATURE else written[: MAX_SIGNATURE - 1] + "…"


# ---------- descriptions ----------


def comments_above(node: Node, between: tuple[str, ...] = ()) -> list[Node]:
    """The comments directly above a node, each alone on its line, with no blank line
    between them or below them, in order; past nodes of a type in `between` (Rust's
    attributes), which are no comment."""
    found: list[Node] = []
    below, before = node, node.prev_sibling
    while (
        before is not None
        and before.type in (*COMMENTS, *between)
        and _last_row(before) == below.start_point[0] - 1
        and _alone(before)
    ):
        if before.type in COMMENTS:
            found.insert(0, before)
        below, before = before, before.prev_sibling
    return found


def _alone(comment: Node) -> bool:
    """Whether nothing before a comment ends on its line."""
    before = comment.prev_sibling
    return before is None or _last_row(before) < comment.start_point[0]


def _last_row(node: Node) -> int:
    """The row a node ends on; a Rust line comment ends with its line's end."""
    row, column = node.end_point
    return row - 1 if column == 0 and row > node.start_point[0] else row


def first_line(comment: str) -> str:
    """The first line of a comment that says something: its markers apart, not a line that
    tells a tool something (`@param`, `seam:`, `eslint-disable`)."""
    body = comment.removeprefix("/**").removeprefix("/*").removesuffix("*/")
    for said in body.splitlines():
        said = _MARKER.sub("", said).strip()
        if said and not _directive(said):
            return said
    return ""


# where a comment line starts: `//`, `///` and `//!`, `/*`, `/**`, a `*` going on; or ends
_MARKER = re.compile(r"^\s*(//[/!]?|/\*\*?|\*/?)?|\*/\s*$")


def first_sentence(comments: list[Node]) -> str:
    """The first sentence of the paragraph that first says something in these comments,
    over its lines, as a doc comment summarises."""
    said = first_line("\n".join(_text(c) for c in comments))
    if not said:
        return ""
    lines = [_MARKER.sub("", raw).strip() for c in comments for raw in _text(c).splitlines()]
    start = next(i for i, written in enumerate(lines) if said in written)
    end = next((i for i in range(start, len(lines)) if not lines[i]), len(lines))
    paragraph = " ".join(lines[start:end])
    first = re.match(r"(.+?[.!?])(\s|$)", paragraph[paragraph.find(said) :])
    return first.group(1) if first else paragraph[paragraph.find(said) :]


def _directive(said: str) -> bool:
    return said.startswith(("@", "seam:", "eslint", "prettier-ignore", "tslint:", "nolint"))


# ---------- parts ----------


class Parts:
    """Where the parts are: `modules` those under the module root, `outside` those whose code
    is at a path outside it, each name -> (its path, its files). A reader fills `modules`,
    then calls `place` for the parts at a path and the files of the parts inside others."""

    def __init__(self, tree, source_files: Callable[[Path], list[Path]]):
        self.tree, self.root = tree, tree.root
        self.dir = tree.root / tree.module_root
        self.source_files = source_files
        self.modules: dict[str, tuple[Path, list[Path]]] = {}
        self.outside: dict[str, tuple[Path, list[Path]]] = {}

    def add(self, name: str, child: Path, files: list[Path] | None = None) -> None:
        files = self.source_files(child) if files is None else files
        if not files:
            return
        if name in self.modules:
            where = [self.modules[name][0], child]
            raise SeamfulError(
                f"two parts are named {name}: " + " and ".join(p.as_posix() for p in where)
            )
        self.modules[name] = (child, files)

    def place(self) -> None:
        """Add the parts at a path outside the module root, and leave out of each part but
        the entry point the files of the parts inside its folder."""
        for name, relative in self.tree.run_parts.items():
            if name in self.modules:
                raise SeamfulError(
                    f"two parts are named {name}: one in the package, one at {relative}"
                )
            start = self.root / relative
            if start.exists():
                self.outside[name] = (start, self.source_files(start))
        for found in (self.modules, self.outside):
            homes = [path for name, (path, _) in found.items() if name != ROOT]
            for name, (path, files) in list(found.items()):
                if name == ROOT:
                    continue  # its files are those the reader gave it
                inner = [h for h in homes if h != path and inside(h, path)]
                found[name] = (path, [f for f in files if not any(inside(f, h) for h in inner)])
        self.names = set(self.modules) - {ROOT}
        self.owners = {path: name for name, path in self.files()}

    def every(self) -> dict[str, tuple[Path, list[Path]]]:
        return self.outside | self.modules

    def part_of(self, path: Path) -> str | None:
        """The part whose file this is, or the deepest part that is the file or folder at
        `path` or holds it."""
        if path in self.owners:
            return self.owners[path]
        homes = [(name, home) for name, (home, _) in self.every().items() if name != ROOT]
        found = [(name, home) for name, home in homes if inside(path, home)]
        return max(found, key=lambda each: len(each[1].parts))[0] if found else None

    def files(self) -> list[tuple[str, Path]]:
        return [(name, path) for name, (_, files) in self.every().items() for path in files]


# ---------- imports, and what is built on them ----------


class Import:
    """One place where a file names another: `spec` as written, the names taken, and
    whether it is a load whose string is built at run time."""

    def __init__(self, spec: str, line: int, names: tuple[str, ...], built: bool = False):
        self.spec, self.line, self.names, self.built = spec, line, names, built


class Reader:
    """One reading of a tree: its parts, and the imports of each file with the part each
    names. A language gives `parts`; `parse(path)`, the file's tree or None; `tests()`, the
    test files; `targets(file, root)`, each import of the file as (`Import`, the file or
    folder it names, the part that is); and `reach(owner, file, import, path, part)`,
    whether that import, by a file of `owner` (None: a test), is a private reach."""

    parts: Parts

    def __init__(self, tree):
        self.tree, self.root = tree, tree.root

    def relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def tests_importing(self) -> dict[str, list[str]]:
        """Part -> the test files that import it, by path."""
        found: dict[str, list[str]] = {}
        for path in self.tests():
            root = self.parse(path)
            targets = {t for _, _, t in self.targets(path, root) if t} if root else set()
            for part in sorted(targets):
                found.setdefault(part, []).append(self.relative(path))
        return found

    def private_reaches(self) -> list[Reach]:
        """Where a file of a part, or a test, reaches what another part keeps private."""
        files = self.parts.files() + [(None, path) for path in self.tests()]
        found = []
        for owner, path in files:
            root = self.parse(path)
            for said, target_path, target in self.targets(path, root) if root else ():
                if self.reach(owner, path, said, target_path, target):
                    found.append(Reach(owner, target, said.spec, self.relative(path), said.line))
        return sorted(found, key=lambda r: (r.file, r.line, r.name))


# ---------- entries ----------


def entry(
    part: str, name: str, file: str, span: tuple[int, int] | None, how: str, pointers: list
) -> dict:
    """An entry as `Language.entries` gives it; with no `span`, the whole file is started
    and carries no use case of its own."""
    first, last = span or (1, 1)
    carried = [
        p.name
        for p in pointers
        if span and p.kind == "use" and p.file == file and first <= p.line <= last
    ]
    return {
        "part": bones.ENTRY if part == ROOT else part,
        "name": name,
        "file": file,
        "line": first,
        "how": how,
        "uses": list(dict.fromkeys(carried)),
        "no_use": span is not None and not carried,
    }


def registration(chain: str, said: str | None, handler: str | None) -> str:
    """How a registration is written, its function apart: `app.get("/x", …)`."""
    given = [f'"{said}"'] if said is not None else []
    return f"{chain}({', '.join([*given, handler or '…'])})"


def entries(found: Iterable[tuple[str, str, str, Node, str]], pointers: list) -> list[dict]:
    """An entry for each (part, name, file, the function, how), the first one found at a
    line kept, by file and line."""
    kept: dict[tuple[str, int], dict] = {}
    for part, name, file, node, how in found:
        span = (line(node), node.end_point[0] + 1)
        kept.setdefault((file, span[0]), entry(part, name, file, span, how, pointers))
    return [kept[key] for key in sorted(kept)]


# ---------- the map ----------


def module(
    name: str,
    path: str,
    symbols: list[Symbol],
    sites: list[Site],
    functions: int,
    run: bool,
    writes: list[tuple[str, int, str]],
    doc: str,
    files: tuple[str, ...] = (),
) -> Module:
    """A part as the map has it: what it offers, imports and writes, each in its order."""
    return Module(
        name,
        path,
        tuple(sorted(symbols, key=lambda s: (s.file, s.line, s.name))),
        tuple(sorted({site.target for site in sites})),
        functions,
        (),
        run,
        tuple(sorted(sites, key=lambda s: (s.file, s.line))),
        tuple(sorted(writes)),
        doc,
        False,
        files,
    )


def app_map(found: list[Module], skipped: list[Unreadable]) -> AppMap:
    """The map of these parts, with the files skipped, and those read around an error."""
    found.sort(key=lambda m: (m.name != ROOT, m.name))
    skipped = sorted(skipped, key=lambda s: s.file)
    return AppMap(
        tuple(found),
        tuple(s for s in skipped if not s.read),
        tuple(s for s in skipped if s.read),
    )


def in_signatures(module: Module, roots: dict[str, Node], shows: dict[str, tuple]) -> set[str]:
    """The type names a function, method, field or class the part offers shows to whoever
    uses it: in the fields `shows` names for the kind of node it is. `roots`: file -> its
    tree."""
    offered = {(s.file, s.line) for s in module.symbols if s.kind != "value"}
    found: set[str] = set()
    for file, root in roots.items():
        for node in nodes(root):
            if node.type in shows and (file, line(node)) in offered:
                typed = [node.child_by_field_name(field) for field in shows[node.type]]
                found |= {
                    _text(n) for t in typed if t for n in nodes(t) if n.type == "type_identifier"
                }
    return found


# ---------- the language ----------


class Language:
    """A language read with tree-sitter: what the contract asks, from the functions of its
    module that bear the contract's names and its `SYNTAX`. It cannot follow calls yet, nor
    read parameters from a signature; a dependency is imported by its name."""

    READ = ("extract", "export_uses", "tests_importing", "private_reaches", "imported_packages")
    READ += ("settings", "children", "source_files", "definitions", "entries", "started")

    def __init__(self, functions: dict):
        for name in self.READ:
            setattr(self, name, functions[name])
        self.comments = functions["SYNTAX"].comments

    def imported_as(self, dependency: str) -> str:
        return dependency

    def parameters(self, signature: str) -> dict[str, str] | None:
        return None

    def follower(self, root: Path, manifest):
        return None
