# Reading Swift Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** seamful reads Swift (SwiftPM targets as parts) well enough to adopt runlet with the skill only.

**Architecture:** A new tree-sitter reader `src/seamful/extract/swift.py` built on `sitter` the way
`go.py` is, a `swift` language recipe in the bank, and one shared change in `sitter.Syntax`: a file
whose parse errors all sit inside bodies (and miss no `}`) is read, and listed as read around an error.

**Tech Stack:** Python 3.11+, tree-sitter 0.26, `tree-sitter-swift` 0.7.4, pytest, ruff.

**Spec:** `docs/plans/2026-12-01-swift-reader-design.md` — read it first; this plan only adds the
decisions it leaves to implementation.

## Global Constraints

- Before 1.0 there is no backwards compatibility: no aliases, shims or leftovers (AGENTS.md).
- No task refs in commits or docs (AGENTS.md).
- Code reads like `go.py`: module docstring says what a part is; `# ---------- section ----------`
  dividers; short docstrings in the project's plain-English voice; private helpers `_name`.
- Reading needs no Swift toolchain. Only literal manifest declarations are read; nothing is guessed.
- Lines ≤ 100 (ruff). Run `uv run ruff check . && uv run ruff format --check .` and `uv run pytest -q`
  before each commit.
- Swift body nodes: `function_body`, `computed_property`, `lambda_literal`. Go and Rust: `block`.
  TypeScript (both grammars): `statement_block`.
- Skipped folders when walking Swift: dot folders (already skipped by `sitter.walk`), `.build`,
  `SourcePackages`, `DerivedData`.
- A test path: any folder segment named `Tests` or ending in `Tests`.

## Review Focus

1. A manifest written with trailing closures, `let` constants or string interpolation in a target
   name (`.target(name: "\(prefix)Core")`) — expected: that target is `unreadable` on its manifest
   line with the target as its part; the rest of the package still reads. Pinned in Task 2.
2. A `.package(path:)` that points at a folder with no `Package.swift` (moved, not yet checked out)
   — expected: that package is skipped, the graph still loads, no crash. Pinned in Task 2.
3. Two packages in one graph declaring a target of the same name — expected: the existing
   `two parts are named …` error from `sitter.Parts.add`, naming both folders. Pinned in Task 3.
4. A file importing two parts that both offer `Item` — expected: the name is taken from each (spec).
   Pinned in Task 4.
5. A Swift file in a package folder outside every target (a stray `Scripts/gen.swift` beside
   `Package.swift`) — expected: no part's and not the entry point's. Pinned in Task 3.

---

### Task 1: Read around a parse error inside a body (shared)

**Files:**
- Modify: `src/seamful/appmap.py` (`Unreadable`, `AppMap`)
- Modify: `src/seamful/extract/sitter.py` (`Syntax.__init__`, `Syntax.parse`, `app_map`)
- Modify: `src/seamful/extract/go.py:22`, `src/seamful/extract/rust.py:27`,
  `src/seamful/extract/typescript.py:34-37` (pass `bodies`)
- Modify: `src/seamful/overview.py:221-223` (data key), `src/seamful/mapview.py` (line),
  `src/seamful/commands/map.py:65` (print it)
- Test: `tests/test_go.py`, `tests/test_rust.py`, `tests/test_typescript.py`

**Interfaces:**
- Produces: `sitter.Syntax(name: str, grammar, bodies: tuple[str, ...])` — `bodies` required.
- Produces: `Unreadable.read: bool = False` — True: the file was read around the error at `line`.
- Produces: `AppMap.read_around: tuple[Unreadable, ...] = ()`, by file. `sitter.app_map(found,
  skipped)` splits `skipped` by `.read` into `unreadable` and `read_around`; readers keep passing one
  list, unchanged.
- Produces: overview data key `"read_around": [{"file", "line", "part"}]`; `mapview.read_around(data)
  -> list[str]`, one line each: `  Read around a parse error: <file> line <n> (<part>).`

