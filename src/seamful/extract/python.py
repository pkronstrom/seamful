"""Extracting a map from Python source with `ast`. Formatting never changes the result."""

import ast
import io
import re
import tokenize
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path, PurePosixPath

from seamful.appmap import ROOT, ROOT_FILES, AppMap, Module, Site, Symbol, Unreadable
from seamful.errors import SeamfulError
from seamful.extract import sql
from seamful.extract.contract import Reach, Tree, Use

Function = ast.FunctionDef | ast.AsyncFunctionDef


def _first_doc_line(node: ast.AST) -> str:
    doc = ast.get_docstring(node) or ""
    return next((line.strip() for line in doc.splitlines() if line.strip()), "")


def _is_stub(node: Function) -> bool:
    """Whether the function is not written yet: its body is a bare `raise
    NotImplementedError`, after a docstring or not. Raised with a message it is deliberate,
    such as a backend saying what it does not support."""
    body = node.body
    if ast.get_docstring(node) is not None:
        body = body[1:]
    if len(body) != 1 or not isinstance(body[0], ast.Raise):
        return False
    exc = body[0].exc
    if isinstance(exc, ast.Call):
        if exc.args or exc.keywords:
            return False
        exc = exc.func
    return isinstance(exc, ast.Name) and exc.id == "NotImplementedError"


def param(arg: ast.arg, default: ast.expr | None, prefix: str = "") -> str:
    """A parameter as a signature writes it."""
    text = prefix + arg.arg
    if arg.annotation is not None:
        text += f": {ast.unparse(arg.annotation)}"
    if default is not None:
        text += f" = {ast.unparse(default)}" if arg.annotation else f"={ast.unparse(default)}"
    return text


def _signature(node: Function, method: bool) -> str:
    """Built from the AST in PEP 8 spacing (`ast.unparse` omits it for annotated defaults)."""
    args = node.args
    positional = [*args.posonlyargs, *args.args]
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    params = [param(a, d) for a, d in zip(positional, defaults, strict=True)]
    if args.posonlyargs:
        params.insert(len(args.posonlyargs), "/")
    if args.vararg:
        params.append(param(args.vararg, None, "*"))
    elif args.kwonlyargs:
        params.append("*")
    params += [param(a, d) for a, d in zip(args.kwonlyargs, args.kw_defaults, strict=True)]
    if args.kwarg:
        params.append(param(args.kwarg, None, "**"))
    is_static = any(isinstance(d, ast.Name) and d.id == "staticmethod" for d in node.decorator_list)
    if method and not is_static and positional:
        params.pop(0)
        if params and params[0] == "/":
            params.pop(0)
    text = f"({', '.join(params)})"
    if node.returns is not None:
        text += f" -> {ast.unparse(node.returns)}"
    if isinstance(node, ast.AsyncFunctionDef):
        text = "async " + text
    return text


def _function(name: str, kind: str, node: Function, file: str, method: bool) -> Symbol:
    return Symbol(
        name,
        kind,
        _signature(node, method),
        _first_doc_line(node),
        _is_stub(node),
        file,
        node.lineno,
    )


def _definition(name: str, node: Function | ast.ClassDef, file: str) -> list[Symbol]:
    """The symbols of one exported function, or of a class with its fields and methods,
    under the name it is exported as."""
    if isinstance(node, Function):
        return [_function(name, "function", node, file, False)]
    found = [Symbol(name, "class", "", _first_doc_line(node), False, file, node.lineno)]
    for item in node.body:
        if (
            isinstance(item, ast.AnnAssign)
            and isinstance(item.target, ast.Name)
            and not item.target.id.startswith("_")
        ):
            found.append(
                Symbol(
                    f"{name}.{item.target.id}",
                    "field",
                    f": {ast.unparse(item.annotation)}",
                    "",
                    False,
                    file,
                    item.lineno,
                )
            )
        elif isinstance(item, Function) and not item.name.startswith("_"):
            found.append(_function(f"{name}.{item.name}", "method", item, file, True))
    return found


def _top_level(tree: ast.Module) -> list[Function | ast.ClassDef]:
    """The non-underscore functions and classes defined at the file's top level."""
    return [
        node
        for node in tree.body
        if isinstance(node, Function | ast.ClassDef) and not node.name.startswith("_")
    ]


def _all(tree: ast.Module) -> list[str] | None:
    """The names in `__all__` when the file sets it to a list or tuple of string literals."""
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        if not any(isinstance(t, ast.Name) and t.id == "__all__" for t in targets):
            continue
        if isinstance(value, ast.List | ast.Tuple) and all(
            isinstance(e, ast.Constant) and isinstance(e.value, str) for e in value.elts
        ):
            return [e.value for e in value.elts]
    return None


