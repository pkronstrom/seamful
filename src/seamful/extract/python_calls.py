"""What the tool drafts from Python code without judgment: the functions where something
outside starts the app, and the path of a use case through the parts, found by following
direct calls from where it enters.

A call is followed when its name resolves through the file's imports to a function or class
of the app. A call through an object (`service.add()`), or through a name built at run
time, is not followed: the draft counts those and says so.

Only code that runs is followed. The body of a function or class defined inside another
runs when the code around it names it: calls it, returns it or hands it on. A lambda runs
where it is written. An import inside a function binds its name in that function and in
what is defined inside it, and nowhere else.
"""

import ast
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from seamful import bones, started, weight
from seamful.appmap import ROOT
from seamful.drafts import Draft
from seamful.errors import SeamfulError
from seamful.extract import tree_of
from seamful.extract.python import Function, bound_by, chain_of, first_line, part_trees

MAX_DEPTH = 8
Definition = Function | ast.ClassDef


@dataclass
class Unit:
    """One Python file of a part, as the calls in it are resolved."""

    part: str  # the part's name; `entry` for the entry point
    file: str  # relative to the project root, posix
    tree: ast.Module
    base: list[str] | None  # its package, as dotted parts; None outside the package
    dotted: tuple[str, ...] | None  # its module name, as parts; None outside the package
    defs: dict[str, Definition] = field(default_factory=dict)  # its top-level definitions
    # what the imports outside its functions bind: name -> the dotted path it is
    bound: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # the names a framework's object can have here: those the file assigns, at the top level
    # or in a function (`app = typer.Typer()`), and those it imports from the app's own package
    own: set[str] = field(default_factory=set)
    # the calls that may hand a function to a framework: a statement at the top level, or
    # anywhere a statement that calls what another call gave, as `app.command()(run)` does
    bare: list[ast.Call] = field(default_factory=list)


class Code:
    """Every Python file of the app's parts, for following a name to its definition."""

    def __init__(self, root: Path, manifest):
        self.units: list[Unit] = []
        where = tree_of(root, manifest)
        trees = part_trees(root, where.module_root, where.nested, where.run_parts) if where else []
        package = next((base[0] for _, _, _, base in trees if base), None)
        for part, file, tree, base in trees:
            dotted = None
            if base is not None:
                stem = Path(file).stem
                dotted = tuple(base) if stem == "__init__" else (*base, stem)
            unit = Unit(bones.ENTRY if part == ROOT else part, file, tree, base, dotted)
            unit.defs = {n.name: n for n in tree.body if isinstance(n, Definition)}
            unit.bound = bound_by(_running(tree.body)[0], base)
            unit.own = {name for name, path in unit.bound.items() if path[0] == package}
            top = set(map(id, tree.body))
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign | ast.AnnAssign):
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    unit.own |= {target.id for target in targets if isinstance(target, ast.Name)}
                if isinstance(node, ast.Expr) and isinstance(call := node.value, ast.Call):
                    if isinstance(call.func, ast.Call) or id(node) in top:
                        unit.bare.append(call)
            self.units.append(unit)
        self.by_module = {unit.dotted: unit for unit in self.units if unit.dotted}
        self.by_file = {unit.file: unit for unit in self.units}

    def resolve(
        self, dotted: tuple[str, ...], seen: set | None = None
    ) -> tuple[Unit, Definition, ast.ClassDef | None] | None:
        """The definition a dotted name is: (its file, the function or class, and for a
        method its class). None for anything that is not a definition of the app."""
        seen = set() if seen is None else seen
        if dotted in seen:
            return None
        seen.add(dotted)
        for cut in range(len(dotted) - 1, 0, -1):
            unit = self.by_module.get(dotted[:cut])
            if unit is None:
                continue
            name, rest = dotted[cut], dotted[cut + 1 :]
            if name in unit.defs:
                return _member(unit, unit.defs[name], rest)
            if name in unit.bound:  # offered on from another file
                return self.resolve((*unit.bound[name], *rest), seen)
            return None
        return None


