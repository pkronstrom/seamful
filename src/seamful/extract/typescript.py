"""Reading TypeScript with tree-sitter. A part is a file or folder directly under the module
root (`src` by default); a folder's `index.ts`, or the source file its `package.json` names,
is its face. A part offers what its face exports. Importing a file inside another part's
folder past its face is a private reach."""

import json
import os
import re
from collections import Counter
from pathlib import Path

import tree_sitter_typescript
from tree_sitter import Node

from seamful.appmap import ROOT, AppMap, Module, Site, Symbol, Unreadable
from seamful.extract import sitter, sql
from seamful.extract.contract import Reach, Span, Tree, Use
from seamful.extract.sitter import Import as _Import
from seamful.extract.sitter import inside as _in
from seamful.extract.sitter import line as _line
from seamful.extract.sitter import nodes as _nodes
from seamful.extract.sitter import text as _text

SUFFIXES = (".ts", ".tsx", ".mts", ".cts")
DECLARATIONS = (".d.ts", ".d.mts", ".d.cts")
TEST = re.compile(r"\.(test|spec)\.[cm]?tsx?$")
TESTS_FOLDER = "__tests__"
SKIPPED = {"node_modules"}  # folders that hold no code of the app, beside those starting with .
FACES = tuple(f"index{suffix}" for suffix in SUFFIXES)
COMPILED = {".js": ".ts", ".jsx": ".tsx", ".mjs": ".mts", ".cjs": ".cts"}
FILE_WRITES = {"writeFile", "writeFileSync", "appendFile", "appendFileSync", "createWriteStream"}
FS = {"fs", "node:fs", "fs/promises", "node:fs/promises"}
SQL_CALLS = {"run", "exec", "prepare", "query"}
_SYNTAX = {
    "ts": sitter.Syntax(
        "typescript",
        tree_sitter_typescript.language_typescript(),
        ("statement_block",),
        ("internal_module", "module"),
    ),
    "tsx": sitter.Syntax(
        "tsx",
        tree_sitter_typescript.language_tsx(),
        ("statement_block",),
        ("internal_module", "module"),
    ),
}


# ---------- files ----------


def _is_source(path: Path) -> bool:
    return path.name.endswith(SUFFIXES) and not path.name.endswith(DECLARATIONS)


def _is_test_name(path: str) -> bool:
    return bool(TEST.search(path)) or TESTS_FOLDER in path.split("/")


def _walk(start: Path) -> list[Path]:
    return sitter.walk(start, SKIPPED.__contains__)


def source_files(start: Path) -> list[Path]:
    """The TypeScript files at a path, declaration files and tests apart."""
    if start.is_file():
        return [start] if _is_source(start) and not _is_test_name(start.as_posix()) else []
    if not start.is_dir():
        return []
    return [p for p in _walk(start) if _is_source(p) and not _is_test_name(p.as_posix())]


def _stem(name: str) -> str:
    return next((name[: -len(s)] for s in SUFFIXES if name.endswith(s)), name)


def children(folder: Path) -> list[tuple[str, str]]:
    """(part name, file or folder name) of what directly under a folder can be a part: each
    folder that holds source, and each source file but its face and its tests."""
    found = []
    for child in sorted(folder.iterdir()) if folder.is_dir() else ():
        if child.name.startswith(".") or child.name in SKIPPED or child.name == TESTS_FOLDER:
            continue
        if child.is_dir() and source_files(child):
            found.append((child.name, child.name))
        elif child.is_file() and source_files(child) and child.name not in FACES:
            found.append((_stem(child.name), child.name))
    return found


# ---------- parsing ----------


def _parse(
    path: Path, relative: str, skipped: list[Unreadable] | None = None, part: str | None = None
) -> Node | None:
    """The file's tree; None for a file that is not valid TypeScript, noted in `skipped`."""
    return _SYNTAX["tsx" if path.suffix == ".tsx" else "ts"].parse(path, relative, skipped, part)


def _string(node: Node | None) -> str | None:
    """The text of a string literal; None for anything else."""
    if node is None or node.type != "string":
        return None
    return "".join(_text(c) for c in node.named_children if c.type == "string_fragment")


def _start(node: Node | None) -> tuple[str, bool] | None:
    """What a string argument says at its start, and whether it is built: a literal, the
    literal start of a template string, or of a `+`; None for anything else."""
    if node is None:
        return None
    if node.type == "string":
        return _string(node) or "", False
    if node.type == "template_string":
        text = _text(node)[1:-1]
        built = "${" in text
        return text.split("${")[0], built
    if node.type == "binary_expression" and _text(node.child_by_field_name("operator")) == "+":
        left = _start(node.child_by_field_name("left"))
        return (left[0], True) if left else None
    return None


def _lenient_json(text: str):
    """JSON with the comments and trailing commas a `tsconfig.json` may hold."""
    out, i, quoted = [], 0, False
    while i < len(text):
        c = text[i]
        if quoted:
            out.append(c)
            if c == "\\":
                out.append(text[i + 1 : i + 2])
                i += 1
            elif c == '"':
                quoted = False
        elif c == '"':
            quoted = True
            out.append(c)
        elif text.startswith("//", i):
            i = text.find("\n", i)
            i = len(text) if i < 0 else i
            continue
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = len(text) if end < 0 else end + 2
            continue
        else:
            out.append(c)
        i += 1
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", "".join(out)))


