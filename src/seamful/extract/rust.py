"""Reading Rust with tree-sitter. A project is one crate or a Cargo workspace, and the
layout's `unit` says what a part is: each member crate of the workspace, named by its path
(`crates/sim`), or each top-level module of the crate (`src/store.rs` or `src/store/`), whose
`lib.rs`, `main.rs` and `src/bin/` are the entry point. A crate offers its `pub` items; a
module offers to the other modules also those its crate can see (`pub(crate)`). A path
through a module its parent keeps private is a private reach, which the compiler refuses."""

import os
import re
import tomllib
from collections import Counter
from fnmatch import fnmatch
from pathlib import Path

import tree_sitter_rust
from tree_sitter import Node

from seamful.appmap import ROOT, AppMap, Site, Symbol
from seamful.errors import SeamfulError
from seamful.extract import sitter, sql
from seamful.extract.contract import Reach, Span, Tree, Use
from seamful.extract.sitter import Import, inside
from seamful.extract.sitter import line as _line
from seamful.extract.sitter import nodes as _nodes
from seamful.extract.sitter import text as _text

SYNTAX = sitter.Syntax("rust", tree_sitter_rust.language(), ("block",))
BESIDE = {"target", "tests", "benches", "examples"}  # folders of a crate that are no source
EVERY = ("dependencies", "dev-dependencies", "build-dependencies")
FILE_WRITES = {("fs", "write"), ("File", "create"), ("File", "create_new")}
OPEN_WRITES = re.compile(r"\.(write|append|create|create_new|truncate)\(\s*true\s*\)")
SQL_CALLS = {"execute", "execute_batch", "prepare", "prepare_cached"}
QUERIES = {"query", "query_as", "query_scalar"}  # sqlx: a statement that `.execute` runs
STRINGS = ("string_literal", "raw_string_literal")
NAMES = ("identifier", "type_identifier", "field_identifier")
PATHS = ("scoped_identifier", "scoped_type_identifier")
# where a function, field or enum shows the types whoever uses it meets: an enum's variants
SHOWS = {"function_item": ("parameters", "return_type"), "field_declaration": ("type",)}
SHOWS |= {"enum_item": ("body",)}
LOCAL = ("crate", "self", "super", "std", "core", "alloc")  # a path into no other crate
TEST = re.compile(r"#\[\s*((\w+::)*test\s*\]|cfg\(\s*test\s*\))")
TEST_FN = re.compile(r"#\[\s*(\w+::)*test\s*\]")
KINDS = {f"{k}_item": "function" for k in ("function",)}
KINDS |= {f"{k}_item": "class" for k in ("struct", "enum", "union")}
KINDS |= {f"{k}_item": "type" for k in ("trait", "type")}
KINDS |= {f"{k}_item": "value" for k in ("const", "static")}


# ---------- Cargo ----------

_CARGO: dict[tuple[Path, int], dict] = {}


def _cargo(folder: Path) -> dict:
    """What the `Cargo.toml` of a folder says; {} when it has none."""
    path = folder / "Cargo.toml"
    try:
        key = (path, path.stat().st_mtime_ns)
    except OSError:
        return {}
    if key not in _CARGO:
        try:
            _CARGO[key] = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as error:
            raise SeamfulError(f"{path}: {error}") from None
    return _CARGO[key]


def _tables(cargo: dict, kinds: tuple[str, ...]) -> list[dict]:
    """The dependency tables of these kinds, those for a target included."""
    targets = [t for t in (cargo.get("target") or {}).values() if isinstance(t, dict)]
    return [t[k] for t in (cargo, *targets) for k in kinds if isinstance(t.get(k), dict)]


def _workspace(start: Path) -> tuple[Path, dict] | None:
    """The folder and `Cargo.toml` of the workspace a folder is in: the nearest at or above
    it with a `[workspace]`, else the nearest crate."""
    nearest = None
    for folder in (start, *start.parents):
        cargo = _cargo(folder)
        if "workspace" in cargo:
            return folder, cargo
        nearest = nearest or (cargo and (folder, cargo))
    return nearest or None


def _members(folder: Path, cargo: dict) -> list[Path]:
    """The crates a `Cargo.toml` builds: itself when it is a package, and the members of its
    workspace, globs expanded, those it excludes apart."""
    workspace = cargo.get("workspace") or {}
    excluded = {Path(os.path.normpath(folder / e)) for e in workspace.get("exclude", [])}
    found = [folder] if "package" in cargo else []
    for pattern in workspace.get("members", []):
        for match in sorted(folder.glob(pattern)):
            path = Path(os.path.normpath(match))
            if (path / "Cargo.toml").is_file() and path not in excluded and path not in found:
                found.append(path)
    return found


def _unit(folder: Path, layout: dict) -> str:
    said = str(layout.get("unit") or "auto")
    if said not in ("crate", "module", "auto"):
        raise SeamfulError(f"unit is crate, module or auto, not {said}")
    if said != "auto":
        return said
    return "crate" if (_cargo(folder).get("workspace") or {}).get("members") else "module"


def _path(key: str, value, base: str, workspace: tuple[str, dict]) -> str | None:
    """Where a dependency is, when it is given by `path`, through the workspace's own
    dependencies when it says `workspace = true`."""
    if isinstance(value, dict) and value.get("workspace"):
        shared = (workspace[1].get("workspace") or {}).get("dependencies") or {}
        value, base = shared.get(key), workspace[0]
    path = value.get("path") if isinstance(value, dict) else None
    return os.path.normpath(os.path.join(base, path)) if path is not None else None


