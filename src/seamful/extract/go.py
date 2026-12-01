"""Reading Go with tree-sitter. A part is a package: a folder under the module root (the
folder of `go.mod`) that holds `.go` files beside its tests, named by its path
(`internal/tui`). The `package main` folders are the entry point. A part offers its
capitalised names; importing an `internal/` package from outside the tree of its parent is
a private reach."""

import re
from collections import Counter
from pathlib import Path

import tree_sitter_go
from tree_sitter import Node

from seamful.appmap import ROOT, AppMap, Site, Symbol, Unreadable
from seamful.extract import sitter, sql
from seamful.extract.contract import Reach, Span, Tree, Use
from seamful.extract.sitter import Import, inside
from seamful.extract.sitter import line as _line
from seamful.extract.sitter import nodes as _nodes
from seamful.extract.sitter import text as _text

SYNTAX = sitter.Syntax("go", tree_sitter_go.language(), ("block",))
SKIPPED = {"testdata", "vendor"}  # folders the go tool skips, beside those starting with . or _
FILE_WRITES = {"os": {"WriteFile", "Create", "CreateTemp", "OpenFile"}, "io/ioutil": {"WriteFile"}}
WRITE_FLAGS = re.compile(r"\bO_(WRONLY|RDWR|APPEND|CREATE|TRUNC)\b")
SQL_CALLS = {"Exec", "ExecContext", "Prepare", "PrepareContext"}
STRINGS = ("interpreted_string_literal", "raw_string_literal")
DIRECTIVE = re.compile(r"^//\w+:")  # `//go:generate`, `//nolint:…`: not a doc comment
FUNCTIONS = ("function_declaration", "method_declaration")
NAMES = ("identifier", "type_identifier", "field_identifier", "package_identifier")
# where a function or field shows the types whoever uses it meets
SHOWS = {kind: ("parameters", "result") for kind in FUNCTIONS} | {"field_declaration": ("type",)}


# ---------- files ----------


def _is_source(name: str) -> bool:
    return name.endswith(".go") and not name.endswith("_test.go")


def _skipped(name: str) -> bool:
    return name in SKIPPED or name.startswith("_")


def _walk(start: Path) -> list[Path]:
    """Every file under a folder, not in a folder the go tool skips, nor in another module."""
    found = sitter.walk(start, _skipped)
    others = [p.parent for p in found if p.name == "go.mod" and p.parent != start]
    return [p for p in found if not any(inside(p, other) for other in others)]


def source_files(start: Path) -> list[Path]:
    """The Go files at a path, tests apart."""
    if start.is_file():
        return [start] if _is_source(start.name) else []
    return [p for p in _walk(start) if _is_source(p.name)] if start.is_dir() else []


def children(folder: Path) -> list[tuple[str, str]]:
    """(part name, folder name) of each package directly under a folder."""
    return [
        (child.name, child.name)
        for child in sorted(folder.iterdir() if folder.is_dir() else ())
        if child.is_dir()
        and not child.name.startswith(".")
        and not _skipped(child.name)
        and any(_is_source(f.name) for f in child.iterdir() if f.is_file())
    ]


def settings(file: str, read) -> dict | None:
    """A `go.mod`: its `module`, its `go` version, and the modules it `require`s directly
    (not those marked `// indirect`)."""
    text = read(file) if file.endswith("go.mod") else None
    if text is None:
        return None
    found: dict = {"require": []}
    block = None
    for raw in text.splitlines():
        said = raw.split("//")[0].split()
        if not said:
            continue
        if block:
            if said[0] == ")":
                block = None
            elif block == "require" and "// indirect" not in raw:
                found["require"].append(said[0])
        elif said[0] in ("module", "go") and len(said) > 1:
            found[said[0]] = said[1].strip('"')
        elif said[:2] == ["require", "("]:
            block = "require"
        elif said[0] == "require" and len(said) > 1 and "// indirect" not in raw:
            found["require"].append(said[1])
        elif len(said) > 1 and said[1] == "(":
            block = said[0]
    return found


def _go_mod(folder: Path, top: Path) -> dict:
    """What the `go.mod` of the module a folder is in says; {} when there is none up to
    `top`."""
    for candidate in (folder, *folder.parents):
        path = candidate / "go.mod"
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            return settings("go.mod", lambda _, said=text: said) or {}
        if candidate == top:
            break
    return {}


def _standard(spec: str) -> bool:
    """Whether an import path is of the standard library: no dot in its first element."""
    return "." not in spec.split("/")[0]