def _read_json(path: Path) -> dict:
    try:
        found = _lenient_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def _compiler_options(folder: Path, seen: set | None = None, file: str = "tsconfig.json"):
    """The `compilerOptions` of the `tsconfig.json` in a folder (or another config file in
    it), with what it extends beneath them, and the folder each relative option is from."""
    seen = set() if seen is None else seen
    path = folder / file
    if path in seen or not path.is_file():
        return {}, folder
    seen.add(path)
    config = _read_json(path)
    options = {}
    extends = config.get("extends")
    if isinstance(extends, str) and extends.startswith("."):
        base = (folder / extends).resolve()
        base = base if base.suffix == ".json" else base.with_name(base.name + ".json")
        options, _ = _compiler_options(base.parent, seen, base.name)
    own = config.get("compilerOptions")
    return options | (own if isinstance(own, dict) else {}), folder


def _package_name(spec: str) -> str:
    """The package a bare specifier names: `@scope/name` or `name`."""
    pieces = spec.split("/")
    return "/".join(pieces[:2]) if spec.startswith("@") else pieces[0]


class _Resolver:
    """Turns a specifier into the file or folder of the project it names: a relative path, a
    `paths` or `baseUrl` alias of the root `tsconfig.json`, or a package of the project's
    own (a workspace). None for a package from elsewhere."""

    def __init__(self, root: Path):
        self.root = root
        options, _ = _compiler_options(root)
        base = options.get("baseUrl")
        self.base = (root / base) if isinstance(base, str) else None
        paths = options.get("paths") if isinstance(options.get("paths"), dict) else {}
        self.paths = [
            (pattern, [t for t in targets if isinstance(t, str)])
            for pattern, targets in paths.items()
            if isinstance(targets, list)
        ]
        self.packages: dict[str, Path] = {}  # the project's own packages, by name
        for path in _walk(root):
            if path.name == "package.json" and path.parent != root:
                name = _read_json(path).get("name")
                if isinstance(name, str):
                    self.packages.setdefault(name, path.parent)

    def aliased(self, spec: str) -> bool:
        return any(self._match(pattern, spec) is not None for pattern, _ in self.paths)

    @staticmethod
    def _match(pattern: str, spec: str) -> str | None:
        if "*" not in pattern:
            return "" if pattern == spec else None
        before, _, after = pattern.partition("*")
        if spec.startswith(before) and spec.endswith(after) and len(spec) >= len(pattern) - 1:
            return spec[len(before) : len(spec) - len(after)]
        return None

    def resolve(self, spec: str, file: Path) -> Path | None:
        if spec.startswith((".", "/")):
            return self._file(file.parent / spec)
        for pattern, targets in self.paths:
            star = self._match(pattern, spec)
            if star is None:
                continue
            for target in targets:
                found = self._file((self.base or self.root) / target.replace("*", star))
                if found:
                    return found
        if self.base is not None and (found := self._file(self.base / spec)):
            return found
        name = _package_name(spec)
        if name in self.packages:
            folder = self.packages[name]
            rest = spec[len(name) :].lstrip("/")
            return self._file(folder / rest) if rest else folder
        return None

    def _file(self, base: Path) -> Path | None:
        base = Path(os.path.normpath(base))
        if base.is_file():
            return base if _is_source(base) else None
        compiled = next((s for s in COMPILED if base.name.endswith(s)), None)
        if compiled:
            swapped = base.with_name(base.name[: -len(compiled)] + COMPILED[compiled])
            if swapped.is_file():
                return swapped
        for suffix in SUFFIXES:
            candidate = base.with_name(base.name + suffix)
            if candidate.is_file():
                return candidate
        return base if base.is_dir() else None


def _to_source(folder: Path, relative: str) -> Path | None:
    """The source file a path in a `package.json` names: built output under `outDir` is
    read as the file under `rootDir` it is built from."""
    options, home = _compiler_options(folder)
    path = Path(os.path.normpath(folder / relative))
    out, src = options.get("outDir"), options.get("rootDir")
    if isinstance(out, str) and isinstance(src, str):
        built = Path(os.path.normpath(home / out))
        if path == built or built in path.parents:
            path = Path(os.path.normpath(home / src)) / path.relative_to(built)
    name = path.name
    for ending in DECLARATIONS:
        if name.endswith(ending):
            name = name[: -len(ending)] + ".ts"
    for compiled, ts in COMPILED.items():
        if name.endswith(compiled):
            name = name[: -len(compiled)] + ts
    path = path.with_name(name)
    if path.is_file() and _is_source(path):
        return path
    return next((path.with_suffix(s) for s in SUFFIXES if path.with_suffix(s).is_file()), None)