class _Crate:
    """One crate: its folder, how its code is named (`-` as `_`), its commands by file, and
    the crates of the workspace it depends on by the name its code gives them."""

    def __init__(self, folder: Path, workspace: tuple[Path, dict]):
        cargo = _cargo(folder)
        self.folder, self.src = folder, folder / "src"
        self.name = (cargo.get("package") or {}).get("name") or folder.name
        self.lib = ((cargo.get("lib") or {}).get("name") or self.name).replace("-", "_")
        self.bins = {
            Path(os.path.normpath(folder / b["path"])): b.get("name") or ""
            for b in cargo.get("bin", [])
            if isinstance(b, dict) and "path" in b
        }
        self.deps = {self.lib: folder}
        for key, value in ((k, v) for t in _tables(cargo, EVERY) for k, v in t.items()):
            if (
                path := _path(key, value, str(folder), (str(workspace[0]), workspace[1]))
            ) is not None:
                self.deps[key.replace("-", "_")] = Path(path)

    def command(self, path: Path) -> str | None:
        """The command a file starts: `[[bin]]`, `main.rs` by the package, `src/bin/x.rs`
        and `src/bin/x/main.rs` by `x`; None for any other file."""
        if path in self.bins:
            return self.bins[path] or path.stem
        relative = path.relative_to(self.src).parts if inside(path, self.src) else ()
        if relative == ("main.rs",):
            return self.name
        if relative[:1] == ("bin",) and len(relative) > 1:
            return relative[1].removesuffix(".rs")
        return None

    def module(self, path: Path) -> tuple[str, ...]:
        """The module a file of `src` is: () for a crate root."""
        if not inside(path, self.src) or self.command(path):
            return ()
        pieces = path.relative_to(self.src).with_suffix("").parts
        if pieces[-1] == "mod" or pieces == ("lib",):
            pieces = pieces[:-1]
        return tuple(pieces)


def settings(file: str, read) -> dict | None:
    """A `Cargo.toml`, with `dependencies` the crates it needs to run: of a workspace, its
    `[workspace.dependencies]` and those of every member it names by path; not a member,
    nor what only tests and builds need. A member named by a glob is not read: reading here
    lists no folder."""
    text = read(file) if file.endswith("Cargo.toml") else None
    if text is None:
        return None
    cargo, folder = tomllib.loads(text), file[: -len("Cargo.toml")] or "."
    workspace = cargo.get("workspace") or {}
    members = [os.path.normpath(os.path.join(folder, m)) for m in workspace.get("members", [])]
    crates = [(folder, cargo), (folder, {"dependencies": workspace.get("dependencies") or {}})]
    crates += [(m, tomllib.loads(read(f"{m}/Cargo.toml") or "")) for m in members if "*" not in m]
    found = set()
    for base, own in crates:
        for key, value in ((k, v) for t in _tables(own, ("dependencies",)) for k, v in t.items()):
            path = _path(key, value, base, (folder, cargo))
            found |= {key} if path is None or not any(fnmatch(path, m) for m in members) else set()
    return cargo | {"dependencies": sorted(found)}


# ---------- files ----------


def _skipped(name: str) -> bool:
    return name in BESIDE


def source_files(start: Path) -> list[Path]:
    """The Rust files at a path that are under the `src` of a crate its workspace builds:
    not tests, benches, examples or a build script, nor a crate the workspace leaves out."""
    if start.is_file():
        crate = next((f for f in start.parents if (f / "Cargo.toml").is_file()), None)
        return [start] if start.suffix == ".rs" and crate and inside(start, crate / "src") else []
    found: set[Path] = set()
    crates = _members(*workspace) if start.is_dir() and (workspace := _workspace(start)) else []
    for src in (c / "src" for c in crates if inside(c, start) or inside(start, c)):
        base = start if inside(start, src) else src if inside(src, start) else None
        if base is not None:
            found |= {p for p in sitter.walk(base, _skipped) if p.suffix == ".rs"}
    return sorted(found)


def children(folder: Path) -> list[tuple[str, str]]:
    """(part name, file or folder name) of what directly under a folder can be a part: the
    crates in it, or else its modules. A module's folder is under the `src` of its crate."""
    if not folder.is_dir():
        crate = next((f for f in folder.parents if (f / "Cargo.toml").is_file()), None)
        folder = crate / "src" / folder.relative_to(crate) if crate else folder
    entries = sorted(folder.iterdir()) if folder.is_dir() else []
    crates = [(c.name, c.name) for c in entries if source_files(c) and (c / "Cargo.toml").exists()]
    if crates:
        return crates
    found: dict[str, str] = {}
    for child in entries:
        name = child.name.removesuffix(".rs")
        if child.name != "mod.rs" and (child.is_dir() or child.suffix == ".rs"):
            found.setdefault(name, child.name)
    return [(name, file) for name, file in found.items() if source_files(folder / file)]


# ---------- reading a file ----------


def _segments(node: Node) -> tuple[str, ...]:
    """A path as its names, generic arguments apart; a leading `::` as ""."""
    written = _text(node)
    while "<" in written and (shorter := re.sub(r"<[^<>]*>", "", written)) != written:
        written = shorter
    return tuple(p.strip() for p in written.split("::"))