# ---------- parsing ----------


def _parse(
    path: Path, relative: str, skipped: list[Unreadable] | None = None, part: str | None = None
) -> Node | None:
    return SYNTAX.parse(path, relative, skipped, part)


def _string(node: Node | None) -> str | None:
    """The text of a string literal; None for anything else."""
    if node is None or node.type not in STRINGS:
        return None
    return _text(node)[1:-1]


def _package(root: Node) -> str:
    clause = next((c for c in root.named_children if c.type == "package_clause"), None)
    name = clause.named_children[0] if clause is not None and clause.named_children else None
    return _text(name)


def _doc(node: Node, outer: Node | None = None) -> str:
    """The first sentence of the comment block directly above a declaration, or above the
    group it is in, as Go's doc comments summarise, not a directive such as `//go:generate`;
    else, for a spec of a group, the comment at the end of its line."""
    for above in (node, outer) if outer is not None else (node,):
        found = [c for c in sitter.comments_above(above) if not DIRECTIVE.match(_text(c))]
        said = sitter.first_sentence(found)
        if said:
            return said
    # a spec of a group, such as a const, may have its comment at the end of its line
    after = node.next_sibling if outer is not None else None
    if after is not None and after.type == "comment" and after.start_point[0] == node.end_point[0]:
        return sitter.first_line(_text(after))
    return ""


def _signature(node: Node) -> str:
    """A function's type parameters, parameters and results on one line, cut."""
    params = node.child_by_field_name("parameters")
    start = node.child_by_field_name("type_parameters") or params
    end = node.child_by_field_name("result") or params
    written = node.text[start.start_byte - node.start_byte : end.end_byte - node.start_byte]
    return sitter.one_line(written.decode("utf-8", "replace"))


def _exported(name: str) -> bool:
    return name[:1].isupper()


def _receiver(method: Node) -> str:
    """The name of the type a method is declared on."""
    receiver = method.child_by_field_name("receiver")
    types = [n for n in _nodes(receiver) if n.type == "type_identifier"] if receiver else []
    return _text(types[0]) if types else ""


def _specs(declaration: Node) -> list[Node]:
    """The specs of a `const`, `var` or `type` declaration, grouped or not."""
    found = []
    for child in declaration.named_children:
        if child.type.endswith("_spec_list"):
            found += [c for c in child.named_children if c.type.endswith("_spec")]
        elif child.type.endswith("_spec") or child.type == "type_alias":
            found.append(child)
    return found


def _selected(root: Node) -> dict[str, list[str]]:
    """What a file selects from each name: `pkg.Name` and the type `pkg.Name`, in order."""
    found: dict[str, list[str]] = {}
    for node in _nodes(root):
        if node.type == "selector_expression":
            operand, field = node.child_by_field_name("operand"), node.child_by_field_name("field")
        elif node.type == "qualified_type":
            operand, field = node.child_by_field_name("package"), node.child_by_field_name("name")
        else:
            continue
        if operand is not None and operand.type in ("identifier", "package_identifier"):
            names = found.setdefault(_text(operand), [])
            if _text(field) not in names:
                names.append(_text(field))
    return found


def _names_in(node: Node) -> Counter[str]:
    """How often a file, or a definition, mentions each name, its imports apart."""
    found: Counter[str] = Counter()
    for inner in _nodes(node, ("import_declaration",)):
        if inner.type in NAMES:
            found[_text(inner)] += 1
    return found


# ---------- parts ----------


