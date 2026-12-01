"""Reading Swift with tree-sitter. A part is a SwiftPM target, named by its module
(`RunletEngine`), in the package graph the layout's `package_file` starts: that manifest and
every one its `.package(path:)` dependencies lead to. The Swift files in no package's
folder, and those of each executable target, are the entry point. A part offers its
`public` and `open` names; a `@testable import` that uses an `internal` one is a private
reach, but from the part's own test target."""

import os
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import tree_sitter_swift
from tree_sitter import Node

from seamful.appmap import ROOT, AppMap, Site, Symbol, Unreadable
from seamful.errors import SeamfulError
from seamful.extract import sitter, sql
from seamful.extract.contract import Reach, Span, Tree, Use
from seamful.extract.sitter import Import, inside
from seamful.extract.sitter import line as _line
from seamful.extract.sitter import nodes as _nodes
from seamful.extract.sitter import text as _text

SYNTAX = sitter.Syntax(
    "swift", tree_sitter_swift.language(), ("function_body", "computed_property", "lambda_literal")
)
SKIPPED = {".build", "SourcePackages", "DerivedData"}  # what the tools build or fetch
MANIFEST = "Package.swift"
# the calls of a manifest that declare a target, by the kind they make
KINDS = ("target", "executableTarget", "testTarget", "systemLibrary", "binaryTarget")
KINDS += ("plugin", "macro")
SOURCE_ROOTS = ("Sources", "Source", "src", "srcs")  # where SwiftPM looks for a target
TYPES = ("struct", "class", "enum", "actor", "extension")  # what a `class_declaration` is
OFFERED = ("public", "open", "package")
KEPT = ("private", "fileprivate", "internal")
FUNCTIONS = ("function_declaration", "init_declaration")
NAMES = ("simple_identifier", "type_identifier")
SQL_CALLS = {"execute", "statement", "prepare", "sqlite3_exec", "sqlite3_prepare"}
SQL_CALLS |= {"sqlite3_prepare_v2", "sqlite3_prepare_v3"}
STRINGS = ("line_string_literal", "multi_line_string_literal")
# a type that conforms to one of these is started from outside, at this member
STARTED = {
    "AppIntent": "perform",
    "AppShortcutsProvider": "appShortcuts",
    "ParsableCommand": "run",
    "AsyncParsableCommand": "run",
}
DECLARATIONS = ("function_declaration", "class_declaration", "protocol_declaration")
DECLARATIONS += ("typealias_declaration", "property_declaration")


# ---------- files ----------


def _skipped(name: str) -> bool:
    return name in SKIPPED


def _is_test_path(path: str) -> bool:
    """Whether a file is under a folder of tests: `Tests`, or one whose name ends in it
    (`Tests/StoreTests/`, Xcode's `AppUITests/`)."""
    folders = path.replace("\\", "/").split("/")[:-1]
    return any(folder.endswith("Tests") for folder in folders)


def _is_source(path: str) -> bool:
    """Whether a file is Swift source: not a manifest, not a test."""
    name = path.rpartition("/")[2]
    return name.endswith(".swift") and name != MANIFEST and not _is_test_path(path)


def _walk(start: Path) -> list[Path]:
    return sitter.walk(start, _skipped)


def source_files(start: Path) -> list[Path]:
    """The Swift source at a path: the file, or those under the folder; tests and
    manifests apart."""
    if start.is_file():
        return [start] if _is_source(start.as_posix()) else []
    return [p for p in _walk(start) if _is_source(p.as_posix())] if start.is_dir() else []


def children(folder: Path) -> list[tuple[str, str]]:
    """No part is inside a target: a target has no member parts."""
    return []


# ---------- manifests ----------


@dataclass(frozen=True)
class Target:
    """A target as its manifest declares it. `locals`: the dependencies named by a bare
    string, `.target(name:)` or `.byName(name:)`; `products`: `package:product` of each
    `.product(name:package:)`; `problem`: why it cannot be read as written ("" when it
    can): `computed name`, `computed path`, `sources` or `exclude`."""

    name: str
    kind: str
    path: str | None
    locals: tuple[str, ...]
    products: tuple[str, ...]
    line: int
    problem: str = ""


@dataclass(frozen=True)
class Package:
    """A manifest: its path from the root (posix), its targets, the manifests of the local
    packages it depends on, and the identities of the remote ones (`swift-collections`)."""

    file: str
    targets: tuple[Target, ...]
    local: tuple[str, ...]
    remote: tuple[str, ...]


def _literal(node: Node | None) -> str | None:
    """The text of a string literal written as it is; None for anything else, such as a
    string with `\\(…)` in it."""
    if node is None or node.type != "line_string_literal":
        return None
    if any(child.type == "interpolated_expression" for child in node.named_children):
        return None
    return _text(node)[1:-1]