def _package_files(folder: Path) -> list[tuple[str, Path]]:
    """(the key, the source file) for each file a `package.json` in the folder points at:
    its `bin` (the command's name as key), then `main`, `module`, `types` and `exports`."""
    path = folder / "package.json"
    if not path.is_file():
        return []
    data = _read_json(path)
    found: list[tuple[str, str]] = []
    bin_ = data.get("bin")
    name = data.get("name") if isinstance(data.get("name"), str) else folder.name
    if isinstance(bin_, str):
        found.append((f"bin:{name.rpartition('/')[2]}", bin_))
    elif isinstance(bin_, dict):
        found += [(f"bin:{k}", v) for k, v in bin_.items() if isinstance(v, str)]
    found += [
        (key, data[key]) for key in ("main", "module", "types") if isinstance(data.get(key), str)
    ]

    def leaves(value) -> list[str]:
        if isinstance(value, str):
            return [value]
        if isinstance(value, dict):
            return [leaf for inner in value.values() for leaf in leaves(inner)]
        return []

    found += [("exports", leaf) for leaf in leaves(data.get("exports"))]
    resolved = []
    for key, relative in found:
        source = _to_source(folder, relative)
        if source is not None:
            resolved.append((key, source))
    return resolved


# ---------- parts ----------


class _Parts(sitter.Parts):
    """Where the parts are: each file and folder under the module root, the module root's
    own face as the entry point, and the parts the bones place; with the face of each."""

    def __init__(self, tree: Tree):
        super().__init__(tree, source_files)
        if self.dir.is_dir():
            # the module root's own face is the entry point, as `__init__.py` is in Python
            face = next((self.dir / n for n in FACES if (self.dir / n).is_file()), None)
            if face is not None:
                self.modules[ROOT] = (face, [face])
            tests = [tree.root / d for d in tree.test_dirs]
            for name, file in children(self.dir):
                if self.dir / file not in tests:
                    self.add(name, self.dir / file)
            for name in sorted(tree.nested):
                folder = self.dir / name
                files = [folder.with_name(folder.name + s) for s in SUFFIXES]
                found = folder if folder.is_dir() else next((f for f in files if f.is_file()), None)
                if found is not None:
                    self.add(name, found)
            self.place()
        else:
            self.names, self.owners = set(), {}
        self.faces = {name: self._face(path) for name, (path, _) in self.modules.items()}

    @staticmethod
    def _face(path: Path) -> Path | None:
        """The file that is a part's face: the file itself, a folder's `index.ts`, or the
        source file its `package.json` points at."""
        if path.is_file():
            return path
        face = next((path / n for n in FACES if (path / n).is_file()), None)
        if face is None:
            packaged = [file for key, file in _package_files(path) if not key.startswith("bin:")]
            face = packaged[0] if packaged else None
        return face

    def tests(self) -> list[Path]:
        """The test files: those named as tests among the source, and every source file
        under a tests folder of the layout."""
        found = set()
        starts = [self.dir, *(home for home, _ in self.outside.values())]
        for start in starts:
            if start.is_dir():
                found |= {p for p in _walk(start) if _is_source(p) and _is_test_name(p.as_posix())}
        for folder in self.tree.test_dirs:
            start = self.root / folder
            if start.is_dir():
                found |= {p for p in _walk(start) if _is_source(p)}
        return sorted(found)


# ---------- what a file imports ----------


def _imports(root: Node) -> list[_Import]:
    """Every import of a file: `import … from`, `import "…"`, `export … from`, `import
    type`, `import("…")` and `require("…")`. A dynamic import of a string that is built is
    a load by name, of what its literal start names."""
    found = []
    for node in _nodes(root):
        if node.type in ("import_statement", "export_statement"):
            spec = _string(node.child_by_field_name("source"))
            if spec is None:
                continue
            found.append(_Import(spec, _line(node), _taken(node)))
        elif node.type == "call_expression":
            called = node.child_by_field_name("function")
            args = node.child_by_field_name("arguments")
            first = args.named_children[0] if args is not None and args.named_children else None
            if called is None or first is None:
                continue
            if called.type == "import" or (
                called.type == "identifier" and _text(called) == "require"
            ):
                said = _start(first)
                if said is None:
                    continue
                text, built = said
                found.append(_Import(text, _line(node), (text,) if built else (), built))
    return found


def _taken(node: Node) -> tuple[str, ...]:
    """The names an import or re-export takes, as the other file has them: `default` for a
    default import, `*` for all of them."""
    names = []
    for inner in _nodes(node):
        if inner.type == "import_clause":
            first = inner.named_children[0] if inner.named_children else None
            if first is not None and first.type == "identifier":
                names.append("default")
        elif inner.type in ("import_specifier", "export_specifier"):
            names.append(_text(inner.child_by_field_name("name")))
        elif inner.type in ("namespace_import", "namespace_export"):
            names.append("*")
    if node.type == "export_statement" and not names:
        names.append("*")
    return tuple(names)


# ---------- what a file exports ----------