class _Parts(sitter.Parts):
    """The packages under the module root, by path; the `package main` folders, with all
    their files, are the entry point."""

    def __init__(self, tree: Tree):
        super().__init__(tree, source_files)
        self.module = _go_mod(self.dir, self.dir).get("module", "")
        self.packages: dict[Path, str] = {}  # folder -> the name its package clause gives
        self.mains: list[tuple[Path, list[Path]]] = []
        tests = [tree.root / d for d in tree.test_dirs]
        by_folder: dict[Path, list[Path]] = {}
        for path in source_files(self.dir):
            if not any(inside(path, t) for t in tests):
                by_folder.setdefault(path.parent, []).append(path)
        for folder, files in sorted(by_folder.items()):
            roots = [_parse(f, f.relative_to(self.root).as_posix()) for f in files]
            self.packages[folder] = next((_package(r) for r in roots if r is not None), "")
            if self.packages[folder] == "main":
                self.mains.append((folder, files))
            else:
                self.add(self.name_of(folder), folder, files)
        if self.mains:
            home = self.mains[0][0] if len(self.mains) == 1 else self.dir
            self.modules[ROOT] = (home, [f for _, files in self.mains for f in files])
        self.place()
        self.homes = {home: name for name, (home, _) in self.modules.items() if name != ROOT}

    def name_of(self, folder: Path) -> str:
        """A package's part name: its path from the module root; the last element of the
        module path for the package at the module root."""
        relative = folder.relative_to(self.dir).as_posix()
        return relative if relative != "." else self.module.rpartition("/")[2] or folder.name

    def command(self, folder: Path) -> str:
        """The command a `package main` folder builds: named by its folder."""
        return self.name_of(folder) if folder == self.dir else folder.name

    def import_path(self, folder: Path) -> str:
        """The import path of a folder; "" outside the module root."""
        try:
            relative = folder.relative_to(self.dir).as_posix()
        except ValueError:
            return ""
        return self.module if relative == "." else f"{self.module}/{relative}"

    def tests(self) -> list[Path]:
        """The `_test.go` files under the module root, and the Go files under a tests folder
        of the layout."""
        found = {p for p in _walk(self.dir) if p.name.endswith("_test.go")}
        for folder in self.tree.test_dirs:
            found |= {p for p in _walk(self.root / folder) if p.suffix == ".go"}
        return sorted(found)


# ---------- the reader ----------


class _Reader(sitter.Reader):
    def __init__(self, tree: Tree):
        super().__init__(tree)
        self.parts = _Parts(tree)

    def parse(self, path: Path) -> Node | None:
        return _parse(path, self.relative(path))

    def tests(self) -> list[Path]:
        return self.parts.tests()

    def folder_of(self, spec: str) -> Path | None:
        """The folder an import path of the module names; None for any other."""
        module = self.parts.module
        if not module or not (spec == module or spec.startswith(module + "/")):
            return None
        rest = spec[len(module) :].strip("/")
        return self.parts.dir.joinpath(*rest.split("/")) if rest else self.parts.dir

    def targets(self, file: Path, root: Node) -> list[tuple[Import, Path | None, str | None]]:
        """Each import spec, with the names the file selects through it: those it uses as
        `pkg.Name`, by its alias or the name of the package; `*` for a dot import."""
        selected = _selected(root)
        found = []
        for spec in (n for n in _nodes(root) if n.type == "import_spec"):
            path = _string(spec.child_by_field_name("path")) or ""
            folder = self.folder_of(path)
            alias = _text(spec.child_by_field_name("name"))
            alias = alias or self.parts.packages.get(folder) or _last_element(path)
            names = ("*",) if alias == "." else tuple(selected.get(alias, ()))
            target = self.parts.homes.get(folder) if folder is not None else None
            found.append((Import(path, _line(spec), names), folder, target))
        return found

    def reach(self, owner: str | None, file: Path, said: Import, path, target) -> bool:
        """Importing an `internal/` package from outside the tree of its parent."""
        return target is not None and _private(said.spec, self.parts.import_path(file.parent))

    def tests_importing(self) -> dict[str, list[str]]:
        """Part -> the tests that import it, and those in its own folder."""
        found = super().tests_importing()
        for path in self.tests():
            part = self.parts.homes.get(path.parent)
            if part and self.relative(path) not in found.get(part, []):
                found.setdefault(part, []).append(self.relative(path))
        return {part: sorted(files) for part, files in sorted(found.items())}


def _last_element(spec: str) -> str:
    """The name a package is likely to have from its path: its last element, a major version
    (`/v2`) and a `go-` start apart."""
    pieces = [p for p in spec.split("/") if not re.fullmatch(r"v\d+", p)] or [spec]
    return re.split(r"[.-]", pieces[-1].removeprefix("go-"))[0]


def _private(spec: str, importer: str) -> bool:
    """Whether importing `spec` from the package at `importer` breaks the rule of `internal`:
    only the tree of the folder above it may import it."""
    pieces = spec.split("/")
    if "internal" not in pieces:
        return False
    parent = "/".join(pieces[: len(pieces) - 1 - pieces[::-1].index("internal")])
    return not (importer == parent or importer.startswith(parent + "/"))


# ---------- what a part exports ----------