def _use_paths(node: Node | None, prefix: tuple = ()) -> list[tuple[tuple[str, ...], str]]:
    """(path, the name it is known by: "*" for a glob) of each path a use tree names."""
    if node is None:
        return []
    kind = node.type
    if kind == "use_as_clause":
        alias = _text(node.child_by_field_name("alias"))
        return [(prefix + _segments(node.child_by_field_name("path")), alias)]
    if kind == "use_wildcard":
        inner = node.named_children[0] if node.named_children else None
        return [(prefix + (_segments(inner) if inner else ()), "*")]
    if kind == "scoped_use_list":
        path = node.child_by_field_name("path")
        base = prefix + (_segments(path) if path else ())
        return _use_paths(node.child_by_field_name("list"), base)
    if kind == "use_list":
        found = []
        for child in node.named_children:
            if child.type == "self" and prefix:
                found.append((prefix, prefix[-1]))
            else:
                found += _use_paths(child, prefix)
        return found
    path = prefix + _segments(node)
    return [(path, path[-1])]


def _macro_paths(tree: Node) -> list[tuple[tuple[str, ...], int]]:
    """The paths of more than one name in a macro's tokens, which tree-sitter reads as
    tokens and not as code: `crate::store::open` in `assert!(…)`."""
    found, run, joined = [], [], False
    for child in [*tree.children, None]:
        if child is not None and child.type in ("identifier", "crate", "self", "super"):
            if run and not joined:
                run = []
            run.append(child)
            joined = False
        elif child is not None and child.type == "::" and run and not joined:
            joined = True
        else:
            if len(run) > 1:
                found.append((tuple(_text(n) for n in run), _line(run[0])))
            run, joined = [], False
    return found


def _attributes(node: Node) -> list[str]:
    """The attributes written directly above an item."""
    found, before = [], node.prev_sibling
    while before is not None and before.type in ("attribute_item", *sitter.COMMENTS):
        if before.type == "attribute_item":
            found.append(_text(before))
        before = before.prev_sibling
    return found


def _is_test(node: Node) -> bool:
    return any(TEST.match(a) for a in _attributes(node))


class _Scan:
    """What one walk over a file finds: the paths it uses, each (path, line, in test code,
    the name a `use` gives it or None, the inline `mod`s it is in), the names it mentions in
    code and in test code, its own `mod` names, the functions outside test code, and whether
    it holds tests."""

    def __init__(self, root: Node):
        self.paths: list[tuple[tuple[str, ...], int, bool, str | None, tuple]] = []
        self.names: Counter[str] = Counter()
        self.test_names: Counter[str] = Counter()
        self.mods: set[str] = set()
        self.functions, self.tests = 0, False
        self.test_code: list[tuple[int, int]] = []  # (first byte, last byte) of each test item
        stack = [(root, False, False, ())]
        while stack:
            node, test, in_path, inline = stack.pop()
            kind = node.type
            if kind in ("mod_item", "function_item") and not test and _is_test(node):
                test = self.tests = True
                self.test_code.append((node.start_byte, node.end_byte))
            if kind == "use_declaration":
                for path, alias in _use_paths(node.child_by_field_name("argument")):
                    self.paths.append((path, _line(node), test, alias, inline))
                continue
            if kind == "mod_item" and node.parent.type == "source_file":
                self.mods.add(_text(node.child_by_field_name("name")))
            elif kind == "function_item" and not test:
                self.functions += 1
            elif kind in PATHS and not in_path:
                self.paths.append((_segments(node), _line(node), test, None, inline))
            elif kind == "token_tree" and node.parent.type != "token_tree":
                for tokens in _nodes(node):
                    if tokens.type == "token_tree":
                        found = _macro_paths(tokens)
                        self.paths += [(p, at, test, None, inline) for p, at in found]
            if kind in NAMES:
                (self.test_names if test else self.names)[_text(node)] += 1
            if kind == "mod_item":
                inline = (*inline, _text(node.child_by_field_name("name")))
            inner = in_path or kind in PATHS
            stack.extend((c, test, inner, inline) for c in reversed(node.children))


_SCANS: dict[Node, _Scan] = {}  # what each parsed file holds, by its tree


def _scan(root: Node | None) -> _Scan | None:
    if root is not None and root not in _SCANS:
        _SCANS[root] = _Scan(root)
    return _SCANS.get(root) if root is not None else None


def _visibility(node: Node) -> str:
    found = next((c for c in node.named_children if c.type == "visibility_modifier"), None)
    return "".join(_text(found).split())


def _scope(visibility: str, module: tuple[str, ...]) -> tuple[str, ...] | None:
    """The module within which an item declared in `module` with this visibility is seen;
    None: outside its crate too."""
    if visibility == "pub":
        return None
    if visibility in ("pub(crate)", "pub(incrate)"):
        return ()
    if visibility == "pub(super)":
        return module[:-1]
    if visibility.startswith("pub(incrate::"):
        return tuple(visibility[len("pub(incrate::") : -1].split("::"))
    return module


def _doc(node: Node) -> str:
    """The first sentence of the `///` comments directly above an item, past attributes."""
    above = sitter.comments_above(node, ("attribute_item",))
    return sitter.first_sentence([c for c in above if _text(c).startswith(("///", "/**"))])