FUNCTIONS = ("function_declaration", "generator_function_declaration")
CLASSES = ("class_declaration", "abstract_class_declaration")
TYPES = ("interface_declaration", "type_alias_declaration", "enum_declaration")
VARIABLES = ("lexical_declaration", "variable_declaration")
VALUES = ("arrow_function", "function_expression", "function")


def _declared(node: Node) -> list[tuple[str, Node]]:
    """(name, the node that defines it) for each name a declaration statement binds."""
    if node.type == "ambient_declaration":
        return [found for inner in node.named_children for found in _declared(inner)]
    if node.type in FUNCTIONS + CLASSES + TYPES:
        name = node.child_by_field_name("name")
        return [(_text(name), node)] if name is not None else []
    if node.type in VARIABLES:
        return [
            (_text(d.child_by_field_name("name")), d)
            for d in node.named_children
            if d.type == "variable_declarator"
            and d.child_by_field_name("name") is not None
            and d.child_by_field_name("name").type == "identifier"
        ]
    return []


def _doc(statement: Node) -> str:
    """The first line of the comment that describes a statement: the `/** */` block just
    above it, or else the `//` lines just above it."""
    above = [_text(c) for c in sitter.comments_above(statement)]
    if above and above[-1].startswith("/**"):
        return sitter.first_line(above[-1])
    lines = []
    for said in reversed(above):
        if not said.startswith("//"):
            break
        lines.insert(0, said)
    return sitter.first_line("\n".join(lines))


def _file_doc(root: Node) -> str:
    """The first line of a `/** */` comment that opens the file, unless it describes the
    declaration on the line after it."""
    first = root.children[0] if root.children else None
    if first is None or first.type != "comment":
        return ""
    after = first.next_sibling
    declares = after is not None and (
        after.type == "export_statement"
        and after.child_by_field_name("source") is None
        or after.type in FUNCTIONS + CLASSES + TYPES + VARIABLES
    )
    if declares and after.start_point[0] <= first.end_point[0] + 1:
        return ""
    said = _text(first)
    return sitter.first_line(said) if said.startswith("/**") else ""


def _signature(function: Node) -> str:
    """A function's parameters and what it returns, on one line and cut: `(a: number): T`."""
    params = function.child_by_field_name("parameters")
    if params is None:
        single = function.child_by_field_name("parameter")
        text = f"({_text(single)})" if single is not None else "()"
    else:
        start = function.child_by_field_name("type_parameters") or params
        end = function.child_by_field_name("return_type") or params
        source = function.text
        text = source[start.start_byte - function.start_byte : end.end_byte - function.start_byte]
        text = text.decode("utf-8", "replace")
    text = sitter.one_line(text)
    is_async = any(child.type == "async" for child in function.children)
    return ("async " if is_async else "") + text


def _symbols(name: str, node: Node, statement: Node, file: str) -> list[Symbol]:
    """The symbols of one exported name: a function, a class with its public methods and
    typed fields, a type, or a value."""
    doc = _doc(statement)
    line = _line(node)
    if node.type in FUNCTIONS:
        return [Symbol(name, "function", _signature(node), doc, False, file, line)]
    if node.type in CLASSES:
        found = [Symbol(name, "class", "", doc, False, file, line)]
        body = node.child_by_field_name("body")
        for item in body.named_children if body is not None else ():
            key = item.child_by_field_name("name")
            hidden = any(
                c.type == "accessibility_modifier" and _text(c) in ("private", "protected")
                for c in item.children
            ) or _text(key).startswith("#")
            if key is None or hidden:
                continue
            if item.type == "method_definition" and _text(key) != "constructor":
                method = Symbol(
                    f"{name}.{_text(key)}",
                    "method",
                    _signature(item),
                    _doc(item),
                    False,
                    file,
                    _line(item),
                )
                found.append(method)
            elif item.type == "public_field_definition" and item.child_by_field_name("type"):
                typed = _text(item.child_by_field_name("type"))
                found.append(
                    Symbol(f"{name}.{_text(key)}", "field", typed, "", False, file, _line(item))
                )
        return found
    if node.type in TYPES:
        return [Symbol(name, "type", "", doc, False, file, line)]
    value = node.child_by_field_name("value") if node.type == "variable_declarator" else None
    if value is not None and value.type in VALUES:
        return [Symbol(name, "function", _signature(value), doc, False, file, line)]
    typed = node.child_by_field_name("type") if node.type == "variable_declarator" else None
    return [
        Symbol(name, "value", _text(typed) if typed is not None else "", doc, False, file, line)
    ]