def _called(call: Node) -> str:
    """What a call of a manifest calls: `target` for `.target(…)`, `Package` for
    `Package(…)`."""
    callee = call.named_children[0] if call.named_children else None
    if callee is None:
        return ""
    return _text(callee).lstrip(".") if callee.type == "prefix_expression" else _text(callee)


def _arguments(call: Node) -> dict[str, Node]:
    """A call's arguments by their label; an argument with none is left out."""
    suffix = next((c for c in call.named_children if c.type == "call_suffix"), None)
    arguments = next((c for c in suffix.named_children if c.type == "value_arguments"), None)
    found = {}
    for argument in arguments.named_children if arguments is not None else ():
        label = argument.child_by_field_name("name")
        value = argument.child_by_field_name("value")
        if label is not None and value is not None:
            found.setdefault(_text(label), value)
    return found


def _elements(node: Node | None) -> list[Node]:
    return node.named_children if node is not None and node.type == "array_literal" else []


def _target(call: Node, kind: str) -> Target:
    given = _arguments(call)
    name = _literal(given.get("name"))
    path = _literal(given.get("path"))
    locals_, products = [], []
    for element in _elements(given.get("dependencies")):
        said = _literal(element)
        if said is not None:
            locals_.append(said)
        elif element.type == "call_expression" and _called(element) in ("target", "byName"):
            named = _literal(_arguments(element).get("name"))
            locals_ += [named] if named else []
        elif element.type == "call_expression" and _called(element) == "product":
            inner = _arguments(element)
            product, package = _literal(inner.get("name")), _literal(inner.get("package"))
            products += [f"{package}:{product}"] if product and package else []
    problem = ""
    if not name:
        problem = "computed name"
    elif "path" in given and path is None:
        problem = "computed path"
    elif "sources" in given or "exclude" in given:
        problem = "sources" if "sources" in given else "exclude"
    return Target(name or "", kind, path, tuple(locals_), tuple(products), _line(call), problem)


def _package_call(root: Node) -> Node | None:
    """The `Package(…)` call of a manifest."""
    return next(
        (n for n in _nodes(root) if n.type == "call_expression" and _called(n) == "Package"),
        None,
    )


def _targets_list(root: Node) -> Node | None:
    """The `targets:` argument of the `Package(…)` call, as written."""
    call = _package_call(root)
    return _arguments(call).get("targets") if call is not None else None


def _manifest(text: str, file: str) -> Package:
    """What a manifest declares, as written: the targets its `Package(…)` lists and the
    packages it depends on. A target whose name, path or files are not written plainly
    carries its problem; so does an element of the list that is no target written out."""
    root = SYNTAX.parser.parse(text.encode("utf-8")).root_node
    folder = os.path.dirname(file)
    call = _package_call(root)
    given = _arguments(call) if call is not None else {}
    targets, local, remote = [], [], []
    listed = given.get("targets")
    if listed is not None and listed.type != "array_literal":
        targets.append(Target("", "target", None, (), (), _line(listed), "computed target"))
    for element in _elements(listed):
        written = element.type == "call_expression"
        called = _called(element).removeprefix("Target.") if written else ""
        if called in KINDS:
            targets.append(_target(element, called))
        else:
            targets.append(Target("", "target", None, (), (), _line(element), "computed target"))
    for element in _elements(given.get("dependencies")):
        if element.type != "call_expression" or _called(element) != "package":
            continue
        inner = _arguments(element)
        path, url = _literal(inner.get("path")), _literal(inner.get("url"))
        if path is not None:
            local.append(os.path.normpath(os.path.join(folder, path, MANIFEST)))
        elif url is not None:
            remote.append(url.rstrip("/").rpartition("/")[2].removesuffix(".git"))
    return Package(
        os.path.normpath(file), tuple(targets), tuple(dict.fromkeys(local)), tuple(remote)
    )


def _packages(file: str, read) -> list[Package]:
    """The manifest at `file` and every manifest its `.package(path:)` dependencies lead
    to, each once, nearest first; one `read` gives no text for is left out. `read(path)`
    gives the text of a file from the project root, or None."""
    found: list[Package] = []
    seen: set[str] = set()
    waiting = [os.path.normpath(file)]
    while waiting:
        current = waiting.pop(0)
        if current in seen:
            continue
        seen.add(current)
        text = read(current)
        if text is None:
            continue
        package = _manifest(text, current)
        found.append(package)
        waiting += [p for p in package.local if p not in seen]
    return found