def _running(body: Iterable[ast.AST]) -> tuple[list[ast.AST], dict[str, Definition]]:
    """What runs when these statements do, in the order `ast.walk` meets it, and the
    functions and classes defined among them, by name: the body of one runs only when it is
    called, so it is left out."""
    running, defined, following = [], {}, deque(body)
    while following:
        node = following.popleft()
        if isinstance(node, Definition):
            defined[node.name] = node
        else:
            running.append(node)
            following.extend(ast.iter_child_nodes(node))
    return running, defined


def _member(
    unit: Unit, node: Definition, rest: tuple[str, ...]
) -> tuple[Unit, Definition, ast.ClassDef | None] | None:
    if not rest:
        return unit, node, None
    if len(rest) == 1 and isinstance(node, ast.ClassDef):
        method = _method(node, rest[0])
        return (unit, method, node) if method else None
    return None


def _method(cls: ast.ClassDef, name: str) -> Function | None:
    return next((n for n in cls.body if isinstance(n, Function) and n.name == name), None)


# ---------- entries ----------


def _attribute(target: ast.expr, unit: Unit) -> str | None:
    """`app.get`, as it is written: an attribute of a name of the file's `own`. None for
    anything else, such as `tenacity.retry` or `pytest.fixture`: a module that is imported
    from outside the app registers nothing with the app."""
    chain = chain_of(target) if isinstance(target, ast.Attribute) else None
    return ".".join(chain) if chain and chain[0] in unit.own else None


def _decorated(node: Function, unit: Unit) -> str | None:
    """How a framework is told to call this function: its first decorator that is an
    attribute, or a call of one (`@app.get("/x")`, `@mcp.tool()`, `@cli.command`), as it is
    written."""
    for decorator in node.decorator_list:
        called = isinstance(decorator, ast.Call)
        name = _attribute(decorator.func if called else decorator, unit)
        if name:
            return f"@{name}{'()' if called else ''}"
    return None


def _registered(call: ast.Call, unit: Unit) -> list[tuple[Function, str]]:
    """The top-level functions of this file that one of its `bare` calls hands to a
    framework by name, each with how: the call is of an attribute, or of what a call of one
    gave (`app.add_command(run)`, `app.command()(run)`), of a name of the file's `own`."""
    made = isinstance(call.func, ast.Call)
    name = _attribute(call.func.func if made else call.func, unit)
    given = [*call.args, *(keyword.value for keyword in call.keywords)] if name else []
    return [
        (unit.defs[arg.id], f"{name}{'()' if made else ''}({arg.id})")
        for arg in given
        if isinstance(arg, ast.Name) and isinstance(unit.defs.get(arg.id), Function)
    ]


MAIN_GUARD = {ast.dump(ast.Name("__name__", ast.Load())), ast.dump(ast.Constant("__main__"))}


def _script_calls(unit: Unit) -> list[ast.Call]:
    """The calls under `if __name__ == "__main__":` at the top level of a file, with the
    two sides in either order."""
    found = []
    for node in unit.tree.body:
        test = node.test if isinstance(node, ast.If) else None
        if not isinstance(test, ast.Compare) or not isinstance(test.ops[0], ast.Eq):
            continue
        sides = {ast.dump(side) for side in (test.left, *test.comparators)}
        if sides == MAIN_GUARD:
            found += [c for c in _running(node.body)[0] if isinstance(c, ast.Call)]
    return found