class _Offers:
    """What the files of one part export, followed through the re-exports between them."""

    def __init__(self, trees: dict[Path, Node], resolver: _Resolver):
        self.trees, self.resolver = trees, resolver

    def offered(self, file: Path, seen: set | None = None) -> dict[str, tuple[Path, Node, Node]]:
        """Exported name -> (its file, the node that defines it, the statement around it)."""
        seen = set() if seen is None else seen
        if file in seen or file not in self.trees:
            return {}
        seen.add(file)
        root = self.trees[file]
        local = {}  # the names the file binds at its top level
        for statement in root.named_children:
            inner = (
                statement.child_by_field_name("declaration")
                if statement.type == "export_statement"
                else statement
            )
            for name, node in _declared(inner) if inner is not None else ():
                local[name] = (file, node, statement)
        found: dict[str, tuple[Path, Node, Node]] = {}
        for statement in root.named_children:
            if statement.type != "export_statement":
                continue
            source = _string(statement.child_by_field_name("source"))
            declaration = statement.child_by_field_name("declaration")
            default = any(c.type == "default" for c in statement.children)
            if declaration is not None:
                for name, node in _declared(declaration):
                    found["default" if default else name] = (file, node, statement)
                if default and not _declared(declaration):
                    found["default"] = (file, declaration, statement)
            elif default:
                value = statement.child_by_field_name("value") or statement.named_children[-1]
                found["default"] = (file, value, statement)
            elif source is not None:
                target = self.resolver.resolve(source, file)
                offered = self.offered(target, seen) if target in self.trees else {}
                clause = next(
                    (c for c in statement.named_children if c.type == "export_clause"), None
                )
                spaced = next(
                    (c for c in statement.named_children if c.type == "namespace_export"), None
                )
                if spaced is not None:
                    name = _text(spaced.named_children[-1])
                    found[name] = (file, statement, statement)
                elif clause is None:
                    found |= {k: v for k, v in offered.items() if k != "default"}
                else:
                    for spec in clause.named_children:
                        name = _text(spec.child_by_field_name("name"))
                        alias = _text(spec.child_by_field_name("alias")) or name
                        if name in offered:
                            found[alias] = offered[name]
            else:
                clause = next(
                    (c for c in statement.named_children if c.type == "export_clause"), None
                )
                for spec in clause.named_children if clause is not None else ():
                    name = _text(spec.child_by_field_name("name"))
                    alias = _text(spec.child_by_field_name("alias")) or name
                    if name in local:
                        found[alias] = local[name]
                    elif (bound := self._imported(root, file, name, seen)) is not None:
                        found[alias] = bound
        return found

    def _imported(self, root: Node, file: Path, name: str, seen: set):
        """Where a name the file imports from another file of the part is defined."""
        for statement in root.named_children:
            if statement.type != "import_statement":
                continue
            target = self.resolver.resolve(
                _string(statement.child_by_field_name("source")) or "", file
            )
            if target not in self.trees:
                continue
            for spec in _nodes(statement):
                if spec.type == "import_specifier":
                    bound = _text(spec.child_by_field_name("alias")) or _text(
                        spec.child_by_field_name("name")
                    )
                    if bound == name:
                        return self.offered(target, set(seen)).get(
                            _text(spec.child_by_field_name("name"))
                        )
        return None


# ---------- writes ----------


def _writes(root: Node) -> list[tuple[int, str]]:
    """(line, table) for each line that plainly writes a file or a database: a call of
    `writeFile`, `appendFile` (and their `Sync` forms) or `createWriteStream`, as a method or
    imported from `fs`; `.run`, `.exec`, `.prepare` and `.query` given a statement that
    changes what is stored, as a literal, the literal start of a template, or a name the
    file's top level gives one. The table each statement names, or ""."""
    from_fs = set()
    named: dict[str, Node] = {}
    for statement in root.named_children:
        if (
            statement.type == "import_statement"
            and _string(statement.child_by_field_name("source")) in FS
        ):
            from_fs |= {
                _text(s.child_by_field_name("alias")) or _text(s.child_by_field_name("name"))
                for s in _nodes(statement)
                if s.type == "import_specifier"
            }
        for name, node in _declared(statement) if statement.type in VARIABLES else ():
            if node.child_by_field_name("value") is not None:
                named[name] = node.child_by_field_name("value")
    found = []
    for node in _nodes(root):
        if node.type != "call_expression":
            continue
        called = node.child_by_field_name("function")
        args = node.child_by_field_name("arguments")
        method = called is not None and called.type == "member_expression"
        name = _text(called.child_by_field_name("property")) if method else _text(called)
        tables = [""]
        if name in FILE_WRITES:
            wrote = method or name in from_fs
        elif method and name in SQL_CALLS and args is not None and args.named_children:
            first = args.named_children[0]
            first = named.get(_text(first), first) if first.type == "identifier" else first
            said = _start(first)
            text = said[0] if said else ""
            wrote = sql.writes(text)
            tables = sql.tables(text) or tables
        else:
            wrote = False
        if wrote:
            found += [(_line(node), table) for table in dict.fromkeys(tables)]
    return found


# ---------- the map ----------


def _names_in(node: Node, imports: bool = True) -> Counter[str]:
    """How often a file, or a definition, mentions each name; without `imports`, not in an
    import, nor in an export that only offers names."""
    skip = () if imports else ("import_statement", "export_clause")
    found: Counter[str] = Counter()
    for inner in _nodes(node, skip):
        if inner.type in (
            "identifier",
            "type_identifier",
            "property_identifier",
            "shorthand_property_identifier",
            "shorthand_property_identifier_pattern",
        ):
            found[_text(inner)] += 1
    return found