def _functions(tree: ast.Module, file: str) -> list[Symbol]:
    """Every non-underscore function at the top level and method of a top-level class."""
    found = []
    for node in tree.body:
        if isinstance(node, Function) and not node.name.startswith("_"):
            found.append(_function(node.name, "function", node, file, False))
        elif isinstance(node, ast.ClassDef):
            found += [
                _function(f"{node.name}.{item.name}", "method", item, file, True)
                for item in node.body
                if isinstance(item, Function) and not item.name.startswith("_")
            ]
    return found


class _Exports:
    """What one module offers: resolves the names its top-level file exports to their
    definitions in the module's files."""

    def __init__(self, package_dir: Path, module_path: Path, trees: dict[Path, ast.Module]):
        self.package_dir, self.trees = package_dir, trees
        # the module's dotted name: the package, then where it lives under it
        inside = module_path.relative_to(package_dir)
        self.dotted = [package_dir.name, *inside.parent.parts, inside.stem]

    def source(self, file: Path, node: ast.ImportFrom) -> Path | None:
        """The file of this module that the import reads from; None if it is elsewhere."""
        level_base = [self.package_dir.name, *file.relative_to(self.package_dir).parent.parts]
        dotted = imported_from(node, level_base)
        if dotted is None or dotted[: len(self.dotted)] != self.dotted:
            return None
        inside = self.package_dir.joinpath(*dotted[1:])
        for candidate in (inside.with_suffix(".py"), inside / "__init__.py"):
            if candidate in self.trees:
                return candidate
        return None

    def imported(self, file: Path) -> list[str]:
        """The names the file imports from inside the module, as it binds them."""
        return [
            alias.asname or alias.name
            for node in self.trees[file].body
            if isinstance(node, ast.ImportFrom) and self.source(file, node) is not None
            for alias in node.names
            if alias.name != "*"
        ]

    def resolve(
        self, file: Path, name: str, seen: set | None = None
    ) -> tuple[Path, Function | ast.ClassDef] | None:
        """Where the function or class bound to `name` in `file` is defined."""
        seen = set() if seen is None else seen
        if (file, name) in seen:
            return None
        seen.add((file, name))
        tree = self.trees[file]
        for node in tree.body:
            if isinstance(node, Function | ast.ClassDef) and node.name == name:
                return file, node
        for node in tree.body:
            if not isinstance(node, ast.ImportFrom):
                continue
            source = self.source(file, node)
            for alias in node.names:
                if source is not None and (alias.asname or alias.name) == name:
                    found = self.resolve(source, alias.name, seen)
                    if found:
                        return found
        return None

    def symbols(self, top: Path, project_root: Path) -> list[Symbol]:
        tree = self.trees[top]
        names = _all(tree)
        if names is None:
            names = [node.name for node in _top_level(tree)]
            names += [n for n in self.imported(top) if not n.startswith("_")]
        found, done = [], set()
        for name in names:
            resolved = None if name in done else self.resolve(top, name)
            if resolved is None:
                continue
            done.add(name)
            file, node = resolved
            found += _definition(name, node, file.relative_to(project_root).as_posix())
        return found


def _part_of(dotted: list[str], pkg: str, names: set[str]) -> str | None:
    """The part a dotted path is, or is inside: the deepest one, as `pkg.plugins.sync.run`
    is in `plugins/sync` when that is a part, and else in `plugins`. None for anything else."""
    if dotted[:1] != [pkg]:
        return None
    for cut in range(len(dotted), 1, -1):
        if "/".join(dotted[1:cut]) in names:
            return "/".join(dotted[1:cut])
    return None


def imported_from(node: ast.ImportFrom, level_base: list[str] | None) -> list[str] | None:
    """The dotted path a `from … import` reads from, a relative one resolved against the
    file's package (`level_base`, None for a file outside the package); None when it points
    above the top-level package, or is relative in a file outside the package."""
    if node.level:
        if level_base is None:
            return None
        keep = len(level_base) - (node.level - 1)
        if keep < 1:
            return None
        base = level_base[:keep]
    else:
        base = []
    return base + (node.module.split(".") if node.module else [])


# a module name, the line that names it, and what is named there: the names an import
# statement imports, or the dotted start of a string
Where = tuple[str, int, tuple[str, ...]]