def settings(file: str, read) -> dict | None:
    """A `Package.swift`, with the graph it starts: `targets`, the name of every target in
    it, and `dependencies`, the products its non-test targets need from packages that are
    not in it, each as the module it is imported as (a product of a remote package by its
    name, a bare name that is no target of the graph as itself)."""
    if not file.endswith(MANIFEST):
        return None
    packages = _packages(file, read)
    if not packages:
        return None
    targets = {t.name for p in packages for t in p.targets if t.name}
    remote = {identity for p in packages for identity in p.remote}
    needed = set()
    for target in (t for p in packages for t in p.targets if t.kind != "testTarget"):
        for package, _, product in (p.partition(":") for p in target.products):
            needed |= {product} if package in remote else set()
        needed |= set(target.locals)
    return {"targets": sorted(targets), "dependencies": sorted(needed - targets)}


def _read(root: Path):
    """A `read` of the files under a folder, by their path from it."""

    def read(relative: str) -> str | None:
        path = root / relative
        return path.read_text(encoding="utf-8") if path.is_file() else None

    return read


# ---------- parsing ----------


def _parse(
    path: Path, relative: str, skipped: list[Unreadable] | None = None, part: str | None = None
) -> Node | None:
    return SYNTAX.parse(path, relative, skipped, part)


# ---------- parts ----------


def _folder(home: Path, target: Target, single: bool) -> Path | None:
    """Where a target's files are: its `path`; else `<root>/<name>` for the first of
    SwiftPM's roots that has it (a test target's under `Tests`); else, in a package of
    one target, the root itself."""
    if target.path is not None:
        return home / target.path
    test = target.kind == "testTarget"
    roots = ("Tests", *SOURCE_ROOTS) if test else SOURCE_ROOTS
    for root in roots:
        if (home / root / target.name).is_dir():
            return home / root / target.name
    for root in SOURCE_ROOTS if single and not test else ():
        if (home / root).is_dir():
            return home / root
    return None


def _why(target: Target) -> str:
    """Why a target cannot be read as written, in words."""
    if target.problem == "computed name":
        return "a target whose name is not written out"
    if target.problem == "computed target":
        return "an element of `targets:` that is no target written out"
    if target.problem == "computed path":
        return f"target {target.name} has a path that is not written out"
    return f"target {target.name} narrows its files with `{target.problem}:`"


class _Parts(sitter.Parts):
    """The library targets of the package graph, by module name. The entry point: the
    executable targets, and the source in no target that is neither under a package's
    source roots nor in a package outside the graph."""

    def __init__(self, tree: Tree):
        super().__init__(tree, source_files)
        start = tree.layout.get("package_file") or os.path.join(tree.module_root, MANIFEST)
        if _read(self.root)(os.path.normpath(start)) is None:
            raise SeamfulError(
                f"no {os.path.normpath(start)}: the layout's package_file names the manifest "
                "the app hangs from (--param package_file=<path>)"
            )
        self.packages = _packages(start, _read(self.root))
        self.targets: dict[str, Target] = {}
        self.folders: dict[str, Path] = {}  # a target that has files -> its folder
        self.executables: dict[str, list[Path]] = {}
        self.problems: list[Unreadable] = []
        self.owns: dict[str, str] = {}  # a test target -> the part it is the tests of
        everything = _walk(self.dir)
        homes = {self.root / os.path.dirname(p.file) for p in self.packages}
        others = [f.parent for f in everything if f.name == MANIFEST and f.parent not in homes]
        apart = [h / r for h in homes for r in SOURCE_ROOTS] + others
        for package in self.packages:
            home = self.root / os.path.dirname(package.file)
            built = [t for t in package.targets if t.kind != "testTarget"]
            for target in package.targets:
                self.targets.setdefault(target.name, target)
                if target.problem:
                    whose = target.name or "(unnamed target)"
                    why = _why(target)
                    self.problems.append(Unreadable(package.file, target.line, whose, why=why))
                    continue
                folder = _folder(home, target, len(built) == 1)
                if folder is None or not folder.is_dir():
                    continue
                apart.append(folder)
                tests = f"{folder.relative_to(self.root).as_posix()}/x.swift"
                if target.kind == "testTarget" and not _is_test_path(tests):
                    why = f"test target {target.name} is in no folder named or ending in Tests"
                    self.problems.append(
                        Unreadable(package.file, target.line, target.name, why=why)
                    )
                    continue
                self.folders[target.name] = folder
                if target.kind == "target":
                    self.add(target.name, folder)
                elif target.kind == "executableTarget":
                    self.executables[target.name] = source_files(folder)
        tests = [n for n, t in self.targets.items() if t.kind == "testTarget"]
        for name in tests:
            mine = [d for d in self.targets[name].locals if d in self.modules]
            own = name.removesuffix("Tests") if name.endswith("Tests") else ""
            if own in self.modules or len(mine) == 1:
                self.owns[name] = own if own in self.modules else mine[0]
        loose = [
            f
            for f in everything
            if _is_source(f.relative_to(self.root).as_posix())
            and not any(inside(f, folder) for folder in apart)
        ]
        started = [f for files in self.executables.values() for f in files]
        if loose or started:
            self.modules[ROOT] = (self.dir, sorted(loose + started))
        self.place()
        self.everything = everything
        self.others = others

    def tests(self) -> list[Path]:
        """The Swift files under a folder of tests, not in a package outside the graph."""
        return [
            f
            for f in self.everything
            if f.suffix == ".swift"
            and _is_test_path(f.relative_to(self.root).as_posix())
            and not any(inside(f, other) for other in self.others)
        ]