def entries(root: Path, manifest, pointers: list) -> list[dict]:
    """{part, name, file, line, how, uses, no_use} for each function where something outside
    starts the app: what the layout's entry points run, what is called under `if __name__ ==
    "__main__":`, and each top-level function a framework is told to call: by a decorator,
    or by a call in its file that registers it by name (`Unit.bare`).
    `uses` are the use cases of the `seam: use` pointers it carries. It has `no_use`
    when it is a function that carries none, calls no function that carries one nor an
    object its file makes beside one, and is called by none in its file. By file and line."""
    code = Code(root, manifest)
    found: dict[tuple[str, int], dict] = {}
    marked = {(p.file, line) for p in pointers if p.kind == "use" for line in p.inside}

    def calls(node: Definition) -> list[ast.Call]:
        return [inner for inner in ast.walk(node) if isinstance(inner, ast.Call)]

    def leads(unit: Unit, call: ast.Call, made: set[str]) -> bool:
        """Whether the call is of a function that carries a use case, or of an object the
        file makes beside one."""
        to = _resolve_call(code, unit, call, None, {})
        named = isinstance(call.func, ast.Name) and call.func.id in made
        return named or (to is not None and (to[0].file, to[1].lineno) in marked)

    def add(unit: Unit, name: str, line: int, how: str, node: Definition | None) -> None:
        if (unit.file, line) in found:
            return
        carried = [
            p.name
            for p in pointers
            if p.kind == "use" and p.file == unit.file and node and node.lineno in p.inside
        ]
        near = [d for d in unit.defs.values() if node and (unit.file, d.lineno) in marked]
        made = [n.targets for n in unit.tree.body if isinstance(n, ast.Assign) and near]
        made = {target.id for targets in made for target in targets if isinstance(target, ast.Name)}
        alone = bool(node) and not carried and not any(leads(unit, c, made) for c in calls(node))
        alone = alone and not any(chain_of(c.func) == [name] for d in near for c in calls(d))
        entry = {"part": unit.part, "name": name, "file": unit.file, "line": line, "how": how}
        entry |= {"uses": list(dict.fromkeys(carried)), "no_use": alone}
        found[(unit.file, line)] = entry

    layout = manifest.layout()
    for command, target in started.commands(weight.reader(root), layout).items():
        module, _, name = target.partition(":")
        dotted = (*module.strip().split("."), *name.strip().split("."))
        how = started.command(command)
        resolved = code.resolve(dotted)
        unit = code.by_module.get(tuple(module.strip().split(".")))
        if resolved:
            add(resolved[0], resolved[1].name, resolved[1].lineno, how, resolved[1])
        elif unit and name:  # an object, such as an app that a framework runs
            line = next(
                (
                    node.lineno
                    for node in unit.tree.body
                    if isinstance(node, ast.Assign | ast.AnnAssign)
                    for t in (node.targets if isinstance(node, ast.Assign) else [node.target])
                    if isinstance(t, ast.Name) and t.id == name.strip()
                ),
                1,
            )
            add(unit, name.strip(), line, how, None)
    for unit in code.units:
        for node in unit.tree.body:
            how = _decorated(node, unit) if isinstance(node, Function) else None
            if how:
                add(unit, node.name, node.lineno, how, node)
        for call in unit.bare:
            for target, how in _registered(call, unit):
                add(unit, target.name, target.lineno, how, target)
        for call in _script_calls(unit):
            resolved = _resolve_call(code, unit, call, None, {})
            if resolved and isinstance(resolved[1], Function):
                where = "" if resolved[0] is unit else f" ({unit.file})"
                how = f"called when run as a script{where}"
                add(resolved[0], resolved[1].name, resolved[1].lineno, how, resolved[1])
    return [found[key] for key in sorted(found)]


# ---------- the path of a use case ----------


Local = dict[str, tuple[str, ...] | Definition]  # what a function's own names are


def _resolve_call(
    code: Code, unit: Unit, call: ast.Call, cls: ast.ClassDef | None, local: Local
) -> tuple[Unit, Definition, ast.ClassDef | None] | None:
    """The definition of the app that a call runs; None when it is none, or cannot be told.
    `local` are the names of the functions the call is in: what they import and define."""
    chain = chain_of(call.func)
    if chain is None:
        return None
    if chain[0] == "self" and cls is not None and len(chain) == 2:
        method = _method(cls, chain[1])
        return (unit, method, cls) if method else None
    known = local.get(chain[0]) or unit.defs.get(chain[0]) or unit.bound.get(chain[0])
    if isinstance(known, tuple):
        return code.resolve((*known, *chain[1:]))
    return _member(unit, known, chain[1:]) if known else None


def _through_an_object(unit: Unit, call: ast.Call, cls: ast.ClassDef | None, local: Local) -> bool:
    """Whether a call that was not followed goes through an object or a name built at run
    time, as far as can be told: a method of something that is no import and no definition
    of the file, or a call of what another call or a subscript gave."""
    if isinstance(call.func, ast.Name):
        return False  # a builtin, a parameter or a local name: nothing to follow
    chain = chain_of(call.func)
    if chain is None:
        return True
    if chain[0] == "self" and cls is not None and len(chain) == 2:
        return False
    return not any(chain[0] in names for names in (local, unit.bound, unit.defs))