def _import_sites(
    tree: ast.Module, names: set[str], pkg: str, level_base: list[str] | None
) -> list[Where]:
    """The parts of the package `pkg` that the file imports, each with the line of the
    statement that does. `level_base` is the file's package, as dotted parts starting with
    `pkg`; None for a file outside the package, whose relative imports stay outside it. A
    name imported from a part is that part, or the part nested in it that the name is."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            reads = [(alias.name.split("."), alias) for alias in node.names]
        elif (
            isinstance(node, ast.ImportFrom)
            and (dotted := imported_from(node, level_base)) is not None
        ):
            reads = [([*dotted, alias.name], alias) for alias in node.names]
        else:
            continue
        by_part: dict[str, list[str]] = {}
        for path, alias in reads:
            part = _part_of(path, pkg, names)
            if part is not None:
                by_part.setdefault(part, []).append(alias.name)
        found += [(part, node.lineno, tuple(imported)) for part, imported in by_part.items()]
    return found


def _imported(
    tree: ast.Module, names: set[str], pkg: str, level_base: list[str] | None
) -> set[str]:
    """Part names of the package `pkg` that the file imports."""
    return {site[0] for site in _import_sites(tree, names, pkg, level_base)}


_DOTTED = re.compile(r"[\w.]+")


LOADS = ("import_module", "__import__")  # the calls that import what a string names


def _named_sites(tree: ast.Module, names: set[str], pkg: str) -> list[Where]:
    """The parts of the package `pkg` that the file loads by name, each with the line of
    the call that does: a call of one of `LOADS` whose first argument is a string that
    starts with `pkg.` and whose dotted path is a part or inside one, such as
    `"pkg.backends.sqlite"`. Of an f-string or a `+` only its constant start counts
    (`f"pkg.plugins.{name}"`). A part's name in any other string is nothing."""
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        called = node.func.attr if isinstance(node.func, ast.Attribute) else node.func
        said = node.args[0]
        said = said.values[0] if isinstance(said, ast.JoinedStr) and said.values else said
        said = said.left if isinstance(said, ast.BinOp) and isinstance(said.op, ast.Add) else said
        text = said.value if isinstance(said, ast.Constant) else None
        if getattr(called, "id", called) not in LOADS or not isinstance(text, str):
            continue
        dotted = _DOTTED.match(text).group().split(".") if text.startswith(pkg + ".") else []
        part = _part_of([piece for piece in dotted if piece], pkg, names)
        if part:
            found.append((part, node.lineno, (".".join(dotted),)))
    return found


_WRITES = re.compile(r"(?=.*[wax+])[rwaxbt+]+")  # the mode of an `open` that writes
_STANDARD = (["sys", "stdout"], ["sys", "stderr"])  # where a write is no write to a store


def _writes(tree: ast.Module) -> list[tuple[int, str]]:
    """(line, table) for each line of the file that plainly writes a file or a database:
    `.write_text` and `.write_bytes`; `open(path, mode)` and `.open(mode)` with a mode that
    writes or appends; `.dump` given what to dump and where, unless that is standard output
    or standard error, or a name the file binds to one; `.execute`, `.executemany` and
    `.executescript` of a statement that changes what is stored. A mode or a statement
    counts when it is a literal, the literal start of an f-string, or a name the file's top
    level gives one. The table is the one a statement names, once for each it names; "" for
    any other write."""
    named = {
        target.id: node.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
    }
    standard = {
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "sys"
        for alias in node.names
        if ["sys", alias.name] in _STANDARD
    }

    def is_standard(node: ast.expr) -> bool:
        chain = chain_of(node) or [""]
        return chain[:2] in _STANDARD or chain[0] in standard

    standard |= {
        target.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign) and is_standard(node.value)
        for target in node.targets
        if isinstance(target, ast.Name)
    }

    def text(node: ast.expr) -> str:
        node = named.get(node.id) if isinstance(node, ast.Name) else node
        cut = "{" if isinstance(node, ast.JoinedStr) and len(node.values) > 1 else ""
        node = node.values[0] if isinstance(node, ast.JoinedStr) and node.values else node
        said = node.value if isinstance(node, ast.Constant) else None
        return said + cut if isinstance(said, str) else ""

    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        method = isinstance(node.func, ast.Attribute)
        name = node.func.attr if method else getattr(node.func, "id", "")
        tables = [""]
        if name == "open":
            modes = node.args[0 if method else 1 :][:1]
            modes += [keyword.value for keyword in node.keywords if keyword.arg == "mode"]
            wrote = any(_WRITES.fullmatch(text(mode)) for mode in modes)
        elif name in ("execute", "executemany", "executescript"):
            said = text(node.args[0]) if method and node.args else ""
            wrote = sql.writes(said)
            tables = sql.tables(said) or tables
        elif name == "dump":
            wrote = method and len(node.args) > 1 and not is_standard(node.args[1])
        else:
            wrote = method and name in ("write_text", "write_bytes")
        if wrote:
            found += [(node.lineno, table) for table in dict.fromkeys(tables)]
    return found


# what a file's text parsed to: a tree, or the error that stopped it. A run parses a file
# once, however many passes read it, and a file whose text changes is parsed again
_PARSED: dict[bytes, ast.Module | Exception] = {}


def _parse(
    path: Path, relative: str, skipped: list[Unreadable] | None = None, part: str | None = None
) -> ast.Module | None:
    """The file's tree; None for a file that is not valid Python, such as a template, which
    is noted in `skipped` when that is given, with the `part` it is a file of."""
    source = path.read_bytes()
    if source not in _PARSED:
        try:
            _PARSED[source] = ast.parse(source.decode("utf-8"), filename=relative)
        except (SyntaxError, ValueError) as error:  # ValueError: not UTF-8, or a null byte
            _PARSED[source] = error
    parsed = _PARSED[source]
    if isinstance(parsed, Exception):
        if skipped is not None:
            skipped.append(Unreadable(relative, getattr(parsed, "lineno", None), part))
        return None
    return parsed