# ---------- what a part offers ----------


def _modifiers(node: Node) -> list[str]:
    """The words of a declaration's modifiers: `public`, `static`, `private`."""
    found = next((c for c in node.named_children if c.type == "modifiers"), None)
    return _text(found).split() if found is not None else []


def _kind(node: Node) -> str:
    """What a `class_declaration` declares: `struct`, `class`, `enum`, `actor` or
    `extension`."""
    return next((c.type for c in node.children if not c.is_named and c.type in TYPES), "")


def _doc(node: Node) -> str:
    """The first sentence of the `///` or `/** */` comment directly above a declaration."""
    said = [c for c in sitter.comments_above(node) if _text(c).startswith(("///", "/**"))]
    return sitter.first_sentence(said)


def _signature(node: Node) -> str:
    """What a declaration says between its name and its body, on one line, cut: a
    function's generics, parameters, effects and result (an initializer's and a subscript's
    from their keyword), a type's generics, conformances and constraints, a macro's
    parameters and result."""
    if node.type in ("init_declaration", "subscript_declaration"):
        keyword = "init" if node.type == "init_declaration" else "subscript"
        start = next(c for c in node.children if c.type == keyword).end_byte
    else:
        named = node.child_by_field_name("name")
        if node.type == "macro_declaration":
            named = next(c for c in node.named_children if c.type == "simple_identifier")
        start = named.end_byte
    body = node.child_by_field_name("definition") or _body(node)
    end = body.start_byte if body is not None else node.end_byte
    written = node.text[start - node.start_byte : end - node.start_byte]
    return sitter.one_line(written.decode("utf-8", "replace").strip().removesuffix("="))


def _body(node: Node) -> Node | None:
    return node.child_by_field_name("body") or next(
        (c for c in node.named_children if c.type in ("function_body", "computed_property")),
        None,
    )


def _property(node: Node) -> tuple[str, str]:
    """A property's name and its signature: its written type (`: String`), with
    `{ get }` or `{ get set }` when it is computed or a protocol asks for it; "" when no
    type is written."""
    pattern = node.child_by_field_name("name")
    bound = next((n for n in _nodes(pattern) if n.type == "simple_identifier"), pattern)
    typed = next((c for c in node.named_children if c.type == "type_annotation"), None)
    signature = sitter.one_line(_text(typed)) if typed is not None else ""
    computed = node.child_by_field_name("computed_value")
    asked = next(
        (c for c in node.named_children if c.type == "protocol_property_requirements"), None
    )
    if asked is not None and signature:
        signature += " " + sitter.one_line(_text(asked))
    elif computed is not None and signature:
        setter = any(n.type == "computed_setter" for n in _nodes(computed))
        signature += " { get set }" if setter else " { get }"
    return _text(bound), signature


def _offered(node: Node, default: bool) -> bool:
    """Whether a declaration is offered: it says `public`, `open` or `package`, or it is in
    a public extension or protocol and keeps nothing back."""
    said = _modifiers(node)
    return any(m in OFFERED for m in said) or default and not any(m in KEPT for m in said)


def _symbol(name: str, kind: str, node: Node, file: str, signature: str = "") -> Symbol:
    return Symbol(name, kind, signature, _doc(node), False, file, _line(node))


def _type(node: Node, name: str, file: str, public: bool) -> list[Symbol]:
    """A type and its members as the part offers them: the type when it is public (an
    extension is no type of its own), and its public members, those of a public extension
    or protocol unless they keep themselves back, under `name`."""
    found = []
    extension = _kind(node) == "extension"
    if public and not extension:
        found.append(_symbol(name, "class", node, file, _signature(node)))
    if not public and not extension:
        return found
    inherited = public and (extension or node.type == "protocol_declaration")
    body = node.child_by_field_name("body")
    for member in body.named_children if body is not None else ():
        if member.type == "enum_entry":
            found += _cases(member, name, file) if public else []
        elif _offered(member, inherited) or member.type == "associatedtype_declaration" and public:
            found += _member(member, name, file)
    return found