def _symbols(roots: dict[str, Node]) -> list[Symbol]:
    """The capitalised top-level functions, types with their exported fields and methods,
    consts and vars of a package."""
    found = []
    for file, root in roots.items():
        for top in root.named_children:
            if top.type == "function_declaration":
                name = _text(top.child_by_field_name("name"))
                if _exported(name):
                    sig = _signature(top)
                    found.append(Symbol(name, "function", sig, _doc(top), False, file, _line(top)))
            elif top.type == "method_declaration":
                name, owner = _text(top.child_by_field_name("name")), _receiver(top)
                if _exported(name) and _exported(owner):
                    found.append(
                        Symbol(
                            f"{owner}.{name}",
                            "method",
                            _signature(top),
                            _doc(top),
                            False,
                            file,
                            _line(top),
                        )
                    )
            elif top.type == "type_declaration":
                found += _types(top, file)
            elif top.type in ("const_declaration", "var_declaration"):
                for spec in _specs(top):
                    typed = spec.child_by_field_name("type")
                    signature = f" {_text(typed)}" if typed is not None else ""
                    doc = _doc(spec, top)
                    for name in spec.children_by_field_name("name"):
                        if _exported(_text(name)):
                            found.append(
                                Symbol(
                                    _text(name), "value", signature, doc, False, file, _line(name)
                                )
                            )
    return found


def _types(declaration: Node, file: str) -> list[Symbol]:
    """The exported types of a declaration; a struct as a class, with its exported fields."""
    found = []
    for spec in _specs(declaration):
        name = _text(spec.child_by_field_name("name"))
        kind = spec.child_by_field_name("type")
        if not _exported(name):
            continue
        struct = kind is not None and kind.type == "struct_type"
        doc = _doc(spec, declaration)
        found.append(Symbol(name, "class" if struct else "type", "", doc, False, file, _line(spec)))
        for field in _nodes(kind) if struct else ():
            if field.type != "field_declaration":
                continue
            typed = f" {_text(field.child_by_field_name('type'))}"
            for named in field.children_by_field_name("name"):
                if _exported(_text(named)):
                    found.append(
                        Symbol(
                            f"{name}.{_text(named)}", "field", typed, "", False, file, _line(named)
                        )
                    )
    return found


def _part_doc(roots: dict[str, Node]) -> str:
    """The first line of the package's doc comment, from `doc.go` when it has one."""
    for file in sorted(roots, key=lambda f: (not f.endswith("/doc.go"), f)):
        clause = next((c for c in roots[file].named_children if c.type == "package_clause"), None)
        said = _doc(clause) if clause is not None else ""
        if said:
            return said
    return ""


# ---------- writes ----------


def _writes(root: Node) -> list[tuple[int, str]]:
    """(line, table) for each line that plainly writes a file or a database: `os.WriteFile`,
    `os.Create`, `os.CreateTemp`, `os.OpenFile` with a flag that writes, `ioutil.WriteFile`;
    `Exec`, `ExecContext`, `Prepare` and `PrepareContext` given a statement that changes what
    is stored, as a literal or a name the file's top level gives one. The table each
    statement names, or ""."""
    imported = {}  # the name a file calls a package by -> its import path
    named = {}  # the strings the file's top level names
    for node in root.named_children:
        if node.type == "import_declaration":
            for spec in (n for n in _nodes(node) if n.type == "import_spec"):
                path = _string(spec.child_by_field_name("path")) or ""
                alias = _text(spec.child_by_field_name("name")) or _last_element(path)
                imported[alias] = path
        elif node.type in ("const_declaration", "var_declaration"):
            for spec in _specs(node):
                values = spec.child_by_field_name("value")
                for name, value in zip(
                    spec.children_by_field_name("name"),
                    values.named_children if values is not None else (),
                    strict=False,
                ):
                    if _string(value) is not None:
                        named[_text(name)] = _string(value)
    found = []
    for call in (n for n in _nodes(root) if n.type == "call_expression"):
        called = call.child_by_field_name("function")
        if called is None or called.type != "selector_expression":
            continue
        operand = _text(called.child_by_field_name("operand"))
        method = _text(called.child_by_field_name("field"))
        args = call.child_by_field_name("arguments")
        given = args.named_children if args is not None else []
        if method in FILE_WRITES.get(imported.get(operand, ""), ()):
            flags = _text(given[1]) if method == "OpenFile" and len(given) > 1 else ""
            if method != "OpenFile" or WRITE_FLAGS.search(flags):
                found.append((_line(call), ""))
        elif method in SQL_CALLS:
            said = next(
                (
                    _string(a) if a.type in STRINGS else named.get(_text(a))
                    for a in given
                    if a.type in STRINGS or _text(a) in named
                ),
                "",
            )
            found += sql.written(_line(call), said or "")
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
            functions += sum(1 for top in root.named_children if top.type in FUNCTIONS)
            writes += [(relative, *write) for write in _writes(root)]
            for said, _, target in reader.targets(path, root):
                if target is not None and target != name:
                    where.append(Site(target, relative, said.line, False, said.names))
        symbols = [] if run or name == ROOT else _symbols(roots)
        files = tuple(reader.relative(f) for f in files) if name == ROOT else ()
        doc = _part_doc(roots)
        result.append(
            sitter.module(
                name, reader.relative(home), symbols, where, functions, run, writes, doc, files
            )
        )
    return sitter.app_map(result, skipped)