def _module_files(package_dir: Path, nested: set[str]) -> dict[str, tuple[Path, list[Path]]]:
    """Part name -> (its path, its files in sorted order). ROOT owns __init__ and __main__.
    A part is a file or folder directly under the package, or one of the `nested` names
    (`plugins/sync`) that exists under it. A file belongs to the deepest part it is in."""
    modules: dict[str, tuple[Path, list[Path]]] = {}
    root_files = [package_dir / n for n in ROOT_FILES if (package_dir / n).is_file()]
    if root_files:
        modules[ROOT] = (package_dir, root_files)
    for child in sorted(package_dir.iterdir()):
        if not child.name.startswith((".", "_")):
            _add_module(modules, child, child.stem if child.is_file() else child.name)
    for name in sorted(nested):
        folder = package_dir / name
        _add_module(modules, folder if folder.is_dir() else folder.with_suffix(".py"), name)
    inner = [path for name, (path, _) in modules.items() if "/" in name]
    return {
        name: (
            path,
            [f for f in files if not any(p != path and _in(f, p) and _in(p, path) for p in inner)],
        )
        for name, (path, files) in modules.items()
    }


def _in(path: Path, folder: Path) -> bool:
    return folder == path or folder in path.parents


def _add_module(modules: dict, child: Path, name: str) -> None:
    """Add the part at `child`, a file or a folder that holds source, under `name`."""
    if child.is_file() and child.suffix == ".py":
        files = [child]
    elif child.is_dir():
        files = _package_files(child)
    else:
        return
    if not files:
        return
    if name in modules:
        where = [modules[name][0], child]
        raise SeamfulError(
            f"two parts are named {name}: " + " and ".join(p.as_posix() for p in where)
        )
    modules[name] = (child, files)


def _package_files(directory: Path) -> list[Path]:
    files = []
    for path in sorted(directory.iterdir()):
        if path.is_dir() and not path.name.startswith((".", "_")):
            files += _package_files(path)
        elif path.suffix == ".py" and (path.name == "__init__.py" or not path.name.startswith("_")):
            files.append(path)
    return files


def children(folder: Path) -> list[tuple[str, str]]:
    """(part name, file or folder name) of what is directly under a folder and can be a
    part: each folder, and each source file but its `__init__.py`."""
    return [
        (child.stem, child.name)
        for child in (sorted(folder.iterdir()) if folder.is_dir() else ())
        if not child.name.startswith((".", "_")) and (child.is_dir() or child.suffix == ".py")
    ]


def source_files(start: Path) -> list[Path]:
    """The Python files at a path: the file itself, or every one under the folder."""
    if start.is_file():
        return [start] if start.suffix == ".py" else []
    return sorted(start.rglob("*.py")) if start.is_dir() else []


def _run_files(
    project_root: Path, run_parts: dict[str, str], taken: Iterable[str]
) -> dict[str, tuple[Path, list[Path]]]:
    """Part name -> (its path, its files), for each part whose code is at a path outside the
    package and exists there."""
    found = {}
    for name, relative in run_parts.items():
        if name in taken:
            raise SeamfulError(f"two parts are named {name}: one in the package, one at {relative}")
        start = project_root / relative
        if start.exists():
            found[name] = (start, source_files(start))
    # a file belongs to the deepest part it is in
    return {
        name: (
            start,
            [
                f
                for f in files
                if not any(p != start and _in(f, p) and _in(p, start) for p, _ in found.values())
            ],
        )
        for name, (start, files) in found.items()
    }


class _Package:
    """The package at `module_root` and where the parts are: `modules` those under it, ROOT
    among them, and `outside` those whose code is at a path outside it (`run_parts`: name ->
    path), each name -> (its path, its files). `nested` are the declared names of parts
    inside another part's folder. With no such package there are no parts."""

    def __init__(
        self,
        project_root: Path,
        module_root: str,
        nested: Iterable[str] = (),
        run_parts: dict[str, str] | None = None,
    ):
        self.root, self.dir = project_root, project_root / module_root
        self.name = self.dir.name
        self.modules, self.outside = {}, {}
        if self.dir.is_dir():
            self.modules = _module_files(self.dir, set(nested))
            self.outside = _run_files(project_root, run_parts or {}, self.modules)
        self.names = set(self.modules) - {ROOT}

    def files(self) -> list[tuple[str, Path, str, list[str] | None]]:
        """(part, path, the path from the project root, its package as dotted parts) for
        every file of every part: ROOT for the entry point's files; no package for a file
        of a part outside the package, whose relative imports stay outside it."""
        return [
            (
                name,
                path,
                path.relative_to(self.root).as_posix(),
                None if name in self.outside else self.base(path),
            )
            for name, (_, files) in (self.modules | self.outside).items()
            for path in files
        ]

    def base(self, path: Path) -> list[str]:
        return [self.name, *path.relative_to(self.dir).parent.parts]