- [ ] **Step 1: Write the failing tests** (one per grammar, in each reader's test file)

```python
# tests/test_go.py
def test_an_error_inside_a_body_is_read_around(app):
    write(app, "store/odd.go", "package store\n\nfunc Odd() {\n\tx := (\n}\n\nfunc Even() {}\n")
    found = go.extract(Tree(app, LAYOUT))
    assert found.unreadable == ()
    assert [(u.file, u.line, u.part) for u in found.read_around] == [("store/odd.go", 4, "store")]
    assert {"Odd", "Even"} <= {s.name for s in found.module("store").symbols}

def test_a_body_that_swallows_a_declaration_is_unreadable(app):
    write(app, "store/odd.go", "package store\n\nfunc Start() {\nfunc Exported(x int) {}\n")
    found = go.extract(Tree(app, LAYOUT))
    assert [(u.file, u.part) for u in found.unreadable] == [("store/odd.go", "store")]
    assert found.read_around == ()
```

Same pair in `tests/test_rust.py` (a `fn` with `let x = (;` inside its block; and an unclosed `fn`
body followed by `pub fn`) and `tests/test_typescript.py` (`const x = (` inside a function's block;
and an unclosed function followed by `export function`). The existing
`test_a_file_tree_sitter_cannot_read_is_unreadable` tests stay as they are and must still pass.

Plus, in `tests/test_go.py`, on the `agreed` fixture: after writing the readable `store/odd.go`
above, `run("map")` output contains `Read around a parse error: store/odd.go line 4 (store).`

- [ ] **Step 2: Run them, expect FAIL** — `uv run pytest tests/test_go.py tests/test_rust.py tests/test_typescript.py -q -k "read_around or swallows or parse_error"`; the read-around tests fail with the file in `unreadable`.

- [ ] **Step 3: Implement.** In `Syntax.parse`, a tree with errors is accepted when every `ERROR`
  node has an ancestor whose type is in `self.bodies` and no node `is_missing` with type `"}"`.
  Cache it as `(error_line(root), root)`; on a hit, append `Unreadable(relative, line, part,
  read=True)` to `skipped` when given and return the root. Keep `(line,)` for unreadable as today.
  `structure_findings` (`appmap.py:154`) iterates `unreadable` only — no change there.

- [ ] **Step 4: Run all tests, expect PASS** — `uv run pytest -q`.

- [ ] **Step 5: Commit** — `git commit -m "Read a file around a parse error that stays inside a body"`

---

### Task 2: Swift manifests, the package graph and its dependencies

**Files:**
- Modify: `pyproject.toml` (add `"tree-sitter-swift>=0.7.4"`), `uv.lock` (`uv lock`)
- Create: `src/seamful/extract/swift.py` (first sections: files, manifests)
- Create: `tests/fixtures/swiftapp/**` (the whole fixture, below; later tasks use it)
- Create: `tests/test_swift.py`

**The fixture** (`tests/fixtures/swiftapp`). Exact names matter; bodies are yours.

```text
Package.swift          name "Shop". packages: .package(path: "Packages/StoreKit"),
                       .package(path: "Packages/Gone") (no such folder),
                       .package(url: "https://github.com/apple/swift-argument-parser", from: "1.3.0"),
                       .package(url: "https://github.com/apple/swift-collections", from: "1.1.0"),
                       .package(url: "https://github.com/pointfreeco/swift-snapshot-testing", from: "1.17.0")
                       targets:
                         .target(name: "Web", dependencies: ["Store", "Report",
                             .product(name: "Collections", package: "swift-collections")])
                         .target(name: "Report", dependencies: [.product(name: "Store", package: "StoreKit")])
                         .executableTarget(name: "shop", dependencies: ["Web",
                             .product(name: "ArgumentParser", package: "swift-argument-parser")])
                         .target(name: "Legacy", exclude: ["Old.swift"])
                         .systemLibrary(name: "CZlib")
                         .testTarget(name: "WebTests", dependencies: ["Web"])
                         .testTarget(name: "ReportChecks", dependencies: ["Report",
                             .product(name: "SnapshotTesting", package: "swift-snapshot-testing")])
                         .testTarget(name: "UseTests", dependencies: ["Web", "Report", "Store"])
Sources/Web/Web.swift          /// Serves the shop over HTTP.  (top-of-file doc: Web's purpose)
                               import Store; import Collections; public func serve(store: Store) -> Bool;
                               public struct Page { public let title: String; public var hits = 0;
                               public var label: String { title } }; func helper() (internal)
Sources/Web/Routes.swift       import Report; import Store; public func route(_ path: String) async throws -> Page
                               — uses `weekly(` from Report and `Item` from Store
Sources/Report/Report.swift    import Store; /// The weekly report. public func weekly(_ store: Store) -> [Item];
                               func tally() -> Int (internal); a `do {…} catch E.a, E.b {…}` inside weekly's body
Sources/Legacy/Legacy.swift, Sources/Legacy/Old.swift
Sources/CZlib/module.modulemap
Sources/shop/main.swift        import ArgumentParser; import Web; struct Shop: ParsableCommand { func run() { _ = serve(store: …) } }; Shop.main()
Tests/WebTests/WebTests.swift          import Testing; @testable import Web; @Test func serves()
                                       — uses `helper()` (own target: allowed)
Tests/WebTests/CrossTests.swift        import Testing; @testable import Report; @Test func tallies() — uses `tally()` (test reach)
Tests/ReportChecks/ReportTests.swift   import XCTest; @testable import Report;
                                       final class ReportTests: XCTestCase { func testTally() — uses `tally()` (owned: single local dep) }
Tests/UseTests/.gitkeep
App/ShopApp.swift              import SwiftUI; import Web; @main struct ShopApp: App { var body: some Scene {…} }
App/Intents.swift              import AppIntents; import Store; struct AddItemIntent: AppIntent { func perform() async throws -> some IntentResult {…} }
                               struct ShopShortcuts: AppShortcutsProvider { static var appShortcuts: [AppShortcut] {…} }
AppUITests/SmokeTests.swift    import XCTest; final class SmokeTests: XCTestCase { func testLaunch() {} }
Packages/StoreKit/Package.swift        name "StoreKit"; products: .library(name: "Store", targets: ["Store"]);
                                       targets: .target(name: "Store"), .testTarget(name: "StoreTests", dependencies: ["Store"])
Packages/StoreKit/Sources/Store.swift  (single-target fallback: directly in Sources/)
                                       /// Keeps the items. public final class Store { public init(path: String);
                                       public func add(_ item: Item) throws { … try data.write(to: url) … ;
                                       try db.execute("INSERT INTO items (name) VALUES (?)") } }
Packages/StoreKit/Sources/Item.swift   public struct Item: Codable { public let name: String };
                                       public extension String { func shouted() -> String }
Packages/StoreKit/Tests/StoreTests/StoreTests.swift   import Testing; @testable import Store; @Test func adds()
Packages/Orphan/Package.swift          .target(name: "Orphan")
Packages/Orphan/Sources/Orphan/Orphan.swift
```

**Interfaces:**
- Produces (in `swift.py`):
  - `SYNTAX = sitter.Syntax("swift", tree_sitter_swift.language(), ("function_body", "computed_property", "lambda_literal"))`
  - `@dataclass(frozen=True) class Target: name: str; kind: str; path: str | None; locals: tuple[str, ...]; products: tuple[str, ...]; line: int; problem: str = ""`
    — `kind` is the call's name (`"target"`, `"executableTarget"`, `"testTarget"`, `"systemLibrary"`,
    `"binaryTarget"`, `"plugin"`, `"macro"`); `locals`: dependency names that are targets of the same
    package or bare strings; `products`: `(product, package)` flattened as `"package:product"`;
    `problem`: `""`, `"computed name"`, `"computed path"`, `"sources"` or `"exclude"`. A target
    whose name is computed has `name = ""`; its `Unreadable` (Task 3) then names the part
    `"(unnamed target)"`, so `check` still fails on it rather than only warning.
  - `@dataclass(frozen=True) class Package: file: str; targets: tuple[Target, ...]; local: tuple[str, ...]; remote: tuple[str, ...]`
    — `file`: the manifest's path from the root (posix, normalised); `local`: manifest paths of the
    `.package(path:)` dependencies; `remote`: package identities of `.package(url:)` (the URL's last
    segment, `.git` apart).
  - `_manifest(text: str, file: str) -> Package` — reads one manifest's literal declarations.
  - `_packages(file: str, read) -> list[Package]` — `file` and every manifest its `.package(path:)`
    lead to, breadth first, each once; one whose text `read` gives as None is skipped.
  - `settings(file: str, read) -> dict | None` — for a path ending in `Package.swift`:
    `{"targets": [names of every target in the graph], "dependencies": sorted products}`, where a
    product counts when a non-test target names it and it is no target in the graph: a
    `.product(name:)` gives its name, a bare string that names no local target gives itself.
- Consumes: `sitter.Syntax` with `bodies` (Task 1).

- [ ] **Step 1: Write the failing tests** in `tests/test_swift.py` (header, `APP`, `LAYOUT`, `app`
  fixture as in `test_go.py`; `LAYOUT = {"language": "swift", "module_root": ".", "package_file":
  "./Package.swift", "use_tests": "Tests/UseTests", "dependencies": "./Package.swift:dependencies"}`)

```python
def test_the_graph_is_the_package_file_and_the_local_packages_it_leads_to(app):
    read = weight.reader(app)
    packages = swift._packages("./Package.swift", read)
    assert [p.file for p in packages] == ["Package.swift", "Packages/StoreKit/Package.swift"]
    targets = {t.name: (t.kind, t.problem) for p in packages for t in p.targets}
    assert targets["Legacy"] == ("target", "exclude")
    assert targets["CZlib"] == ("systemLibrary", "")
    assert targets["Store"] == ("target", "")

def test_dependencies_are_the_remote_products_of_non_test_targets(app):
    found = swift.settings("./Package.swift", weight.reader(app))
    assert found["dependencies"] == ["ArgumentParser", "Collections"]  # not SnapshotTesting, not Store
    # normalised, as weight.normalise does for every language
    assert weight.dependencies(weight.reader(app), LAYOUT) == ["argumentparser", "collections"]

def test_a_computed_target_name_is_a_problem_not_a_guess():
    text = 'let p = "X"\nlet package = Package(name: "P", targets: [.target(name: "\\(p)Core"), .target(name: "Ok")])\n'
    package = swift._manifest(text, "Package.swift")
    assert [(t.name, t.problem) for t in package.targets] == [("", "computed name"), ("Ok", "")]
```


- [ ] **Step 2: Run, expect FAIL** (`ModuleNotFoundError: seamful.extract.swift`).
- [ ] **Step 3: Implement** the sections `# ---------- files ----------` (constants, `_is_test_path(path: str) -> bool`, `_is_source(path: str) -> bool`: `.swift`, not named `Package.swift`, not a test path) and `# ---------- manifests ----------` (`Target`, `Package`, `_manifest`, `_packages`, `settings`). Read manifests with `SYNTAX` (a manifest is Swift); walk `call_expression`s whose callee is `.target`, `.package` etc. (`navigation_expression` / prefix-dot form). A string with interpolation is not literal.
- [ ] **Step 4: Run, expect PASS** — `uv run pytest tests/test_swift.py -q`.
- [ ] **Step 5: Commit** — `git commit -m "Read SwiftPM manifests and the package graph they make"`

---

### Task 3: Swift parts, their files, tests and what they offer

**Files:**
- Modify: `src/seamful/extract/swift.py` (sections: parsing, parts, what a part offers)
- Test: `tests/test_swift.py`

**Interfaces:**
- Consumes: `_packages`, `Target`, `Package`, `_is_test_path`, `_is_source` (Task 2).
- Produces:
  - `source_files(start: Path) -> list[Path]` — the Swift source at a path (tests and manifests apart,
    skipped folders apart).
  - `children(folder: Path) -> list[tuple[str, str]]` — always `[]`: a target has no member parts.
  - `class _Parts(sitter.Parts)`: built from `Tree`; attributes `packages: list[Package]`,
    `targets: dict[str, Target]` (every target in the graph, any kind), `folders: dict[str, Path]`
    (part or test target name -> its folder), `executables: dict[str, list[Path]]` (executable target
    -> its files), `problems: list[Unreadable]` (one per target with a `problem`, on its manifest
    line, `part` = the target name), `owns: dict[str, str]` (test target -> the part it owns), method
    `tests() -> list[Path]`.
  - `_symbols(roots: dict[str, Node]) -> list[Symbol]`, `_part_doc(name: str, roots: dict[str, Node]) -> str`.
- Rules (from the spec, decided here where it is silent):
  - Target folder: `path:` from its package's folder; else `<dir>/<name>` for the first of
    `Sources`, `Source`, `src`, `srcs` (test targets: `Tests`, also checked first) that exists;
    else that `<dir>` itself when the package has exactly one non-test target.
  - A part is a `target` whose folder holds `_is_source` files and whose `problem` is `""`; a target
    with a problem is no part but its problem goes to `problems`. ROOT: the `_is_source` files under
    the module root in no package folder (a folder holding any `Package.swift`, found by walking,
    orphans included), plus every executable target's files. ROOT's home is the module root.
  - Ownership: test target `<X>Tests` owns `X`; else the one local target in its `locals` when there
    is exactly one.
  - Kinds and names of symbols: `func` -> `function`; `struct`/`class`/`actor`/`enum`/`protocol` ->
    `class`; `typealias` -> `type`; top-level `let`/`var` -> `value`; members -> `Type.name` as
    `method` or `field`. Offered: modifiers contain `public`, `open` or `package`; a member of a
    `public extension` is offered unless it says `private`/`fileprivate`/`internal`. An extension of a
    type the part does not declare offers its members under that type's name (`String.shouted`).
  - Signatures: function/init/subscript — the text from after the name to the body, `sitter.one_line`
    (`(_ item: Item) throws`); stored property — `: Type` or `""` when no type is written; computed —
    `: Type { get }` (or `{ get set }` when it has a setter); class/type — `""`.
  - Doc: `sitter.first_sentence` of the `///` or `/** */` comments directly above; part doc: the first
    sentence of the comments at the top of `<Name>.swift`, before the first import or declaration.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.fixture
def mapped(app):
    return swift.extract(Tree(app, LAYOUT))

def test_a_part_is_a_swift_target_named_by_its_module(mapped):
    assert [m.name for m in mapped.modules] == ["(root)", "Report", "Store", "Web"]
    root = mapped.module("(root)")
    assert root.files == ("App/Intents.swift", "App/ShopApp.swift", "Sources/shop/main.swift")
    assert mapped.part_of("Packages/StoreKit/Sources/Item.swift") == "Store"
    assert mapped.part_of("Packages/Orphan/Sources/Orphan/Orphan.swift") is None
    assert mapped.part_of("AppUITests/SmokeTests.swift") is None
    assert mapped.module("Web").doc == "Serves the shop over HTTP."

def test_a_target_that_narrows_its_files_is_unreadable_on_its_manifest_line(mapped):
    assert [(u.file, u.part) for u in mapped.unreadable] == [("Package.swift", "Legacy")]

def test_report_is_read_around_its_multi_pattern_catch(mapped):
    assert [(u.file, u.part) for u in mapped.read_around] == [("Sources/Report/Report.swift", "Report")]

def test_a_part_offers_its_public_names(mapped):
    store = {(s.kind, s.name, s.signature) for s in mapped.module("Store").symbols}
    assert ("class", "Store", "") in store
    assert ("method", "Store.add", "(_ item: Item) throws") in store
    assert ("field", "Item.name", ": String") in store
    assert ("method", "String.shouted", "() -> String") in store
    web = {(s.kind, s.name, s.signature) for s in mapped.module("Web").symbols}
    assert ("field", "Page.hits", "") in web and ("field", "Page.label", ": String { get }") in web
    assert "helper" not in {s.name for s in mapped.module("Web").symbols}

def test_tests_are_told_by_their_folder(app):
    parts = swift._Parts(Tree(app, LAYOUT))
    tests = [p.relative_to(app).as_posix() for p in parts.tests()]
    assert "AppUITests/SmokeTests.swift" in tests
    assert "Packages/StoreKit/Tests/StoreTests/StoreTests.swift" in tests
    assert parts.owns == {"WebTests": "Web", "ReportChecks": "Report", "StoreTests": "Store"}

def test_a_stray_file_in_a_package_folder_is_nobodys(app):
    write(app, "Scripts/gen.swift", "print(1)\n")  # root package folder, in no target
    found = swift.extract(Tree(app, LAYOUT))
    assert found.part_of("Scripts/gen.swift") is None

def test_two_targets_of_one_name_in_the_graph_fail(app):
    # bring the orphan package into the graph, its target renamed Web
    root = app / "Package.swift"
    root.write_text(root.read_text().replace(
        '.package(path: "Packages/StoreKit"),',
        '.package(path: "Packages/StoreKit"), .package(path: "Packages/Orphan"),'))
    orphan = app / "Packages/Orphan/Package.swift"
    orphan.write_text(orphan.read_text().replace('"Orphan"', '"Web"'))
    (app / "Packages/Orphan/Sources/Orphan").rename(app / "Packages/Orphan/Sources/Web")
    with pytest.raises(SeamfulError, match="two parts are named Web"):
        swift.extract(Tree(app, LAYOUT))
```

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** `source_files`, `children`, `_parse`, `_Parts`, `_symbols`, `_part_doc`,
  and a first `extract(tree) -> AppMap` that builds each module with symbols, functions (count of
  `function_declaration`/`init_declaration`), doc, `files` for ROOT, no sites or writes yet, and adds
  `parts.problems` to `skipped`. Register `"swift": "seamful.extract.swift"` in `extract.LANGUAGES`
  only in Task 6 (the `LANGUAGE` object needs all functions); tests here call `swift.extract` directly.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** — `git commit -m "Swift: a part is a SwiftPM target, offering its public names"`

---

### Task 4: Imports, names taken, reaches and who uses what

**Files:**
- Modify: `src/seamful/extract/swift.py` (the reader, export uses)
- Test: `tests/test_swift.py`

**Interfaces:**
- Consumes: `_Parts`, `_symbols` (Task 3).
- Produces:
  - `_imports(root: Node) -> list[tuple[str, int, bool]]` — (module, line, `@testable`).
  - `_names(root: Node) -> Counter[str]` — every `simple_identifier` and `type_identifier`, imports apart.
  - `class _Reader(sitter.Reader)` with `parse`, `tests`, `targets(file, root)` (an `Import` per import
    of a part, `names` = the identifiers the file uses that the part offers, the part's last name
    segment for members: `Store.add` is taken as `Store` and as `add`), `private_reaches()` overriding
    the base: one `Reach` per internal name used through `@testable import`, `name` = that name.
  - `extract` now fills `sites` (`Site(target, file, line, False, names)` for each import of another
    part); `export_uses(tree, app_map)`, `tests_importing(tree)`, `private_reaches(tree)`,
    `imported_packages(root, files)` (the modules the files import that are products of the graph's
    remote packages — use `settings` on the graph's root manifest via a filesystem `read`).
- Rules: a reach is a `@testable import X` by a file that uses an internal top-level name of `X` (one
  with no access modifier); not one when the file is in `X`'s own test target (`parts.owns`), nor in
  `X` itself. A source file's reach has its part as `source` (ROOT for the entry point); a test's has
  `None`. `Use.signature`: a class whose name appears as a word in the signature of another symbol
  the part offers (`re.findall(r"\b[A-Z]\w*", signature)`), as `sitter.in_signatures` does for others.

- [ ] **Step 1: Write the failing tests**

```python
def test_an_import_takes_the_offered_names_the_file_uses(mapped):
    web = {(s.target, s.file, s.names) for s in mapped.module("Web").sites}
    assert ("Store", "Sources/Web/Web.swift", ("Store",)) in web
    assert ("Report", "Sources/Web/Routes.swift", ("weekly",)) in web
    assert mapped.module("(root)").imports == ("Store", "Web")

def test_a_name_two_imported_parts_offer_is_taken_from_each(app):
    write(app, "Sources/Report/Item.swift", "public struct Item {}\n")
    write(app, "Sources/Web/Both.swift", "import Store\nimport Report\nlet x: Item? = nil\n")
    found = swift.extract(Tree(app, LAYOUT))
    both = {s.target: s.names for s in found.module("Web").sites if s.file.endswith("Both.swift")}
    assert both == {"Store": ("Item",), "Report": ("Item",)}

def test_testable_reaches_are_private_only_from_outside_the_owning_test_target(app):
    reaches = {(r.source, r.target, r.name, r.file) for r in swift.private_reaches(Tree(app, LAYOUT))}
    assert reaches == {(None, "Report", "tally", "Tests/WebTests/CrossTests.swift")}

def test_who_uses_an_export(app, mapped):
    uses = swift.export_uses(Tree(app, LAYOUT), mapped)
    assert uses[("Report", "weekly")].parts
    assert uses[("Store", "Item")].signature  # Store.add's signature shows Item
    assert not uses[("Web", "route")].parts

def test_the_tests_that_import_a_part(app):
    found = swift.tests_importing(Tree(app, LAYOUT))
    assert found["Report"] == ["Tests/ReportChecks/ReportTests.swift", "Tests/WebTests/CrossTests.swift"]
```

- [ ] **Step 2: Run, expect FAIL.**  **Step 3: Implement.**  **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** — `git commit -m "Swift: imports take the names a file uses; @testable reaches"`

---

### Task 5: What starts the app, and plain writes

**Files:**
- Modify: `src/seamful/extract/swift.py` (writes, entries, started, definitions)
- Test: `tests/test_swift.py`

**Interfaces:**
- Produces: `_writes(root: Node) -> list[tuple[int, str]]`; `_started(root: Node) -> list[tuple[str, Node, str]]` (name, node, how);
  `entries(root: Path, manifest, pointers: list) -> list[dict]` via `sitter.entries`;
  `started(root, layout, app_map) -> dict[str, list[str]]`; `definitions(path) -> list[Span]` over
  `function_declaration`, `init_declaration`, `class_declaration`, `protocol_declaration`, `lambda_literal`.
- Rules: entries are the `@main` type (one entry, the type's node, how `@main`, name the type);
  `perform` of a type inheriting `AppIntent` or a name ending in `Intent` (how `AppIntent`, name
  `Type.perform`); `appShortcuts` of an `AppShortcutsProvider`; `run` of a `ParsableCommand` /
  `AsyncParsableCommand`; and the whole of each executable target's `main.swift`, name `main`, how
  `the <target> command`, given the file's root node so `sitter.entries` spans the file. `started`:
  ROOT -> `["the <target> command" for each executable target] + ["the <Type> app" for each @main
  type inheriting App]`. Writes: a call whose function ends in `.write` with a first argument
  labelled `to`; one named `createFile`; `FileHandle(` with a first label `forWritingTo` or
  `forUpdating`; and `execute`, `statement`, `prepare`, `sqlite3_exec`, `sqlite3_prepare`,
  `sqlite3_prepare_v2`, `sqlite3_prepare_v3` with a literal string argument, through `sql.written`.

- [ ] **Step 1: Write the failing tests**

```python
def test_plain_writes_name_their_table(mapped):
    writes = mapped.module("Store").writes
    assert {f for f, _, _ in writes} == {"Packages/StoreKit/Sources/Store.swift"}
    assert sorted(table for _, _, table in writes) == ["", "items"]

def test_what_starts_the_app(app):
    found = swift.entries(app, SimpleNamespace(layout=lambda: LAYOUT), [])
    assert {(e["part"], e["name"], e["how"]) for e in found} == {
        ("entry", "ShopApp", "@main"),
        ("entry", "AddItemIntent.perform", "AppIntent"),
        ("entry", "ShopShortcuts.appShortcuts", "AppShortcutsProvider"),
        ("entry", "Shop.run", "ParsableCommand"),
        ("entry", "main", "the shop command"),
    }
    assert swift.started(app, LAYOUT, swift.extract(Tree(app, LAYOUT))) == {
        "(root)": ["the shop command", "the ShopApp app"]
    }
```

(`from types import SimpleNamespace`; `entries` only calls `manifest.layout()` through `tree_of`.)

- [ ] **Step 2: Run, expect FAIL.**  **Step 3: Implement.**  **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** — `git commit -m "Swift: entries and plain writes"`

---

### Task 6: The language, the recipe, adopt end to end, and the docs

**Files:**
- Modify: `src/seamful/extract/swift.py` (`class Swift(sitter.Language)`, `LANGUAGE`)
- Modify: `src/seamful/extract/__init__.py:15-20` (`"swift": "seamful.extract.swift"`)
- Create: `src/seamful/bank/swift/recipe.toml`, `src/seamful/bank/swift/guide.md`
- Modify: `docs/REFERENCE.md` (languages table row + a paragraph after Go's), `docs/FOUNDING.md:619,631`
  (Swift among the languages read), `README.md` if it lists languages
- Test: `tests/test_swift.py`, `tests/test_recipes.py` (bank load covers it)

**Interfaces:**
- Produces: `Swift` with `name = "swift"`, `title = "Swift"`, `described_by = "doc comment"`,
  `suffixes = (".swift",)`, `test_marker = "`@Test` or an `XCTestCase` `func test…`"`;
  `is_source(path) = _is_source(path)`; `use_test(folder, use) -> f"{folder.rstrip('/')}/{Camel}Tests.swift"`
  (`add-item` -> `AddItemTests.swift`); `holds_test(text)`: `@Test\b`, or `XCTestCase` and
  `^\s*func test\w*\(`; `new_part(tree, name, purpose)` -> `{f"{name}/Package.swift": <tools 5.9
  manifest, one .library product and one .target named name>, f"{name}/Sources/{name}/{name}.swift":
  f"/// {purpose}\n"}`.
- Recipe exactly as the spec's "The recipe" section, with `package_file` in `[params]` and both
  `package_file = "{root}/{package_file}"` and `dependencies = "{root}/{package_file}:dependencies"`
  in `[layout]`. `_Parts` reads `tree.layout["package_file"]`.

- [ ] **Step 1: Write the failing tests** — mirror `test_go.py`'s `adopted` / `agreed` fixtures
  (`run("add", "swift", "--adopt")`, purposes for `Report`, `Store`, `Web`, a use case `add-item`
  with its test written at `Tests/UseTests/AddItemTests.swift` holding `@Test func addsAnItem() {}`),
  then: `test_adopt_drafts_the_parts_with_their_uses`, `test_map_shows_the_parts_and_what_is_worth_a_look`
  (shows the `Legacy` unreadable and the `Report.swift` read-around line), `test_the_dry_run_says_what_changed`,
  `test_a_use_case_test_is_a_swift_test` (a file without `@Test` is `use-no-test`),
  `test_drafting_a_path_is_not_there_yet`, `test_a_new_part_is_a_package` (`new_part` output keys
  and that the `.target(name: "Pay")` line is in its manifest), each asserting what the Go namesakes
  assert, with Swift's names. The `check` run must fail only on `unreadable` (Legacy) — assert that.
- [ ] **Step 2: Run, expect FAIL.**  **Step 3: Implement.**  **Step 4: Run the whole suite, expect PASS** — `uv run pytest -q && uv run ruff check . && uv run ruff format --check .`
- [ ] **Step 5: Commit** — `git commit -m "Swift: the language recipe, adopt, and the docs"`

---

### Task 7: Adopt runlet with the skill only (the proof)

Done when, in `~/Projects/own/runlet`, the seamful skill alone (no hand edits to seamful) gives a
working `seamful map`, agree dry run and misfit list. This task changes runlet, not seamful.

- [ ] **Step 1:** In a runlet branch `seamful-adopt`, follow `skills/seamful/adopting.md` with
  `seamful add swift --adopt --param package_file=Apps/Runlet/Support/Package.swift --param use_tests=Apps/Runlet/Support/Tests/RunletUseTests`.
- [ ] **Step 2:** Expect: 19 parts (every library target of the 7 packages, test-support
  targets included: `RunletEngineTestSupport` is a `.target`), the app shell and no executable as the
  entry point; `RunletHostTests -> RunletHostUI` as the only test reach; `ActivityTests.swift` and
  `ControlChangeTests.swift` unreadable as tests (warn), and 5 source files read around an error.
- [ ] **Step 3:** Add a local recipe in `runlet/.seamful/recipes/local/` whose `test` runs a
  script calling `swift test --package-path` for each package.
- [ ] **Step 4:** Run `seamful map`, `seamful agree --dry-run "adopt"` and the misfit list; record
  what fought (wrong parts, noisy warnings) as follow-up tasks in aven — not fixes in this branch.
- [ ] **Step 5:** Ask before committing anything in runlet.