def _cases(entry: Node, owner: str, file: str) -> list[Symbol]:
    """Each case an `enum_entry` names, with the values it carries as its signature."""
    found: list[Symbol] = []
    for index, child in enumerate(entry.children):
        field = entry.field_name_for_child(index)
        if field == "name":
            found.append(_symbol(f"{owner}.{_text(child)}", "field", entry, file))
        elif field == "data_contents" and found:
            last = found[-1]
            found[-1] = Symbol(last.name, last.kind, _text(child), last.doc, False, file, last.line)
    return found


def _member(node: Node, owner: str, file: str) -> list[Symbol]:
    """A member of a type as the part offers it: a method, initializer, subscript,
    property, nested type or typealias."""
    kind = node.type
    if kind in ("function_declaration", "protocol_function_declaration"):
        name = f"{owner}.{_text(node.child_by_field_name('name'))}"
        return [_symbol(name, "method", node, file, _signature(node))]
    if kind in ("init_declaration", "subscript_declaration"):
        keyword = "init" if kind == "init_declaration" else "subscript"
        return [_symbol(f"{owner}.{keyword}", "method", node, file, _signature(node))]
    if kind in ("property_declaration", "protocol_property_declaration"):
        name, signature = _property(node)
        return [_symbol(f"{owner}.{name}", "field", node, file, signature)]
    if kind in ("typealias_declaration", "associatedtype_declaration"):
        name = f"{owner}.{_text(node.child_by_field_name('name'))}"
        return [_symbol(name, "type", node, file)]
    if kind in ("class_declaration", "protocol_declaration"):
        name = f"{owner}.{_text(node.child_by_field_name('name'))}"
        return _type(node, name, file, True)
    return []


def _symbols(roots: dict[str, Node]) -> list[Symbol]:
    """The public top-level functions, macros, types with their public members,
    typealiases and values of a part; the public members of its extensions, under the
    type extended."""
    found = []
    for file, root in roots.items():
        for top in root.named_children:
            if top.type == "function_declaration" and _offered(top, False):
                name = _text(top.child_by_field_name("name"))
                found.append(_symbol(name, "function", top, file, _signature(top)))
            elif top.type == "macro_declaration" and _offered(top, False):
                name = _text(next(c for c in top.named_children if c.type == "simple_identifier"))
                found.append(_symbol(name, "function", top, file, _signature(top)))
            elif top.type in ("class_declaration", "protocol_declaration"):
                name = _text(top.child_by_field_name("name"))
                found += _type(top, name, file, _offered(top, False))
            elif top.type == "typealias_declaration" and _offered(top, False):
                found.append(_symbol(_text(top.child_by_field_name("name")), "type", top, file))
            elif top.type == "property_declaration" and _offered(top, False):
                name, signature = _property(top)
                found.append(_symbol(name, "value", top, file, signature))
    return found


def _part_doc(name: str, roots: dict[str, Node]) -> str:
    """The first sentence of the comment at the top of the part's file named after it,
    when that comment is no declaration's."""
    root = next((r for f, r in roots.items() if f.endswith(f"/{name}.swift")), None)
    leading = []
    for top in root.named_children if root is not None else ():
        if top.type not in sitter.COMMENTS:
            if leading and top.start_point[0] == leading[-1].end_point[0] + 1:
                return ""  # it is the doc of what follows
            break
        leading.append(top)
    return sitter.first_sentence(leading)


# ---------- imports, and what is built on them ----------


def _imports(root: Node) -> list[tuple[str, int, bool]]:
    """(module, line, whether it is a `@testable import`) of each import of a file."""
    found = []
    for top in root.named_children:
        if top.type == "import_declaration":
            named = next((c for c in top.named_children if c.type == "identifier"), None)
            module = _text(named).split(".")[0]
            found.append((module, _line(top), "@testable" in _modifiers(top)))
    return found


def _names(node: Node | None) -> Counter[str]:
    """How often a file, or a declaration, mentions each name, in the order it first does;
    its imports apart."""
    found: Counter[str] = Counter()
    for inner in _nodes(node, ("import_declaration",)) if node is not None else ():
        if inner.type in NAMES:
            found[_text(inner)] += 1
    return found


def _declared(top: Node) -> str:
    """The name a top-level declaration gives."""
    if top.type == "property_declaration":
        return _property(top)[0]
    return _text(top.child_by_field_name("name"))