def extract_python(
    project_root: Path,
    module_root: str,
    nested: Iterable[str] = (),
    run_parts: dict[str, str] | None = None,
    loader_of: Callable[[str], str] = lambda name: "",
) -> AppMap:
    """The map of the package at `module_root`; `nested` are the names of parts inside
    another part's folder; `run_parts` are the parts whose code is at a path outside the
    package: they are run, not imported, so they offer nothing and import by absolute
    name. `loader_of` gives the one part that may load a part by name, when a rule names
    one: where that part does, it uses nothing, and the map leaves the line out."""
    package = _Package(project_root, module_root, nested, run_parts)
    result = []
    skipped: list[Unreadable] = []
    for name, (part_path, files) in (package.outside | package.modules).items():
        run = name in package.outside
        trees, functions, where, writes, loads = {}, [], [], [], False
        for path in files:
            relative = path.relative_to(project_root).as_posix()
            tree = _parse(path, relative, skipped, name)
            if tree is None:
                continue
            trees[path] = tree
            functions += _functions(tree, relative)
            writes += [(relative, *write) for write in _writes(tree)]
            base = None if run else package.base(path)
            imported = _import_sites(tree, package.names, package.name, base)
            named = _named_sites(tree, package.names, package.name)
            loads = loads or any(site[0] == name for site in named)
            where += [
                Site(target, relative, line, by_name, said)
                for found, by_name in ((imported, False), (named, True))
                for target, line, said in found
                if target != name and not (by_name and loader_of(target) == name)
            ]
        top = part_path / "__init__.py" if part_path.is_dir() else part_path
        # a folder with no `__init__.py` is described by the one file directly in it
        direct = [path for path in trees if path.parent == part_path]
        described = top if top in trees or len(direct) != 1 else direct[0]
        if run:
            symbols = []
        elif name == ROOT:
            symbols = [
                symbol
                for path, tree in trees.items()
                for node in _top_level(tree)
                for symbol in _definition(
                    node.name, node, path.relative_to(project_root).as_posix()
                )
            ]
        else:
            exports = _Exports(package.dir, part_path, trees)
            symbols = exports.symbols(top, project_root) if top in trees else []
        result.append(
            Module(
                name,
                part_path.relative_to(project_root).as_posix(),
                tuple(sorted(symbols, key=lambda s: (s.file, s.line))),
                tuple(sorted({site.target for site in where})),
                len(functions),
                tuple(sorted((f for f in functions if f.stub), key=lambda s: (s.file, s.line))),
                run,
                tuple(where),
                tuple(sorted(writes)),
                _first_doc_line(trees[described]) if described in trees else "",
                loads,
            )
        )
    result.sort(key=lambda m: (m.name != ROOT, m.name))
    return AppMap(tuple(result), tuple(sorted(skipped, key=lambda s: s.file)))


def part_trees(
    project_root: Path,
    module_root: str,
    nested: Iterable[str] = (),
    run_parts: dict[str, str] | None = None,
) -> list[tuple[str, str, ast.Module, list[str] | None]]:
    """(part, file, its tree, its package as dotted parts) for every readable file of every
    part, as `_Package.files` lists them."""
    package = _Package(project_root, module_root, nested, run_parts)
    read = [(name, file, _parse(path, file), base) for name, path, file, base in package.files()]
    return [found for found in read if found[2] is not None]


def first_line(node: Function | ast.ClassDef) -> int:
    """Where a definition starts: at its first decorator."""
    return min([node.lineno, *(d.lineno for d in node.decorator_list)])


def definitions(path: Path) -> list[tuple[int, int, int]]:
    """(first line, last line, the line of its `def` or `class`) of every function and
    class of the Python file at `path`. Nothing for a file that is not valid Python."""
    tree = _parse(path, path.as_posix())
    return [
        (first_line(node), node.end_lineno or node.lineno, node.lineno)
        for node in (ast.walk(tree) if tree else ())
        if isinstance(node, Function | ast.ClassDef)
    ]


def _names_in(tree: ast.AST, imports: bool = True) -> Counter[str]:
    """How often a file, or a definition, mentions each name: as a name, as an attribute and,
    with `imports`, as a name it imports."""
    found: Counter[str] = Counter()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            found[node.id] += 1
        elif isinstance(node, ast.Attribute):
            found[node.attr] += 1
        elif imports and isinstance(node, ast.ImportFrom):
            found.update(alias.name for alias in node.names)
    return found