def _functions(root: Node) -> int:
    """The functions at the top level, those bound to a name among them, and the methods of
    its classes, exported or not."""
    count = 0
    for statement in root.named_children:
        inner = (
            statement.child_by_field_name("declaration")
            if statement.type == "export_statement"
            else statement
        )
        for _, node in _declared(inner) if inner is not None else ():
            if node.type in FUNCTIONS:
                count += 1
            elif node.type in CLASSES:
                body = node.child_by_field_name("body")
                count += (
                    sum(1 for m in body.named_children if m.type == "method_definition")
                    if body
                    else 0
                )
            elif node.type == "variable_declarator":
                value = node.child_by_field_name("value")
                count += value is not None and value.type in VALUES
    return count


class _Reader(sitter.Reader):
    """One reading of the tree: its parts, and the imports of each file resolved."""

    def __init__(self, tree: Tree):
        super().__init__(tree)
        self.parts = _Parts(tree)
        self.resolver = _Resolver(tree.root)

    def parse(self, path: Path) -> Node | None:
        return _parse(path, self.relative(path))

    def tests(self) -> list[Path]:
        return self.parts.tests()

    def targets(self, file: Path, root: Node) -> list[tuple[_Import, Path | None, str | None]]:
        found = []
        for said in _imports(root):
            spec = said.spec
            if said.built:  # what the literal start names: the folder it ends in
                spec = spec.rpartition("/")[0] or spec
            path = self.resolver.resolve(spec, file) if spec else None
            found.append((said, path, self.parts.part_of(path) if path else None))
        return found

    def reach(self, owner: str | None, file: Path, said: _Import, path, target) -> bool:
        """Importing a file inside another part's folder past its face, when it has one; not
        a load by name, nor a test inside the folder of the part it imports."""
        if said.built or path is None or target is None or target == owner:
            return False
        if target not in self.parts.modules:
            return False
        home, _ = self.parts.modules[target]
        face = self.parts.faces.get(target)
        own_test = owner is None and home.is_dir() and _in(file, home)
        return home.is_dir() and face is not None and path not in (home, face) and not own_test


def extract_typescript(tree: Tree) -> AppMap:
    reader = _Reader(tree)
    parts = reader.parts
    result, skipped = [], []
    for name, (part_path, files) in parts.every().items():
        run = name in parts.outside
        trees: dict[Path, Node] = {}
        functions, where, writes, loads = 0, [], [], False
        for path in files:
            relative = reader.relative(path)
            root = _parse(path, relative, skipped, name)
            if root is None:
                continue
            trees[path] = root
            functions += _functions(root)
            writes += [(relative, *write) for write in _writes(root)]
            for said, _, target in reader.targets(path, root):
                if target is None:
                    continue
                if said.built and target == name:
                    loads = True
                if target == name or (said.built and tree.loader_of(target) == name):
                    continue
                where.append(Site(target, relative, said.line, said.built, said.names))
        symbols = []
        face = parts.faces.get(name)
        if not run:
            offers = _Offers(trees, reader.resolver)
            tops = [face] if face in trees else []  # a folder with no face offers nothing
            seen = set()
            for top in tops:
                for exported, (file, node, statement) in offers.offered(top).items():
                    if (exported, file, node.start_byte) in seen:
                        continue
                    seen.add((exported, file, node.start_byte))
                    symbols += _symbols(exported, node, statement, reader.relative(file))
        direct = [p for p in trees if p.parent == part_path]
        described = face if face in trees else direct[0] if len(direct) == 1 else None
        result.append(
            Module(
                name,
                reader.relative(part_path),
                tuple(sorted(symbols, key=lambda s: (s.file, s.line, s.name))),
                tuple(sorted({site.target for site in where})),
                functions,
                (),
                run,
                tuple(where),
                tuple(sorted(writes)),
                _file_doc(trees[described]) if described is not None else "",
                loads,
            )
        )
    return sitter.app_map(result, skipped)


def export_uses(tree: Tree, app_map: AppMap) -> dict[tuple[str, str], Use]:
    """(part, name) -> who mentions it, for each exported function and class of the parts
    under the module root. A file outside a part mentions what the part offers when it
    imports the part; all a part that another loads by name offers is in use. Inside the
    part, a name is mentioned when a file uses it outside its definition; offering it is
    not a use."""
    reader = _Reader(tree)
    names = reader.parts.names
    sites: dict[str, list[Site]] = {}
    for module in app_map.modules:
        for site in module.sites:
            sites.setdefault(site.file, []).append(site)
    by_parts = {name: set() for name in names}
    by_tests = {name: set() for name in names}
    own: dict[str, dict[str, Node]] = {name: {} for name in names}
    loaded: set[str] = set()
    tests = reader.parts.tests()
    files = [(owner, path) for owner, path in reader.parts.files()] + [(None, p) for p in tests]
    for owner, path in files:
        relative = reader.relative(path)
        root = _parse(path, relative)
        if root is None:
            continue
        if owner in own:
            own[owner][relative] = root
        if owner is None:
            imported = {target for _, _, target in reader.targets(path, root) if target}
        else:
            imported = {site.target for site in sites.get(relative, []) if not site.named}
            loaded |= {site.target for site in sites.get(relative, []) if site.named}
        mentioned = set(_names_in(root)) if imported else set()
        for name in imported & names:
            (by_tests if owner is None else by_parts)[name] |= mentioned
    found = {}
    for module in app_map.modules:
        if module.name not in own or module.run:
            continue
        inside: Counter[str] = Counter()
        for root in own[module.name].values():
            inside += _names_in(root, imports=False)
        signed = _in_signatures(module, own[module.name])
        for symbol in module.symbols:
            if symbol.kind not in ("function", "class"):
                continue
            defined = _definition(own[module.name].get(symbol.file), symbol.line)
            named = _text(defined.child_by_field_name("name")) if defined is not None else ""
            defined_as = named or symbol.name
            within = _names_in(defined, imports=False)[defined_as] if defined is not None else 0
            found[(module.name, symbol.name)] = Use(
                symbol.name in by_parts[module.name] or module.name in loaded,
                inside[defined_as] > within,
                symbol.name in by_tests[module.name],
                symbol.kind == "class" and defined_as in signed,
            )
    return found