class _Reader(sitter.Reader):
    """The parts of a tree and the imports of each file: an import of a part takes the
    names it offers that the file uses."""

    def __init__(self, tree: Tree):
        super().__init__(tree)
        self.parts = _Parts(tree)
        self._offered: dict[str, set[str]] | None = None

    def parse(self, path: Path) -> Node | None:
        return _parse(path, self.relative(path))

    def tests(self) -> list[Path]:
        return self.parts.tests()

    def roots(self, part: str) -> dict[str, Node]:
        """A part's files that can be read, by their path from the root -> their tree."""
        files = self.parts.modules[part][1]
        return {self.relative(f): r for f in files if (r := self.parse(f)) is not None}

    @property
    def offered(self) -> dict[str, set[str]]:
        """Part -> the top-level names it offers."""
        if self._offered is None:
            self._offered = {
                part: {s.name for s in _symbols(self.roots(part)) if "." not in s.name}
                for part in self.parts.names
            }
        return self._offered

    def internal(self, part: str) -> set[str]:
        """The top-level names of a part that only its own module sees, and `@testable`."""
        return {
            _declared(top)
            for root in self.roots(part).values()
            for top in root.named_children
            if top.type in DECLARATIONS
            and _kind(top) != "extension"
            and not any(m in (*OFFERED, "private", "fileprivate") for m in _modifiers(top))
        }

    def targets(self, file: Path, root: Node) -> list[tuple[Import, Path | None, str | None]]:
        """Each import, with the names the file takes through it when it is of a part."""
        names = _names(root)
        found = []
        for module, at, _ in _imports(root):
            target = module if module in self.parts.names else None
            offered = self.offered.get(target, set()) if target else set()
            taken = tuple(n for n in names if n in offered)
            found.append((Import(module, at, taken), self.parts.folders.get(module), target))
        return found

    def test_target(self, file: Path) -> str | None:
        """The test target a test file is in."""
        return next(
            (
                name
                for name, folder in self.parts.folders.items()
                if self.parts.targets[name].kind == "testTarget" and inside(file, folder)
            ),
            None,
        )

    def private_reaches(self) -> list[Reach]:
        """Each internal name a file uses through a `@testable import` of another part; a
        test target may use those of the part it is the tests of."""
        files = self.parts.files() + [(None, path) for path in self.tests()]
        found = []
        for owner, path in files:
            root = self.parse(path)
            if root is None:
                continue
            own = self.parts.owns.get(self.test_target(path) or "") if owner is None else None
            used = set(_names(root))
            for module, at, testable in _imports(root):
                if not testable or module not in self.parts.names or module in (owner, own):
                    continue
                for name in sorted(used & self.internal(module)):
                    found.append(Reach(owner, module, name, self.relative(path), at))
        return sorted(found, key=lambda r: (r.file, r.line, r.name))

    def tests_importing(self) -> dict[str, list[str]]:
        return {part: sorted(files) for part, files in sorted(super().tests_importing().items())}


# ---------- writes ----------


def _given(call: Node) -> list[tuple[str, Node]]:
    """A call's arguments in order: (label, or "", value)."""
    suffix = next((c for c in call.named_children if c.type == "call_suffix"), None)
    arguments = next((c for c in suffix.named_children if c.type == "value_arguments"), None)
    found = []
    for argument in arguments.named_children if arguments is not None else ():
        label, value = argument.child_by_field_name("name"), argument.child_by_field_name("value")
        if value is not None:
            found.append((_text(label) if label is not None else "", value))
    return found


def _string(node: Node) -> str | None:
    """The text of a string literal with nothing put into it; None for anything else."""
    if node.type not in STRINGS:
        return None
    if any(child.type == "interpolated_expression" for child in node.named_children):
        return None
    return _text(node).strip('"')


def _writes(root: Node) -> list[tuple[int, str]]:
    """(line, table) for each line that plainly writes a file or a database: `.write(to:)`,
    `createFile`, `FileHandle(forWritingTo:)` or `(forUpdating:)`; `execute`, `statement`,
    `prepare`, `sqlite3_exec` or `sqlite3_prepare*` given a literal statement that changes
    what is stored. The table each statement names, or ""."""
    found = []
    for call in (n for n in _nodes(root) if n.type == "call_expression"):
        if not any(c.type == "call_suffix" for c in call.named_children):
            continue
        called = _text(call.named_children[0]).rpartition(".")[2]
        given = _given(call)
        first = given[0][0] if given else ""
        if (
            called == "write"
            and first == "to"
            or called == "createFile"
            or called == "FileHandle"
            and first in ("forWritingTo", "forUpdating", "forWritingAtPath", "forUpdatingAtPath")
        ):
            found.append((_line(call), ""))
        elif called in SQL_CALLS:
            said = next((t for _, v in given if (t := _string(v)) is not None), "")
            found += sql.written(_line(call), said)
    return found