def _entry_node(unit: Unit, line: int) -> tuple[ast.AST, ast.ClassDef | None, Function | None]:
    """What a `use` pointer about `line` marks: (what to follow, its class if it is in a
    method, the function it is in). On a function's first lines, down to its `def`, it is
    the function; on a statement, that statement."""
    inside: Function | None = None
    cls: ast.ClassDef | None = None
    for node in ast.walk(unit.tree):
        if isinstance(node, ast.ClassDef) and first_line(node) <= line <= (node.end_lineno or line):
            if any(isinstance(n, Function) and _within(n, line) for n in node.body):
                cls = node
        if isinstance(node, Function) and _within(node, line):
            if inside is None or node.lineno >= inside.lineno:
                inside = node
    if inside is not None and line <= inside.lineno:
        return inside, cls, inside
    scope = inside or unit.tree
    statement = next(
        (n for n in ast.walk(scope) if isinstance(n, ast.stmt) and n.lineno == line), None
    )
    return statement or scope, cls, inside


def _within(node: Definition, line: int) -> bool:
    return first_line(node) <= line <= (node.end_lineno or node.lineno)


def draft(code: Code, pointers: list, use: str) -> Draft:
    """The path of a use case through the parts, from each `seam: use` pointer that names
    it: every first step from one part into another is a hop, in the order met, to a depth
    of `MAX_DEPTH` calls; a `seam: writes` pointer in code that is reached adds what it
    names to what the use case stores. A pointer on a class enters each of its methods."""
    starts = [p for p in pointers if p.kind == "use" and p.name == use and p.file in code.by_file]
    if not starts:
        raise SeamfulError(
            f"use case {use} has no `seam: use {use}` pointer in a part: put one on the "
            "function where it enters the code"
        )
    found = Draft()
    writes = [p for p in pointers if p.kind == "writes"]
    seen: set[tuple[str, int]] = set()

    def hop(source: str, target: str) -> None:
        if source != target and (source, target) not in found.hops:
            found.hops.append((source, target))

    def follow(
        unit: Unit, node: ast.AST, cls: ast.ClassDef | None, depth: int, around: Local
    ) -> None:
        first, last = getattr(node, "lineno", 1), getattr(node, "end_lineno", None) or 10**9
        if isinstance(node, ast.ClassDef):
            body = [s for n in node.body for s in (n.body if isinstance(n, Function) else [n])]
        elif isinstance(node, Function):
            body = node.body
        elif isinstance(node, ast.If):  # what follows `else` is another case
            body = [node.test, *node.body]
        else:
            body = [node]
        if isinstance(node, Definition):
            first = first_line(node)
        running, defined = _running(body)
        local = around | bound_by(running, unit.base) | defined
        for pointer in writes:
            inner = any(_within(inside, pointer.line) for inside in defined.values())
            if pointer.file == unit.file and first <= pointer.line <= last and not inner:
                found.stores += [pointer.name] if pointer.name not in found.stores else []
        for met in running:
            if isinstance(met, ast.Call):
                resolved = _resolve_call(code, unit, met, cls, local)
                if resolved is None:
                    found.not_followed += _through_an_object(unit, met, cls, local)
                    continue
            elif isinstance(met, ast.Name) and isinstance(local.get(met.id), Definition):
                resolved = unit, local[met.id], None  # named: called, returned or handed on
            else:
                continue
            to, target, owner = resolved
            hop(unit.part, to.part)
            # what is defined in a function has the names of that function, and its `self`
            inside = to is unit and any(target is known for known in local.values())
            if isinstance(target, ast.ClassDef):  # making one runs its __init__
                owner, target = target, _method(target, "__init__")
            if target is None or depth >= MAX_DEPTH or (to.file, target.lineno) in seen:
                continue
            seen.add((to.file, target.lineno))
            around_it = local if inside else {}
            follow(to, target, owner or (cls if inside else None), depth + 1, around_it)

    for pointer in starts:
        unit = code.by_file[pointer.file]
        node, cls, function = _entry_node(unit, pointer.line)
        name = function.name if function else "(the file itself)"
        found.entries.append({"name": name, "file": unit.file, "line": pointer.line})
        if unit.part != bones.ENTRY:
            hop(bones.ENTRY, unit.part)
        if isinstance(node, Function):
            seen.add((unit.file, node.lineno))
        follow(unit, node, cls, 1, {})
    return found