def _part_doc(root: Node | None) -> str:
    """The first sentence of the `//!` comments at the top of a file."""
    said = []
    for child in root.children if root is not None else ():
        if child.type not in sitter.COMMENTS:
            break
        if _text(child).startswith(("//!", "/*!")):
            said.append(child)
    return sitter.first_sentence(said)


def _signature(node: Node) -> str:
    """A function's generics, parameters and return type on one line, cut."""
    params = node.child_by_field_name("parameters")
    start = node.child_by_field_name("type_parameters") or params
    end = node.child_by_field_name("return_type") or params
    written = node.text[start.start_byte - node.start_byte : end.end_byte - node.start_byte]
    return sitter.one_line(written.decode("utf-8", "replace"))


def _string(node: Node | None) -> str | None:
    """The text of a string literal; None for anything else."""
    if node is None or node.type not in STRINGS:
        return None
    written = _text(node)
    return written[written.find('"') + 1 : written.rfind('"')]


# ---------- parts ----------


class _Parts(sitter.Parts):
    """The parts: each member crate, by its path; or each top-level module of the crate at
    the module root, whose crate roots are the entry point."""

    def __init__(self, tree: Tree):
        super().__init__(tree, source_files)
        self.unit = _unit(self.dir, tree.layout)
        workspace = _workspace(self.dir) or (self.dir, {})
        if self.unit == "crate":
            folders = [c for c in _members(*workspace) if inside(c, self.dir)]
        else:
            folders = [self.dir]
        self.crates = [_Crate(folder, workspace) for folder in folders]
        self.at = {crate.folder: crate for crate in self.crates}
        if self.unit == "crate":
            for crate in self.crates:
                name = crate.folder.relative_to(self.dir).as_posix()
                self.add(crate.name if name == "." else name, crate.folder)
        else:
            self._modules(self.crates[0])
        self.place()
        self.homes = {home: name for name, (home, _) in self.modules.items() if name != ROOT}

    def _modules(self, crate: _Crate) -> None:
        roots, found = [], {}
        for path in source_files(crate.src):
            module = crate.module(path)
            if not module:
                roots.append(path)
                continue
            names = ["/".join(module[:k]) for k in range(len(module), 1, -1)]
            name = next((n for n in names if n in self.tree.nested), module[0])
            found.setdefault(name, []).append(path)
        for name, files in sorted(found.items()):
            folder = crate.src / name
            self.add(name, folder if folder.is_dir() else crate.src / f"{name}.rs", files)
        if roots:
            self.modules[ROOT] = (crate.src, roots)

    def crate_of(self, path: Path) -> _Crate | None:
        """The innermost crate that holds a file; None for a file in none."""
        for folder in (path, *path.parents):
            crate = self.at.get(folder)
            if crate is not None:
                return crate
        return None

    def deps(self, crate: _Crate | None) -> dict[str, Path]:
        """How a file of a crate names the crates of the workspace; outside every crate, as
        a test of the layout's tests folder, any crate by its name."""
        return crate.deps if crate else {c.lib: c.folder for c in self.crates}

    def base(self, name: str) -> tuple[str, ...]:
        """The module a part's code starts at in its crate."""
        return () if self.unit == "crate" or name == ROOT else tuple(name.split("/"))

    def tests(self) -> list[Path]:
        """The files of each crate's `tests` folder, and of the layout's tests folders."""
        folders = [c.folder / "tests" for c in self.crates]
        folders += [self.root / d for d in self.tree.test_dirs]
        return sorted({p for f in folders for p in sitter.walk(f, _skipped) if p.suffix == ".rs"})


# ---------- the reader ----------