# ---------- entries ----------


def _inherits(top: Node) -> list[str]:
    """What a type conforms to or inherits from, as written."""
    return [
        _text(c.child_by_field_name("inherits_from"))
        for c in top.named_children
        if c.type == "inheritance_specifier"
    ]


def _started(root: Node) -> list[tuple[str, Node, str]]:
    """(name, the node, how) for each declaration something outside starts: a `@main`
    type; and the member at which a type that conforms to `AppIntent` (or a protocol whose
    name ends in `Intent`), `AppShortcutsProvider`, `ParsableCommand` or
    `AsyncParsableCommand` is started."""
    found = []
    for top in root.named_children:
        if top.type != "class_declaration" or _kind(top) == "extension":
            continue
        name = _text(top.child_by_field_name("name"))
        if "@main" in _modifiers(top):
            found.append((name, top, "@main"))
        for said in _inherits(top):
            how = "AppIntent" if said.endswith("Intent") else said
            member = STARTED.get(how)
            body = top.child_by_field_name("body")
            for inner in body.named_children if member and body is not None else ():
                if _declared_member(inner) == member:
                    found.append((f"{name}.{member}", inner, how))
                    break
    return found


def _declared_member(node: Node) -> str:
    if node.type == "function_declaration":
        return _text(node.child_by_field_name("name"))
    if node.type == "property_declaration":
        return _property(node)[0]
    return ""


def _entries(tree: Tree, pointers: list) -> list[dict]:
    """{part, name, file, line, how, uses, no_use} for each declaration something outside
    starts (`_started`), and the whole of each executable target, as its command."""
    reader = _Reader(tree)

    def found():
        for target, files in reader.parts.executables.items():
            for path in files:
                parsed = reader.parse(path)
                if path.name == "main.swift" and parsed is not None:
                    yield ROOT, "main", reader.relative(path), parsed, f"the {target} command"
        for part, path in reader.parts.files():
            parsed = reader.parse(path)
            for name, node, how in _started(parsed) if parsed is not None else ():
                yield part, name, reader.relative(path), node, how

    return sitter.entries(found(), pointers)


def entries(root: Path, manifest, pointers: list) -> list[dict]:
    from seamful.extract import tree_of

    tree = tree_of(root, manifest)
    return _entries(tree, pointers) if tree is not None else []


def started(root: Path, layout: dict, app_map: AppMap) -> dict[str, list[str]]:
    """The entry point -> `the <name> command` for each executable target, and `the <name>
    app` for each `@main` type that is a SwiftUI `App`."""
    reader = _Reader(Tree(root, layout))
    said = [f"the {target} command" for target in reader.parts.executables]
    for _, path in (f for f in reader.parts.files() if f[0] == ROOT):
        parsed = reader.parse(path)
        for top in parsed.named_children if parsed is not None else ():
            if top.type == "class_declaration" and "@main" in _modifiers(top):
                if "App" in _inherits(top):
                    said.append(f"the {_text(top.child_by_field_name('name'))} app")
    return {ROOT: said} if said else {}


def definitions(path: Path) -> list[Span]:
    kinds = (*FUNCTIONS, "class_declaration", "protocol_declaration", "lambda_literal")
    return SYNTAX.definitions(path, kinds)


# ---------- the map ----------


def extract(tree: Tree) -> AppMap:
    reader = _Reader(tree)
    parts = reader.parts
    result, skipped = [], list(parts.problems)
    for name, (home, files) in parts.every().items():
        roots: dict[str, Node] = {}
        functions, where = 0, []
        for path in files:
            relative = reader.relative(path)
            root = _parse(path, relative, skipped, name)
            if root is None:
                continue
            roots[relative] = root
            functions += sum(1 for n in _nodes(root) if n.type in FUNCTIONS)
            for said, _, target in reader.targets(path, root):
                if target is not None and target != name:
                    where.append(Site(target, relative, said.line, False, said.names))
        writes = [(file, *write) for file, root in roots.items() for write in _writes(root)]
        symbols = [] if name == ROOT else _symbols(roots)
        own = tuple(reader.relative(p) for p in files) if name == ROOT else ()
        doc = "" if name == ROOT else _part_doc(name, roots)
        at = reader.relative(home)
        result.append(sitter.module(name, at, symbols, where, functions, False, writes, doc, own))
    return sitter.app_map(result, skipped)


