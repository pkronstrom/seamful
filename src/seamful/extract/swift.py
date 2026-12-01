"""Reading Swift with tree-sitter. A part is a SwiftPM target, named by its module
(`RunletEngine`), in the package graph the layout's `package_file` starts: that manifest and
every one its `.package(path:)` dependencies lead to. The Swift files in no package's
folder, and those of each executable target, are the entry point. A part offers its
`public` and `open` names; a `@testable import` that uses an `internal` one is a private
reach, but from the part's own test target."""

import os
from dataclasses import dataclass

import tree_sitter_swift
from tree_sitter import Node

from seamful.extract import sitter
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


def _manifest(text: str, file: str) -> Package:
    """What a manifest declares, as written: the targets and the packages it depends on.
    A target whose name, path or files are not written plainly carries its problem."""
    root = SYNTAX.parser.parse(text.encode("utf-8")).root_node
    folder = os.path.dirname(file)
    targets, local, remote = [], [], []
    for call in (n for n in _nodes(root) if n.type == "call_expression"):
        called = _called(call)
        if called in KINDS:
            targets.append(_target(call, called))
        elif called == "package":
            given = _arguments(call)
            path, url = _literal(given.get("path")), _literal(given.get("url"))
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
    needed = set()
    for target in (t for p in packages for t in p.targets if t.kind != "testTarget"):
        needed |= {product.partition(":")[2] for product in target.products}
        needed |= set(target.locals)
    return {"targets": sorted(targets), "dependencies": sorted(needed - targets)}