class _Reader(sitter.Reader):
    def __init__(self, tree: Tree):
        super().__init__(tree)
        self.parts = _Parts(tree)
        self._layouts: dict[str, tuple] = {}
        self._resolvers: dict[Path, object] = {}
        self._roots: dict[Path, Node | None] = {}

    def parse(self, path: Path) -> Node | None:
        if path not in self._roots:  # a file is read once a reading
            self._roots[path] = SYNTAX.parse(path, self.relative(path))
        return self._roots[path]

    def scan(self, path: Path) -> _Scan | None:
        return _scan(self.parse(path))

    def tests(self) -> list[Path]:
        return self.parts.tests()

    def offered(self, scope: tuple[str, ...] | None, name: str) -> bool:
        """Whether what is seen within `scope` is seen by another part."""
        return scope is None or (self.parts.unit == "module" and scope == () and name != ROOT)

    def layout(self, name: str) -> tuple[set, set, list[Symbol]]:
        """(its modules, those another part can reach, what it offers) of a part, each module
        from where its code starts. What it offers is read from the module where its code
        starts down the `mod`s it may pass: the entry point only its own file."""
        if name in self._layouts:
            return self._layouts[name]
        parts = self.parts
        files = parts.every()[name][1]
        crate = parts.crate_of(files[0]) if files else None
        base = parts.base(name)
        by_module = {}
        for path in files:
            if crate and not crate.command(path):
                by_module[crate.module(path)[len(base) :]] = path
        visible, symbols = set(), []
        queue = [((), by_module[()], None)] if () in by_module else []
        while queue:
            module, path, body = queue.pop()
            root = body if body is not None else self.parse(path)
            if root is None:
                continue
            visible.add(module)
            symbols += self._symbols(root, path, base + module, name)
            for item in root.named_children:
                if item.type != "mod_item" or _is_test(item) or name == ROOT:
                    continue
                child = (*module, _text(item.child_by_field_name("name")))
                inner = item.child_by_field_name("body")
                if self.offered(_scope(_visibility(item), base + module), name):
                    if inner is not None:
                        queue.append((child, path, inner))
                    elif child in by_module:
                        queue.append((child, by_module[child], None))
        modules = {m[:k] for m in by_module for k in range(1, len(m) + 1)} | visible
        # a `pub use` of what the part offers anyway offers nothing more
        defined = {s.name for s in symbols if not s.signature.startswith(" = ")}
        symbols = [s for s in symbols if not (s.signature.startswith(" = ") and s.name in defined)]
        self._layouts[name] = (modules, visible, symbols)
        return self._layouts[name]

    def _symbols(self, root: Node, path: Path, module: tuple, name: str) -> list[Symbol]:
        """What the items of one module offer: functions, structs and enums as classes with
        their fields, traits and type aliases, consts and statics, the methods of an
        `impl` of no trait, macros it exports, and what it re-exports with `pub use`."""
        file, found = self.relative(path), []

        def seen(item: Node) -> bool:
            return self.offered(_scope(_visibility(item), module), name) and not _is_test(item)

        for item in root.named_children:
            kind = KINDS.get(item.type)
            label = _text(item.child_by_field_name("name"))
            if kind and seen(item):
                typed = item.child_by_field_name("type")
                signature = (
                    _signature(item)
                    if kind == "function"
                    else f": {sitter.one_line(_text(typed))}"
                    if kind == "value" and typed is not None
                    else ""
                )
                found.append(Symbol(label, kind, signature, _doc(item), False, file, _line(item)))
                body = item.child_by_field_name("body") if item.type == "struct_item" else None
                for field in body.named_children if body is not None else ():
                    if field.type == "field_declaration" and seen(field):
                        named = f"{label}.{_text(field.child_by_field_name('name'))}"
                        typed = f": {sitter.one_line(_text(field.child_by_field_name('type')))}"
                        found.append(
                            Symbol(named, "field", typed, _doc(field), False, file, _line(field))
                        )
            elif item.type == "impl_item" and item.child_by_field_name("trait") is None:
                owner = _segments(item.child_by_field_name("type"))[-1]
                body = item.child_by_field_name("body")
                for fn in body.named_children if body is not None else ():
                    if fn.type == "function_item" and seen(fn):
                        named = f"{owner}.{_text(fn.child_by_field_name('name'))}"
                        sig = _signature(fn)
                        found.append(Symbol(named, "method", sig, _doc(fn), False, file, _line(fn)))
            elif item.type == "macro_definition" and "#[macro_export]" in _attributes(item):
                found.append(Symbol(label, "function", "!", _doc(item), False, file, _line(item)))
            elif item.type == "use_declaration" and seen(item):
                resolve = self.resolver(path)
                for said, alias in _use_paths(item.child_by_field_name("argument")):
                    named = self.item(*resolve(said)) if resolve(said) else None
                    doc = _doc(named[0]) if named else ""
                    written = f" = {'::'.join(said)}"
                    if alias != "*":
                        found.append(Symbol(alias, "value", written, doc, False, file, _line(item)))
        return found

    def item(self, folder: Path, said: tuple, depth: int = 3) -> tuple[Node, Path] | None:
        """The item a path from a crate's root names, and its file: written in its module's
        file, or re-exported there with `use` from another (three such steps at most)."""
        crate = next((c for c in self.parts.crates if c.folder == folder), None)
        if crate is None or not said or not depth:
            return None
        module, name = said[:-1], said[-1]
        at = crate.src.joinpath(*module)
        files = [at.with_suffix(".rs"), at / "mod.rs"] if module else [crate.src / "lib.rs"]
        for file in (f for f in files if f.is_file()):
            root, resolve = self.parse(file), self.resolver(file)
            for top in root.named_children if root is not None else ():
                if _text(top.child_by_field_name("name")) == name:
                    return top, file
                for path, alias in _use_paths(top.child_by_field_name("argument")):
                    if top.type == "use_declaration" and alias == name and resolve(path):
                        return self.item(*resolve(path), depth - 1)
        return None

    def resolver(self, path: Path):
        """What resolves a path of a file, with the inline `mod`s it is in, to (the folder
        of the crate it names, the path from that crate's root); None for a path into no
        crate of the workspace. A name a `use` gives is followed."""
        if path not in self._resolvers:
            self._resolvers[path] = self._resolver(path)
        return self._resolvers[path]

    def _resolver(self, path: Path):
        scan = self.scan(path)
        crate = self.parts.crate_of(path)
        module = crate.module(path) if crate and inside(path, crate.src) else ()
        deps = self.parts.deps(crate)
        own = crate.folder if crate and inside(path, crate.src) else None

        def absolute(said: tuple, inline: tuple, aliases: dict | None) -> tuple[Path, tuple] | None:
            head, rest, here = said[0], said[1:], module + inline
            if head == "crate" and own:
                return own, rest
            if head in ("self", "super") and own:
                up = next((i for i, s in enumerate(said) if s != "super"), len(said))
                return own, (here[: len(here) - up] + said[up:]) if up else here + rest
            if head in (aliases or {}):
                return aliases[head][0], aliases[head][1] + rest
            if head in scan.mods and own and not inline:
                return own, module + said
            if head in deps:
                return deps[head], rest
            for folder, start in globs if aliases is not None else ():
                # through a glob (`use crate::*`): only a module of a part, which it names
                target, inner = self._part(folder, start + said)
                if target and (len(inner) <= len(rest) or inner[:1] in self.layout(target)[0]):
                    return folder, start + said
            return None

        aliases: dict[str, tuple[Path, tuple]] = {}
        globs: list[tuple[Path, tuple]] = []
        for said, _, _, alias, inline in scan.paths if scan else ():
            if alias and (found := absolute(said, inline, None)) is not None:
                globs += [found] if alias == "*" else []
                aliases.update({} if alias == "*" else {alias: found})
        return lambda said, inline=(): absolute(said, inline, aliases)

    def resolved(self, path: Path) -> list[tuple[str, tuple, int, bool, str | None, bool]]:
        """(part, path as written, line, in test code, the name taken: None for the whole
        part, "*" through a glob; a private reach) for each path of a file into a part."""
        scan = self.scan(path)
        if scan is None:
            return []
        resolve = self.resolver(path)
        result = []
        for said, at, test, alias, inline in scan.paths:
            found = resolve(said, inline)
            if found is None:
                continue
            target, rest = self._part(*found)
            if target is None:
                continue
            modules, visible, _ = self.layout(target)
            k = 0
            while k < len(rest) and tuple(rest[: k + 1]) in modules:
                k += 1
            # a path that ends on a module may name an item of its name the part re-exports
            taken = "*" if alias == "*" else rest[min(k, len(rest) - 1)] if rest else None
            hidden = any(tuple(rest[:j]) not in visible for j in range(1, k + 1))
            result.append((target, said, at, test, taken, hidden))
        return result

    def _part(self, folder: Path, said: tuple) -> tuple[str | None, tuple]:
        """The part a path from a crate's root names, and the path from where its code
        starts."""
        parts = self.parts
        if parts.unit == "crate":
            return parts.homes.get(folder), said
        if folder != parts.crates[0].folder:
            return None, said
        names = ["/".join(said[:k]) for k in range(len(said), 0, -1)]
        name = next((n for n in names if n in parts.names), None)
        return name, said[len(name.split("/")) :] if name else said

    def targets(self, file: Path, root: Node) -> list[tuple[Import, Path | None, str | None]]:
        """Each part the file names, at the first line it does, with the names it takes."""
        found: dict[str, tuple[int, list[str]]] = {}
        for target, _, at, _, taken, _ in self.resolved(file):
            line, names = found.setdefault(target, (at, []))
            if taken and taken not in names:
                names.append(taken)
        return [(Import(t, line, tuple(names)), None, t) for t, (line, names) in found.items()]

    def private_reaches(self) -> list[Reach]:
        files = self.parts.files() + [(None, path) for path in self.tests()]
        found = []
        for owner, path in files:
            for target, said, at, _, _, hidden in self.resolved(path):
                if hidden and target != owner:
                    found.append(Reach(owner, target, "::".join(said), self.relative(path), at))
        return sorted(found, key=lambda r: (r.file, r.line, r.name))

    def tests_importing(self) -> dict[str, list[str]]:
        """Part -> the tests that name it, and its own files that hold tests."""
        found = super().tests_importing()
        for part, path in self.parts.files():
            scan = self.scan(path)
            if part != ROOT and scan is not None and scan.tests:
                found.setdefault(part, []).append(self.relative(path))
        return {part: sorted(set(files)) for part, files in sorted(found.items())}