def export_uses(tree: Tree, app_map: AppMap) -> dict[tuple[str, str], Use]:
    """(part, name) -> who mentions it, for each public function and type of a part.
    Another part, or the entry point, mentions a name when it takes it through an import;
    a test that imports the part mentions what it names, as the part itself does beyond
    the definition of the name."""
    reader = _Reader(tree)
    parts = reader.parts
    by_parts = {name: set() for name in parts.names}
    by_tests = {name: set() for name in parts.names}
    files = parts.files() + [(None, path) for path in reader.tests()]
    for owner, path in files:
        root = reader.parse(path)
        for said, _, target in reader.targets(path, root) if root is not None else ():
            if target in parts.names and target != owner:
                if owner is None:
                    by_tests[target] |= set(_names(root))
                else:
                    by_parts[target] |= set(said.names)
    found = {}
    for module in app_map.modules:
        if module.name not in parts.names:
            continue
        roots = reader.roots(module.name)
        mentioned: Counter[str] = Counter()
        for root in roots.values():
            mentioned += _names(root)
        for symbol in module.symbols:
            if symbol.kind not in ("function", "class"):
                continue
            shown = {
                word
                for other in module.symbols
                if other is not symbol
                for word in re.findall(r"\b[A-Z]\w*", other.signature)
            }
            defined = _definition(roots.get(symbol.file), symbol.line)
            found[(module.name, symbol.name)] = Use(
                symbol.name in by_parts[module.name],
                mentioned[symbol.name] > _names(defined)[symbol.name],
                symbol.name in by_tests[module.name],
                symbol.kind == "class" and symbol.name in shown,
            )
    return found


def _definition(root: Node | None, line: int) -> Node | None:
    """The top-level declaration on this line."""
    for top in root.named_children if root is not None else ():
        if top.start_point[0] + 1 <= line <= top.end_point[0] + 1:
            return top
    return None


def tests_importing(tree: Tree) -> dict[str, list[str]]:
    return _Reader(tree).tests_importing()


def private_reaches(tree: Tree) -> list[Reach]:
    """Where a file uses an internal name of another part through a `@testable import`."""
    return _Reader(tree).private_reaches()


def imported_packages(root: Path, files: list[Path]) -> set[str]:
    """The modules these files import: the products they need among them, and the
    system's own and the app's parts, which no dependency names."""
    found = set()
    for path in files:
        parsed = _parse(path, path.relative_to(root).as_posix())
        found |= {module for module, _, _ in _imports(parsed)} if parsed is not None else set()
    return found


class Swift(sitter.Language):
    """The Swift language: a part is a SwiftPM target; it offers its public names; a
    `@testable import` of another part's internal names is a private reach."""

    name = "swift"
    title = "Swift"
    described_by = "doc comment"
    suffixes = (".swift",)
    test_marker = "`@Test`, or `func test…` in an `XCTestCase`"

    def is_source(self, path: str) -> bool:
        return _is_source(path)

    def use_test(self, folder: str, use: str) -> str:
        """A use case crosses targets, so its test is in the test target for them:
        `Tests/UseTests/AddItemTests.swift`."""
        name = "".join(word[:1].upper() + word[1:] for word in re.split(r"[-_\s]+", use))
        return f"{folder.rstrip('/')}/{name}Tests.swift"

    def holds_test(self, text: str) -> bool:
        if re.search(r"^\s*@Test\b", text, re.M):
            return True
        return "XCTestCase" in text and bool(re.search(r"^\s*func test\w*\(", text, re.M))

    def new_part(self, tree: Tree, name: str, purpose: str) -> dict[str, str]:
        """A target added to the manifest the app hangs from, with its first file; a
        package of its own when that manifest lists no targets as written."""
        file = tree.layout.get("package_file", MANIFEST)
        manifest = tree.root / file
        text = manifest.read_text(encoding="utf-8") if manifest.is_file() else ""
        listed = _targets_list(SYNTAX.parser.parse(text.encode("utf-8")).root_node)
        source = f"/// {purpose}\n"
        if listed is None or listed.type != "array_literal":
            package = (
                "// swift-tools-version: 5.9\nimport PackageDescription\n\n"
                f'let package = Package(\n    name: "{name}",\n'
                f'    products: [.library(name: "{name}", targets: ["{name}"])],\n'
                f'    targets: [.target(name: "{name}")]\n)\n'
            )
            return {f"{name}/{MANIFEST}": package, f"{name}/Sources/{name}/{name}.swift": source}
        home = os.path.relpath(os.path.dirname(os.path.normpath(file)) or ".", tree.module_root)
        written = text.encode("utf-8")
        at_list = listed.start_byte + 1  # past its `[`
        line = f'\n        .target(name: "{name}"),'.encode()
        added = (written[:at_list] + line + written[at_list:]).decode("utf-8")
        at = "" if home == "." else f"{home}/"
        return {f"{at}{MANIFEST}": added, f"{at}Sources/{name}/{name}.swift": source}


LANGUAGE = Swift(globals())