def _annotated(node: Function) -> set[str]:
    """The names in a function's parameter and return annotations, at any depth
    (`list[Task]`, `Task | None`), also when one is written as a string."""
    args = node.args
    every = [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]
    annotations = [a.annotation for a in every if a is not None and a.annotation is not None]
    annotations += [node.returns] if node.returns is not None else []
    found: set[str] = set()
    while annotations:
        for inner in ast.walk(annotations.pop()):
            if isinstance(inner, ast.Name):
                found.add(inner.id)
            elif isinstance(inner, ast.Attribute):
                found.add(inner.attr)
            elif isinstance(inner, ast.Constant) and isinstance(inner.value, str):
                try:
                    annotations.append(ast.parse(inner.value, mode="eval").body)
                except SyntaxError:
                    continue
    return found


def _in_signatures(module: Module, trees: dict[str, ast.Module]) -> set[str]:
    """The names in the signatures of the functions and methods the module exports."""
    exported = {(s.file, s.line) for s in module.symbols if s.kind in ("function", "method")}
    found: set[str] = set()
    for file, tree in trees.items():
        for node in ast.walk(tree):
            if isinstance(node, Function) and (file, node.lineno) in exported:
                found |= _annotated(node)
    return found


def export_uses(
    project_root: Path,
    module_root: str,
    test_dirs: list[str],
    app_map: AppMap,
    nested: Iterable[str] = (),
    run_parts: dict[str, str] | None = None,
) -> dict[tuple[str, str], Use]:
    """(module, name) -> who mentions it, for each exported function and class of the map's
    modules that can be imported. A file outside a module mentions the module's names when
    it imports the module: the other modules, the entry point, the parts outside the package,
    and the test files under `test_dirs`. A module that one of the first three loads by
    name: all it offers is in use. Inside the module, a name is
    mentioned when a file uses it outside its own definition; importing it to offer it is
    not a use."""
    package = _Package(project_root, module_root, nested, run_parts)
    names = package.names
    files = [(owner, path, base) for owner, path, _, base in package.files()]
    tests = {
        path
        for folder in test_dirs
        if (project_root / folder).is_dir()
        for path in (project_root / folder).rglob("*.py")
    }
    files += [(None, path, [package.name]) for path in sorted(tests)]
    sites: dict[str, list] = {}  # a file of a part -> where it imports or names another
    for module in app_map.modules:
        for site in module.sites:
            sites.setdefault(site.file, []).append(site)
    by_parts: dict[str, set[str]] = {name: set() for name in names}
    by_tests: dict[str, set[str]] = {name: set() for name in names}
    own: dict[str, dict[str, ast.Module]] = {name: {} for name in names}
    loaded: set[str] = set()  # parts another part loads by name: all they offer is in use
    for owner, path, base in files:
        relative = path.relative_to(project_root).as_posix()
        tree = _parse(path, relative)
        if tree is None:
            continue
        if owner in own:
            own[owner][relative] = tree
        if path in tests:
            imported = _imported(tree, names, package.name, base) - {owner}
        else:  # the map has read its imports already
            imported = {site.target for site in sites.get(relative, []) if not site.named}
            loaded |= {site.target for site in sites.get(relative, []) if site.named}
        if imported:
            mentioned = set(_names_in(tree))
            for name in imported:
                (by_tests if path in tests else by_parts)[name] |= mentioned
    found = {}
    for module in app_map.modules:
        if module.name not in own or module.run:
            continue
        inside: Counter[str] = Counter()
        for tree in own[module.name].values():
            inside += _names_in(tree, imports=False)
        in_signatures = _in_signatures(module, own[module.name])
        for symbol in module.symbols:
            if symbol.kind not in ("function", "class"):
                continue
            definition = next(
                (
                    node
                    for node in own[module.name][symbol.file].body
                    if isinstance(node, Function | ast.ClassDef) and node.lineno == symbol.line
                ),
                None,
            )
            defined_as = definition.name if definition else symbol.name
            within = _names_in(definition, imports=False)[defined_as] if definition else 0
            found[(module.name, symbol.name)] = Use(
                symbol.name in by_parts[module.name] or module.name in loaded,
                inside[defined_as] > within,
                symbol.name in by_tests[module.name],
                symbol.kind == "class" and defined_as in in_signatures,
            )
    return found


def tests_importing(
    project_root: Path, module_root: str, test_dirs: list[str], nested: Iterable[str] = ()
) -> dict[str, list[str]]:
    """Part -> the test files under `test_dirs` that import it, by path."""
    package = _Package(project_root, module_root, nested)
    found: dict[str, list[str]] = {}
    for path in sorted({p for folder in test_dirs for p in source_files(project_root / folder)}):
        relative = path.relative_to(project_root).as_posix()
        tree = _parse(path, relative)
        parts = _imported(tree, package.names, package.name, None) if tree else ()
        for part in parts:
            found.setdefault(part, []).append(relative)
    return found


def _private(name: str) -> bool:
    return name.startswith("_") and not (name.startswith("__") and name.endswith("__"))