# ---------- writes ----------


def _writes(root: Node, scan: _Scan) -> list[tuple[int, str]]:
    """(line, table) for each line that plainly writes a file or a database: `fs::write`,
    `File::create`, an `OpenOptions` chain with `.write(true)`, `.append(true)` or
    `.create(true)`; `execute`, `execute_batch`, `prepare` or `prepare_cached` given a
    statement that changes what is stored, as a literal or a const of the file, or a
    `query("…")` it is called on (sqlx). The table each statement names, or ""."""
    written = {alias: said for said, _, _, alias, _ in scan.paths if alias and alias != "*"}
    named = {
        _text(n.child_by_field_name("name")): _string(n.child_by_field_name("value"))
        for n in _nodes(root)
        if n.type in ("const_item", "static_item")
    }

    def full(node: Node) -> tuple[str, ...]:
        said = _segments(node)
        return written.get(said[0], said[:1]) + said[1:]

    def statement(call: Node) -> str:
        args = call.child_by_field_name("arguments")
        arg = args.named_children[0] if args is not None and args.named_children else None
        return (_string(arg) if arg.type in STRINGS else named.get(_text(arg), "")) if arg else ""

    found = []
    for node in (n for n in _nodes(root) if n.type == "call_expression"):
        if any(start <= node.start_byte < end for start, end in scan.test_code):
            continue  # test code writes what its test makes
        called = node.child_by_field_name("function")
        if called.type in ("identifier", *PATHS):
            path = _segments(called)
            path = written.get(path[0], path[:1]) + path[1:]
            chain = node
            while chain.parent.type in ("field_expression", "call_expression"):
                chain = chain.parent
            opens = path[-2:] == ("OpenOptions", "new") and OPEN_WRITES.search(_text(chain))
            found += [(_line(node), "")] if path[-2:] in FILE_WRITES or opens else []
        elif _text(called.child_by_field_name("field")) in SQL_CALLS:
            # sqlx: the statement is given to the `query` the method is called on
            queries = [
                c
                for c in _nodes(called.child_by_field_name("value"))
                if c.type == "call_expression"
                and c.child_by_field_name("function").type in ("identifier", *PATHS)
                and _segments(c.child_by_field_name("function"))[-1] in QUERIES
            ]
            said = statement(node) or next((statement(q) for q in queries), "")
            found += sql.written(_line(node), said)
    return found