def export_uses(tree: Tree, app_map: AppMap) -> dict[tuple[str, str], Use]:
    """(part, name) -> who mentions it, for each exported function and struct of a package.
    Another package mentions a name when it selects it through an import of the package; a
    test in the package's own folder mentions what it names, as the package itself does
    beyond the definition of the name."""
    reader = _Reader(tree)
    parts = reader.parts
    by_parts = {name: set() for name in parts.names}
    by_tests = {name: set() for name in parts.names}
    files = [(owner, path) for owner, path in parts.files()] + [(None, p) for p in reader.tests()]
    for owner, path in files:
        root = reader.parse(path)
        if root is None:
            continue
        for said, _, target in reader.targets(path, root):
            if target in parts.names and target != owner:
                (by_tests if owner is None else by_parts)[target] |= set(said.names)
        own = parts.homes.get(path.parent)
        if owner is None and own and _package(root) == parts.packages.get(path.parent):
            by_tests[own] |= set(_names_in(root))
    found = {}
    for module in app_map.modules:
        if module.name not in parts.names or module.run:
            continue
        roots = {f: r for f in parts.modules[module.name][1] if (r := reader.parse(f))}
        mentioned: Counter[str] = Counter()
        for root in roots.values():
            mentioned += _names_in(root)
            # a method names its type where it is declared: that is no use of the type
            mentioned -= Counter(
                _receiver(top) for top in root.named_children if top.type == "method_declaration"
            )
        trees = {reader.relative(path): root for path, root in roots.items()}
        signed = sitter.in_signatures(module, trees, SHOWS)
        for symbol in module.symbols:
            if symbol.kind not in ("function", "class"):
                continue
            defined = _definition(roots.get(reader.root / symbol.file), symbol.line)
            within = _names_in(defined)[symbol.name] if defined is not None else 0
            found[(module.name, symbol.name)] = Use(
                symbol.name in by_parts[module.name],
                mentioned[symbol.name] > within,
                symbol.name in by_tests[module.name],
                symbol.kind == "class" and symbol.name in signed,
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
    """Where a file imports an `internal/` package of the module from outside the tree of
    its parent; the compiler refuses that, so it shows only in code that does not build."""
    return _Reader(tree).private_reaches()


def imported_packages(root: Path, files: list[Path]) -> set[str]:
    """The modules these files import from, as `go.mod` requires them: an import path is
    matched to the longest module it is in; not the standard library, nor the module's own
    packages."""
    found = set()
    for path in files:
        mod = _go_mod(path.parent, root)
        module, required = mod.get("module", ""), mod.get("require", [])
        tree = _parse(path, path.relative_to(root).as_posix())
        for spec in (n for n in _nodes(tree) if n.type == "import_spec") if tree else ():
            said = _string(spec.child_by_field_name("path")) or ""
            if not said or _standard(said) or module and (said + "/").startswith(module + "/"):
                continue
            within = [r for r in required if said == r or said.startswith(r + "/")]
            found.add(max(within, key=len) if within else said)
    return found


# ---------- entries ----------


def _registered(root: Node) -> list[tuple[str, Node, str]]:
    """(name, the function, how) for each function handed over to be called from outside:
    one given in a field of a value whose type is another package's (`&cobra.Command{RunE:
    …}`), anywhere in the file; and one passed to a method call (`http.HandleFunc("/x", h)`)
    at the top level, in `init` or in `main`. The function is a literal written there, or
    a top-level function of the file named there."""
    functions = {
        _text(top.child_by_field_name("name")): top
        for top in root.named_children
        if top.type == "function_declaration"
    }

    def handler(value: Node) -> tuple[Node, str | None] | None:
        value = value.named_children[0] if value.type == "literal_element" else value
        if value.type == "func_literal":
            return value, None
        if value.type == "identifier" and _text(value) in functions:
            return functions[_text(value)], _text(value)
        return None

    found = []
    for literal in (n for n in _nodes(root) if n.type == "composite_literal"):
        kind, body = literal.child_by_field_name("type"), literal.child_by_field_name("body")
        if kind is None or kind.type != "qualified_type" or body is None:
            continue
        keyed = [e for e in body.named_children if e.type == "keyed_element"]
        values = [e.named_children[-1].named_children for e in keyed]
        said = next((_string(v[0]) for v in values if v and _string(v[0]) is not None), None)
        for element in keyed:
            key, value = element.named_children[0], element.named_children[1]
            if key.named_children and key.named_children[0].type == "identifier":
                got = handler(value)
                if got is not None:
                    how = f"{_text(kind)}{{{_text(key)}: {got[1] or '…'}}}"
                    found.append((said or _within(literal) or _text(key), got[0], how))
    starts = [
        top
        for top in root.named_children
        if top.type == "var_declaration"
        or top.type == "function_declaration"
        and _text(top.child_by_field_name("name")) in ("init", "main")
    ]
    for start in starts:
        for call in (n for n in _nodes(start, ("func_literal",)) if n.type == "call_expression"):
            called = call.child_by_field_name("function")
            if called is None or called.type != "selector_expression":
                continue
            args = call.child_by_field_name("arguments")
            given = args.named_children if args is not None else []
            said = next((_string(a) for a in given if a.type in STRINGS), None)
            for arg in given:
                got = handler(arg)
                if got is not None:
                    how = sitter.registration(_text(called), said, got[1])
                    found.append((said or got[1] or _text(called), got[0], how))
    return found


def _name(node: Node) -> str:
    return _text(node.child_by_field_name("name"))


def _within(node: Node) -> str:
    """The name of the top-level function a node is in; "" outside one."""
    while node.parent is not None and node.parent.type != "source_file":
        node = node.parent
    return _text(node.child_by_field_name("name")) if node.type in FUNCTIONS else ""


def entries(root: Path, manifest, pointers: list) -> list[dict]:
    """{part, name, file, line, how, uses, no_use} for each `func main` of a `package main`,
    as the command its folder names, and each function handed over to be called from
    outside (`_registered`). A function with no `seam: use` pointer within it has `no_use`.
    Not seen: methods a library calls through an interface it is given."""
    from seamful.extract import tree_of

    tree = tree_of(root, manifest)
    if tree is None:
        return []
    reader = _Reader(tree)

    def found():
        for folder, files in reader.parts.mains:
            for path in files:
                parsed = reader.parse(path)
                for top in parsed.named_children if parsed else ():
                    if top.type == "function_declaration" and _name(top) == "main":
                        how = f"the {reader.parts.command(folder)} command"
                        yield ROOT, "main", reader.relative(path), top, how
        for part, path in reader.parts.files():
            parsed = reader.parse(path)
            for name, node, how in _registered(parsed) if parsed else ():
                yield part, name, reader.relative(path), node, how

    return sitter.entries(found(), pointers)


def started(root: Path, layout: dict, app_map: AppMap) -> dict[str, list[str]]:
    """The entry point -> `the <name> command` for each `package main` folder."""
    parts = _Parts(Tree(root, layout))
    commands = [f"the {parts.command(folder)} command" for folder, _ in parts.mains]
    return {ROOT: commands} if commands else {}


def definitions(path: Path) -> list[Span]:
    return SYNTAX.definitions(path, (*FUNCTIONS, "func_literal", "type_spec"))


class Go(sitter.Language):
    """The Go language: a part is a package; it offers its capitalised names; an `internal/`
    package is private to the tree of its parent."""

    name = "go"
    title = "Go"
    described_by = "doc comment"
    suffixes = (".go",)
    test_marker = "`func Test`"

    def is_source(self, path: str) -> bool:
        return _is_source(path)

    def use_test(self, folder: str, use: str) -> str:
        """A use case crosses packages, so its test is a package of its own under the
        folder for them, which `go test ./...` runs: `tests/uses/add_item_test.go`."""
        return f"{folder.rstrip('/')}/{use.replace('-', '_')}_test.go"

    def holds_test(self, text: str) -> bool:
        return bool(re.search(r"^func Test\w*\(", text, re.M))

    def new_part(self, tree: Tree, name: str, purpose: str) -> dict[str, str]:
        package = re.sub(r"\W", "", name.rpartition("/")[2].lower()) or "part"
        return {f"{name}/doc.go": f"// Package {package}: {purpose}\npackage {package}\n"}


LANGUAGE = Go(globals())