def bound_by(nodes: Iterable[ast.AST], base: list[str] | None) -> dict[str, tuple[str, ...]]:
    """What the imports among these nodes bind: name -> the dotted path it is. `base` is the
    file's package, as `imported_from` takes it."""
    bound = {}
    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                path = tuple(alias.name.split("."))
                bound[alias.asname or path[0]] = path if alias.asname else path[:1]
        elif isinstance(node, ast.ImportFrom):
            source = imported_from(node, base)
            for alias in node.names if source is not None else []:
                bound[alias.asname or alias.name] = (*source, alias.name)
    return bound


def chain_of(node: ast.expr) -> list[str] | None:
    """`a.b.c` as its names; None for anything that is not names joined by dots."""
    names = []
    while isinstance(node, ast.Attribute):
        names.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    return [node.id, *reversed(names)]


def _privates(tree: ast.Module) -> set[str]:
    """The private names a file defines: its functions and classes, the names it assigns,
    and the attributes it sets on `self` or `cls`."""
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, Function | ast.ClassDef):
            found.add(node.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            found.add(node.id)
        elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
            found.update([node.attr] if chain_of(node.value) in (["self"], ["cls"]) else [])
    return {name for name in found if _private(name)}


def private_reaches(
    project_root: Path,
    module_root: str,
    nested: Iterable[str] = (),
    run_parts: dict[str, str] | None = None,
    test_dirs: Iterable[str] = (),
) -> list[Reach]:
    """Where a module's file, the entry point, a part outside the package, or a test file
    under `test_dirs` (its source is None) names a private name of another module of the
    package: it imports `_name` from that module or a file inside it, or reads or writes
    `alias._name` where an import anywhere in the file bound `alias` to that module or a
    file inside it; or it reads or writes `anything._name`, not on `self` or `cls`, where
    `_name` is a private name that exactly one of the modules the file imports defines, and
    its own does not: the type of an object is not guessed. `__dunder__` names are not
    private. By (file, line)."""
    package = _Package(project_root, module_root, nested, run_parts)

    def is_module(dotted: list[str]) -> bool:
        inside = package.dir.joinpath(*dotted[1:])
        return inside.is_dir() or inside.with_name(inside.name + ".py").is_file()

    files = package.files()
    for folder in test_dirs:
        tests = source_files(project_root / folder)
        files += [(None, path, path.relative_to(project_root).as_posix(), None) for path in tests]
    read = [(*file, _parse(file[1], file[2])) for file in files]
    defined: dict[str | None, set[str]] = {}
    for owner, _, _, _, tree in read:
        defined.setdefault(owner, set()).update(_privates(tree) if tree else ())
    found = []
    for owner, _, relative, level_base, tree in read:
        if tree is None:
            continue
        nodes = list(ast.walk(tree))
        bound = bound_by(nodes, level_base)
        reached: list[tuple[list[str], str, int]] = [
            (base, alias.name, alias.lineno)
            for node in nodes
            if isinstance(node, ast.ImportFrom)
            and (base := imported_from(node, level_base)) is not None
            for alias in node.names
            if _private(alias.name)
        ]
        used = {_part_of(list(path), package.name, package.names) for path in bound.values()}
        for node in nodes:  # once every import of the file is known
            if not isinstance(node, ast.Attribute) or not _private(node.attr):
                continue
            chain = chain_of(node.value)
            dotted = [*bound[chain[0]], *chain[1:]] if chain and chain[0] in bound else None
            if dotted is None or not is_module(dotted):
                own = chain in (["self"], ["cls"]) or node.attr in defined[owner]
                holders = [p for p in used - {owner, None} if node.attr in defined[p]]
                if own or len(holders) != 1:
                    continue
                dotted = [package.name, *holders[0].split("/")]
            reached.append((dotted, node.attr, node.lineno))
        for dotted, name, line in reached:
            target = _part_of(dotted, package.name, package.names)
            if target is not None and target != owner:
                found.append(Reach(owner, target, name, relative, line))
    return sorted(found, key=lambda r: (r.file, r.line, r.name))


def imported_packages(project_root: Path, files: Iterable[Path]) -> set[str]:
    """The top-level names of everything these source files import. A file that is not
    valid Python imports nothing."""
    found = set()
    trees = [_parse(path, path.relative_to(project_root).as_posix()) for path in sorted(set(files))]
    for tree in filter(None, trees):
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                found.add(node.module.split(".")[0])
    return found | _installed_as(project_root, found)


def _installed_as(project_root: Path, names: set[str]) -> set[str]:
    """The packages in the project's `.venv` that give one of these import names under
    another name (Pillow gives PIL), as their `top_level.txt` says."""
    given = set()
    for listed in project_root.glob(".venv/lib/python*/site-packages/*.dist-info/top_level.txt"):
        if names & set(listed.read_text().split()):
            given.add(listed.parent.name.partition("-")[0])
    return given


def comments(text: str) -> list[tuple[int, bool, str]] | None:
    """(line, whether it is alone on its line, the comment from its marker on) for each
    comment, as the language reads them; None for text that is not Python after all."""
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError):
        return None
    return [
        (token.start[0], not token.line[: token.start[1]].strip(), token.string)
        for token in tokens
        if token.type == tokenize.COMMENT
    ]