def _definition(root: Node | None, line: int) -> Node | None:
    """The definition a symbol of this line is, with its statement around it."""
    for statement in root.named_children if root is not None else ():
        if statement.start_point[0] + 1 <= line <= statement.end_point[0] + 1:
            return statement
    return None


def _in_signatures(module: Module, trees: dict[str, Node]) -> set[str]:
    """The type names in the parameters and return types of what the part exports."""
    exported = {(s.file, s.line) for s in module.symbols if s.kind in ("function", "method")}
    found: set[str] = set()
    for file, root in trees.items():
        for node in _nodes(root):
            if (file, _line(node)) not in exported:
                continue
            for field in ("parameters", "return_type"):
                part = node.child_by_field_name(field)
                found |= (
                    {_text(n) for n in _nodes(part) if n.type == "type_identifier"}
                    if part
                    else set()
                )
    return found


def tests_importing(tree: Tree) -> dict[str, list[str]]:
    return _Reader(tree).tests_importing()


def private_reaches(tree: Tree) -> list[Reach]:
    """Where a file imports a file inside another part's folder past that part's face, when
    the part has one; a test's source is None."""
    return _Reader(tree).private_reaches()


def imported_packages(root: Path, files: list[Path]) -> set[str]:
    """The packages these files import by a bare name: `@scope/name` or `name`; not a
    relative path, an alias of the root `tsconfig.json`, or a module of Node (`node:fs`)."""
    resolver = _Resolver(root)
    found = set()
    for path in files:
        tree = _parse(path, path.relative_to(root).as_posix())
        for said in _imports(tree) if tree else ():
            spec = said.spec
            if (
                not spec
                or said.built
                or spec.startswith((".", "/", "node:"))
                or resolver.aliased(spec)
            ):
                continue
            found.add(_package_name(spec))
    return found


# ---------- entries ----------


def _packages(root: Path, layout: dict) -> list[Path]:
    """The folders whose `package.json` says what starts the app: the project's own, and
    each under the module root."""
    folders = [root]
    start = root / layout["module_root"]
    if start.is_dir():
        folders += [p.parent for p in _walk(start) if p.name == "package.json"]
    return folders


def _own(root: Node, file: Path, reader: _Reader) -> set[str]:
    """The names a handler can be registered on: those the file binds at its top level, and
    those it imports from the app."""
    found = set()
    for statement in root.named_children:
        found |= (
            {name for name, _ in _declared(statement)} if statement.type in VARIABLES else set()
        )
        if statement.type == "import_statement":
            spec = _string(statement.child_by_field_name("source")) or ""
            if reader.resolver.resolve(spec, file) is not None:
                found |= {_text(n) for n in _nodes(statement) if n.type == "identifier"}
    return found


def _chain(node: Node) -> tuple[str, str] | None:
    """The name a call chain starts from and the chain as written without its arguments:
    (`app`, `app.get`), (`program`, `program.command().action`)."""
    if node.type == "identifier":
        return _text(node), _text(node)
    if node.type == "member_expression":
        inner = _chain(node.child_by_field_name("object"))
        prop = _text(node.child_by_field_name("property"))
        return (inner[0], f"{inner[1]}.{prop}") if inner else None
    if node.type == "call_expression":
        inner = _chain(node.child_by_field_name("function"))
        return (inner[0], f"{inner[1]}()") if inner else None
    return None