# ---------- the map ----------


def extract(tree: Tree) -> AppMap:
    reader = _Reader(tree)
    parts = reader.parts
    result, skipped = [], []
    for name, (home, files) in parts.every().items():
        functions, where, writes, roots = 0, {}, [], {}
        for path in files:
            relative = reader.relative(path)
            root = SYNTAX.parse(path, relative, skipped, name)
            if (scan := _scan(root)) is None:
                continue
            roots[path], functions = root, functions + scan.functions
            writes += [(relative, *write) for write in _writes(root, scan)]
            for target, _, at, test, taken, _ in reader.resolved(path):
                if not test and target != name:  # test code is no use of another part
                    _, names = where.setdefault((relative, target), (at, []))
                    names += [taken] if taken and taken not in names else []
        sites = [Site(t, file, at, False, tuple(n)) for (file, t), (at, n) in where.items()]
        crate = parts.crate_of(home)
        faces = [p for p in files if crate and crate.module(p) == parts.base(name)]
        face = min(faces, key=lambda p: (bool(crate.command(p)), p), default=None)
        loose = name == ROOT or any(not inside(f, home) for f in files)
        run = name in parts.outside
        result.append(
            sitter.module(
                name,
                reader.relative(home),
                [] if run else reader.layout(name)[2],
                sites,
                functions,
                run,
                writes,
                _part_doc(roots.get(face)),
                tuple(reader.relative(f) for f in files) if loose else (),
            )
        )
    return sitter.app_map(result, skipped)


def export_uses(tree: Tree, app_map: AppMap) -> dict[tuple[str, str], Use]:
    """(part, name) -> who mentions it, for each function, struct and enum a part offers.
    Another part, or the entry point, mentions a name it names through a path into the
    part; a test, or test code (`#[cfg(test)]`, `#[test]`), mentions what its paths name,
    and in the part's own files every name; the part itself mentions what its code names
    beyond the item's definition."""
    reader = _Reader(tree)
    parts = reader.parts
    by_parts = {name: set() for name in parts.names}
    by_tests = {name: set() for name in parts.names}
    files = parts.files() + [(None, path) for path in reader.tests()]
    for owner, path in files:
        for target, _, _, test, taken, _ in reader.resolved(path):
            if target in parts.names and target != owner and taken:
                scan = reader.scan(path)  # through a glob, any name the file mentions
                said = scan.names | scan.test_names if taken == "*" else {taken}
                (by_tests if owner is None or test else by_parts)[target] |= set(said)
    found = {}
    for module in app_map.modules:
        if module.name not in parts.names or module.run:
            continue
        mentioned: Counter[str] = Counter()
        roots = {}
        for path in parts.every()[module.name][1]:
            scan, root = reader.scan(path), reader.parse(path)
            if scan is None:
                continue
            roots[reader.relative(path)] = root
            mentioned += scan.names
            by_tests[module.name] |= set(scan.test_names)
            # an `impl` names its type where it is declared: that is no use of the type
            mentioned -= Counter(
                _segments(n.child_by_field_name("type"))[-1]
                for n in _nodes(root)
                if n.type == "impl_item"
            )
        signed = sitter.in_signatures(module, roots, SHOWS)
        items = {  # the item that starts on each line
            (file, _line(n)): n
            for file, root in roots.items()
            for n in _nodes(root, ("block",))
            if n.type in KINDS
        }
        for symbol in module.symbols:
            if symbol.kind not in ("function", "class"):
                continue
            defined = items.get((symbol.file, symbol.line))
            within = Counter(_text(n) for n in _nodes(defined) if n.type in NAMES)
            found[(module.name, symbol.name)] = Use(
                symbol.name in by_parts[module.name],
                mentioned[symbol.name] > within[symbol.name],
                symbol.name in by_tests[module.name],
                symbol.kind == "class" and symbol.name in signed,
            )
    return found


def tests_importing(tree: Tree) -> dict[str, list[str]]:
    return _Reader(tree).tests_importing()


def private_reaches(tree: Tree) -> list[Reach]:
    """Where a path passes through a module its parent keeps from the part the path is in;
    the compiler refuses that, so it shows only in code that does not build."""
    return _Reader(tree).private_reaches()


def imported_packages(root: Path, files: list[Path]) -> set[str]:
    """The crates these files name as the first name of a path, and what only tests and
    builds need of the crates they are in: those files are not read here."""
    found = set()
    crates = set()
    for path in files:
        tree = SYNTAX.parse(path, path.relative_to(root).as_posix())
        found |= {said[0] for said, *_ in _scan(tree).paths} if tree is not None else set()
        crates |= {f for f in path.parents if (f / "Cargo.toml").is_file()}
    for crate in crates:
        cargo = _cargo(crate)
        found |= {k for t in _tables(cargo, ("dev-dependencies", "build-dependencies")) for k in t}
    return found - {"crate", "self", "super", ""}


# ---------- entries ----------