def parameters(signature: str) -> dict[str, str] | None:
    """Parameter name -> the parameter as it is written, and `->` -> what the function
    returns; None for what is not a whole signature, as an entry's `(…)` is not."""
    try:
        node = ast.parse(f"def f{signature}: ...").body[0]
    except SyntaxError:
        return None
    args = node.args
    positional = [*args.posonlyargs, *args.args]
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    pairs = [*zip(positional, defaults, strict=True)]
    pairs += zip(args.kwonlyargs, args.kw_defaults, strict=True)
    found = {arg.arg: param(arg, default) for arg, default in pairs}
    for prefix, arg in (("*", args.vararg), ("**", args.kwarg)):
        if arg is not None:
            found[arg.arg] = param(arg, None, prefix)
    return found | {"->": ast.unparse(node.returns) if node.returns else "nothing"}


def started_by(target: str, layout: dict, app_map: AppMap) -> str | None:
    """The part a command's target starts (`pantry.cli:main`): the deepest part whose dotted
    name it starts with; None for the entry point or another package."""
    package = PurePosixPath(layout["module_root"])
    homes = {}  # a part's dotted name, as parts -> the part
    for part in app_map.modules:
        if part.name != ROOT and not part.run:
            inside = PurePosixPath(part.path).relative_to(package).with_suffix("").parts
            homes[(package.name, *inside)] = part.name
    dotted = tuple(target.partition(":")[0].strip().split("."))
    inside = [home for home in homes if dotted[: len(home)] == home]
    # the deepest: a part inside another before the one that holds it
    return homes[max(inside, key=len)] if inside else None


def _docstring(purpose: str) -> str:
    escaped = purpose.replace("\\", "\\\\").replace('"', '\\"')
    return f'"""{escaped}"""\n'


class Python:
    """The Python language: a part is a module or package under `src/<package>`; it offers
    its top-level names or its `__all__`; `_name` is private to its part."""

    name = "python"
    title = "Python"
    described_by = "docstring"
    suffixes = (".py",)
    test_marker = "`def test_`"

    def extract(self, tree: Tree) -> AppMap:
        return extract_python(
            tree.root, tree.module_root, tree.nested, tree.run_parts, tree.loader_of
        )

    def export_uses(self, tree: Tree, app_map: AppMap) -> dict[tuple[str, str], Use]:
        return export_uses(
            tree.root, tree.module_root, tree.test_dirs, app_map, tree.nested, tree.run_parts
        )

    def tests_importing(self, tree: Tree) -> dict[str, list[str]]:
        return tests_importing(tree.root, tree.module_root, tree.test_dirs, tree.nested)

    def private_reaches(self, tree: Tree) -> list[Reach]:
        return private_reaches(
            tree.root, tree.module_root, tree.nested, tree.run_parts, tree.test_dirs
        )

    def imported_packages(self, root: Path, files: list[Path]) -> set[str]:
        return imported_packages(root, files)

    def imported_as(self, dependency: str) -> str:
        return dependency.replace("-", "_")

    def settings(self, file: str, read) -> dict | None:
        return None

    def children(self, folder: Path) -> list[tuple[str, str]]:
        return children(folder)

    def source_files(self, start: Path) -> list[Path]:
        return source_files(start)

    def is_source(self, path: str) -> bool:
        return path.endswith(".py")

    def comments(self, text: str) -> list[tuple[int, bool, str]] | None:
        return comments(text)

    def definitions(self, path: Path) -> list[tuple[int, int, int]]:
        return definitions(path)

    def entries(self, root: Path, manifest, pointers: list) -> list[dict]:
        from seamful.extract import python_calls

        return python_calls.entries(root, manifest, pointers)

    def started(self, root: Path, layout: dict, app_map: AppMap) -> dict[str, list[str]]:
        from seamful import started, weight

        found: dict[str, list[str]] = {}
        for name, target in started.commands(weight.reader(root), layout).items():
            part = started_by(target, layout, app_map)
            if part:
                found.setdefault(part, []).append(started.command(name))
        return found

    def use_test(self, folder: str, use: str) -> str:
        return f"{folder.rstrip('/')}/test_{use.replace('-', '_')}.py"

    def holds_test(self, text: str) -> bool:
        return "def test_" in text

    def new_part(self, tree: Tree, name: str, purpose: str) -> dict[str, str]:
        files = {f"{name}.py": _docstring(purpose)}
        if "/" in name:  # a part inside another: the folder that holds it is a package
            files[f"{name.rpartition('/')[0]}/__init__.py"] = ""
        return files

    def parameters(self, signature: str) -> dict[str, str] | None:
        return parameters(signature)

    def follower(self, root: Path, manifest):
        from seamful.extract import python_calls

        code = python_calls.Code(root, manifest)
        return lambda pointers, use: python_calls.draft(code, pointers, use)


LANGUAGE = Python()