def _registered(root: Node, file: Path, reader: _Reader) -> list[tuple[str, Node, str]]:
    """(name, the handler, how) for each function a top-level call registers on a name the
    file binds or imports from the app: `app.get("/x", (req, res) => …)`,
    `program.command("go").action(run)`. The handler is a function written there, or a
    top-level function of the file named there."""
    own = _own(root, file, reader)
    functions = {}
    for statement in root.named_children:
        inner = (
            statement.child_by_field_name("declaration")
            if statement.type == "export_statement"
            else statement
        )
        for name, node in _declared(inner) if inner is not None else ():
            value = (
                node.child_by_field_name("value") if node.type == "variable_declarator" else node
            )
            if value is not None and (value.type in VALUES or value.type in FUNCTIONS):
                functions[name] = value
    found = []
    for statement in root.named_children:
        call = (
            statement.named_children[0]
            if statement.type == "expression_statement" and statement.named_children
            else None
        )
        if call is None or call.type != "call_expression":
            continue
        called = call.child_by_field_name("function")
        chain = (
            _chain(called) if called is not None and called.type == "member_expression" else None
        )
        if chain is None or chain[0] not in own:
            continue
        args = call.child_by_field_name("arguments")
        given = args.named_children if args is not None else []
        said = next((_string(a) for a in given if a.type == "string"), None)
        for arg in given:
            if arg.type in VALUES:
                how = sitter.registration(chain[1], said, None)
                found.append((said or chain[1].rpartition(".")[2], arg, how))
            elif arg.type == "identifier" and _text(arg) in functions:
                how = sitter.registration(chain[1], said, _text(arg))
                found.append((_text(arg), functions[_text(arg)], how))
    return found


def entries(root: Path, manifest, pointers: list) -> list[dict]:
    """{part, name, file, line, how, uses, no_use} for each place where something outside
    starts the app: the files `package.json` points at with `bin`, `main`, `module`, `types`
    or `exports`, and each function registered on a name of the app by a call at the top
    level of a file. A function with no `seam: use` pointer within it has `no_use`."""
    from seamful.extract import tree_of

    tree = tree_of(root, manifest)
    if tree is None:
        return []
    reader = _Reader(tree)
    found: dict[tuple[str, int], dict] = {}
    for folder in _packages(root, tree.layout):
        name = _read_json(folder / "package.json").get("name") or folder.name
        for key, file in _package_files(folder):
            part = reader.parts.part_of(file)
            relative = reader.relative(file)
            if part is None or (relative, 1) in found:
                continue
            how = (
                f"the {key[4:]} command"
                if key.startswith("bin:")
                else f"what {name} exports"
                if key == "exports"
                else f"the {key} of {name}"
            )
            found[(relative, 1)] = sitter.entry(part, "(the file)", relative, None, how, pointers)
    for part, path in reader.parts.files():
        relative = reader.relative(path)
        tree_root = _parse(path, relative)
        for name, node, how in _registered(tree_root, path, reader) if tree_root else ():
            span = (node.start_point[0] + 1, node.end_point[0] + 1)
            if (relative, span[0]) not in found:
                found[(relative, span[0])] = sitter.entry(part, name, relative, span, how, pointers)
    return [found[key] for key in sorted(found)]


def started(root: Path, layout: dict, app_map: AppMap) -> dict[str, list[str]]:
    """Part -> `the <name> command` for each `bin` of a `package.json` that runs a file in
    it."""
    found: dict[str, list[str]] = {}
    for folder in _packages(root, layout):
        for key, file in _package_files(folder):
            part = app_map.part_of(file.relative_to(root).as_posix())
            if key.startswith("bin:") and part:
                found.setdefault(part, []).append(f"the {key[4:]} command")
    return found


def definitions(path: Path) -> list[Span]:
    kinds = FUNCTIONS + CLASSES + VALUES + ("method_definition",)
    return _SYNTAX["tsx" if path.suffix == ".tsx" else "ts"].definitions(path, kinds)


class TypeScript:
    """The TypeScript language: a part is a file or folder under the module root; it offers
    what its face exports; reaching a file past another part's face is private."""

    name = "typescript"
    title = "TypeScript"
    described_by = "doc comment"
    suffixes = SUFFIXES
    test_marker = "`test(` or `it(`"

    extract = staticmethod(extract_typescript)
    export_uses = staticmethod(export_uses)
    tests_importing = staticmethod(tests_importing)
    private_reaches = staticmethod(private_reaches)
    imported_packages = staticmethod(imported_packages)
    children = staticmethod(children)
    source_files = staticmethod(source_files)
    comments = staticmethod(_SYNTAX["ts"].comments)
    definitions = staticmethod(definitions)
    entries = staticmethod(entries)
    started = staticmethod(started)

    def imported_as(self, dependency: str) -> str:
        return dependency

    def settings(self, file: str, read) -> dict | None:
        return None

    def is_source(self, path: str) -> bool:
        return _is_source(Path(path)) and not _is_test_name(path)

    def use_test(self, folder: str, use: str) -> str:
        return f"{folder.rstrip('/')}/{use}.test.ts"

    def holds_test(self, text: str) -> bool:
        return bool(re.search(r"\b(test|it)\s*\(", text))

    def new_part(self, tree: Tree, name: str, purpose: str) -> dict[str, str]:
        said = purpose.replace("*/", "* /")
        return {f"{name}.ts": f"/** {said} */\nexport {{}};\n"}

    def parameters(self, signature: str) -> dict[str, str] | None:
        return None

    def follower(self, root: Path, manifest):
        return None


LANGUAGE = TypeScript()