def _registered(root: Node, reader: _Reader, path: Path) -> list[tuple]:
    """(name, the function, its file, how) for each function handed, with a string, to a
    method called on what a type of another crate makes (`Router::new().route("/x",
    get(list))`): one of the file, one a path names in its crate, or a closure written
    there."""
    scan, resolve = reader.scan(path), reader.resolver(path)
    local = {
        _text(n.child_by_field_name("name")): n
        for n in root.named_children
        if n.type == "function_item"
    }
    outside = {alias for said, _, _, alias, _ in scan.paths if alias and said[0] not in LOCAL}

    def handler(node: Node) -> tuple[Node, str | None, Path] | None:
        if node.type == "closure_expression":
            return node, None, path
        if node.type == "identifier" and _text(node) in local:
            return local[_text(node)], _text(node), path
        found = resolve(_segments(node)) if node.type == "scoped_identifier" else None
        item = reader.item(*found) if found else None
        return (item[0], _text(node), item[1]) if item and item[0].type == "function_item" else None

    found = []
    for call in (n for n in _nodes(root) if n.type == "call_expression"):
        called = call.child_by_field_name("function")
        if called.type != "field_expression":
            continue
        start = called.child_by_field_name("value")
        while start.type in ("call_expression", "field_expression"):
            inner = start.child_by_field_name(
                "function" if start.type == "call_expression" else "value"
            )
            if start.type == "call_expression" and inner.type in PATHS:
                break
            start = inner
        made = (
            _segments(start.child_by_field_name("function"))
            if start.type == "call_expression"
            else ()
        )
        args = call.child_by_field_name("arguments")
        said = next((_string(a) for a in args.named_children if a.type in STRINGS), None)
        if said is None or len(made) < 2 or not made[-2][:1].isupper():
            continue
        if made[0] not in outside if len(made) == 2 else made[0] in (*LOCAL, *scan.mods):
            continue
        method = f"{made[-2]}.{_text(called.child_by_field_name('field'))}"
        for arg in args.named_children:
            for node in _nodes(arg, ("closure_expression",)):
                got = handler(node) if node.parent.type == "arguments" else None
                if got is not None:
                    how = sitter.registration(method, said, got[1])
                    found.append((said or got[1] or method, got[0], got[2], how))
    return found


def entries(root: Path, manifest, pointers: list) -> list[dict]:
    """{part, name, file, line, how, uses, no_use} for each `fn main` of a command (as the
    entry point when the parts are modules), and each function handed to a method of what
    another crate's type makes (`_registered`). A function with no `seam: use` pointer
    within it has `no_use`. Not seen: what a library calls through a trait it is given, and
    commands a derive macro builds (`clap`)."""
    from seamful.extract import tree_of

    tree = tree_of(root, manifest)
    if tree is None:
        return []
    reader = _Reader(tree)

    def found():
        for part, path in reader.parts.files():
            parsed, crate = reader.parse(path), reader.parts.crate_of(path)
            command = crate.command(path) if crate and parsed else None
            for top in parsed.named_children if command else ():
                if top.type == "function_item" and _text(top.child_by_field_name("name")) == "main":
                    yield part, "main", reader.relative(path), top, f"the {command} command"
            for name, node, where, how in _registered(parsed, reader, path) if parsed else ():
                yield reader.parts.part_of(where) or part, name, reader.relative(where), node, how

    return sitter.entries(found(), pointers)


def started(root: Path, layout: dict, app_map: AppMap) -> dict[str, list[str]]:
    """Part -> `the <name> command` for each command its crate builds."""
    parts, found = _Parts(Tree(root, layout)), {}
    for part, path in parts.files():
        if command := (crate := parts.crate_of(path)) and crate.command(path):
            found.setdefault(part, []).append(f"the {command} command")
    return found


def definitions(path: Path) -> list[Span]:
    kinds = ("function_item", "closure_expression", "struct_item", "enum_item", "trait_item")
    return SYNTAX.definitions(path, kinds)


class Rust(sitter.Language):
    """The Rust language: a part is a crate of the workspace or a module of the crate; it
    offers its `pub` items; a path through a private module is a private reach."""

    name = "rust"
    title = "Rust"
    described_by = "doc comment"
    suffixes = (".rs",)
    test_marker = "`#[test]`"

    def imported_as(self, dependency: str) -> str:
        return dependency.replace("-", "_")

    def is_source(self, path: str) -> bool:
        return path.endswith(".rs") and not set(Path(path).parts) & BESIDE

    def use_test(self, folder: str, use: str) -> str:
        """A use case crosses parts, so its test is an integration test, a file directly in
        a crate's `tests` folder, which `cargo test` runs: `tests/add_item.rs`."""
        return f"{folder.rstrip('/')}/{use.replace('-', '_')}.rs"

    def holds_test(self, text: str) -> bool:
        return bool(TEST_FN.search(text))

    def new_part(self, tree: Tree, name: str, purpose: str) -> dict[str, str]:
        if _unit(tree.root / tree.module_root, tree.layout) == "module":
            return {f"src/{name}.rs": f"//! {purpose}\n"}
        crate = re.sub(r"[^\w-]", "", name.rpartition("/")[2]) or "part"
        cargo = f'[package]\nname = "{crate}"\nversion = "0.1.0"\nedition = "2021"\n'
        return {f"{name}/Cargo.toml": cargo, f"{name}/src/lib.rs": f"//! {purpose}\n"}


LANGUAGE = Rust(globals())
