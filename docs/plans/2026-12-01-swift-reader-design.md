# Reading Swift: design

Status: approved in design, reviewed, not built. Date: 2026-12-01.

## Goal

Seamful reads Swift, so an iOS app can be adopted and grown with it. The first app is
runlet (`~/Projects/own/runlet`): an app support package that depends on 6 local SwiftPM
packages, and an Xcode app shell of two files; ~300 Swift files, tested with Swift Testing.

Done when runlet is adopted with the seamful skill only, and `seamful map`, the agree dry
run and the misfit list work on it. What fights in that adoption becomes follow-up work,
not part of this slice.

## Scope

In, at the level the Go reader has: `map`, `check`, the agree dry run, misfits, unused
exports, private reaches, test reaches, entries, plain writes, `interfaces` shape, new
parts, and a `swift` language recipe with its guide.

Out:

- Scaffolding a new iOS app (an Xcode or XcodeGen shell). This slice adopts.
- `map --use <name> --draft` and the call follower (`follower` returns None), and the dry
  run line that names changed parameters (`parameters` returns None), as for Go.
- Parts below a target (folders inside a target). Inside a target nothing is imported,
  so uses there would be guessed from identifiers; a target is the unit the compiler
  enforces.
- Reading `.xcodeproj`. The app shell is found as Swift code in no target.
- Mapping a remote product to modules of another name (see Dependencies).

## Reading the tree

```text
 package_file: Apps/Runlet/Support/Package.swift
   │ .package(path:) ──► Packages/RunletKit/Package.swift ──► RunletEngine, RunletControl…
   │ .package(path:) ──► Packages/RunletModules/Package.swift ─► RunletText, RunletFiles…
   │ …4 more local packages
   └─ own targets ─────► RunletHost, RunletHostUI, RunletIntents
 Apps/Runlet/Runlet/*.swift  (in no target, not a test) ──► entry point (ROOT)

   each Swift library target in the graph = one part, named by its module
   `import RunletEngine` in RunletHost ─────► use edge RunletHost → RunletEngine
   `import MCP` (a remote product)     ─────► dependency, not a part
   `import SwiftUI` (neither)          ─────► system framework, not checked
```

- **Grammar.** tree-sitter-swift (PyPI `tree-sitter-swift`, 0.7.4, wheels for macOS and
  Linux), through `sitter.Syntax` like Go, Rust and TypeScript. Reading needs no Swift
  toolchain; only the project's own tests do.
- **The package graph.** The recipe's `package_file` param names the manifest the app
  hangs from, from the root (default `Package.swift`). The reader reads it and every
  manifest its `.package(path:)` dependencies lead to, transitively. This one graph is
  where both the parts and the dependencies come from, as a Rust workspace bounds both
  there: `settings` follows the same `.package(path:)` links through `read`, as the Rust
  reader follows workspace members. A package the graph does not reach is not read, as a
  crate a Rust workspace leaves out is not: its files are neither a part's nor the entry
  point's, and nothing reports them. One graph also keeps module names unique, as SwiftPM requires them to be within it. For runlet, `package_file` is
  `Apps/Runlet/Support/Package.swift`.
- **A manifest** is read as Swift with the same grammar, taking only literal
  declarations. Every target is kept in an inventory with its kind: `.target`,
  `.executableTarget`, `.testTarget`, `.systemLibrary`, `.binaryTarget`, `.plugin`,
  `.macro`; with `name:`, `path:` and `dependencies:` (strings, `.target(name:)`,
  `.product(name:package:)`, `.byName(name:)`). Packages: `.package(path:)` and
  `.package(url:…)`. A manifest is configuration, never source: no part's and not the
  entry point's.
- **What cannot be read is `unreadable`, on the manifest's line.** A target the reader
  cannot take literally (a computed name or path), and a Swift target that narrows its
  files with `sources:` or `exclude:`, is `unreadable`, with the target as its part, so
  `check` fails as for any file of a part that cannot be read: the recorded shape would
  be wrong. A part owns every file under its folder (`AppMap.part_of`), so honouring
  `exclude:` would take a shared model of file membership; runlet uses neither field, and
  that model waits until an app needs it.
- **A part** is a `.target` whose files hold Swift, named by its module name
  (`RunletEngine`). Its files are the `.swift` files under its `path:`, or else under
  SwiftPM's default: `<dir>/<name>` for the first of `Sources`, `Source`, `src`, `srcs`
  beside its manifest that holds it, or that folder itself when the package has one
  non-test target. Every other kind of target (a C target, a system library
  such as runlet's `CSQLite`, a binary, a plugin, a macro) is no part and no dependency:
  importing it is like importing a system module.
- **Tests** are told by path alone, since `is_source` is given only a path: a file under
  a folder named `Tests` or ending in `Tests` (SwiftPM's `Tests/<name>Tests/`, Xcode's
  `RunletUITests/`). A test target whose path does not match is reported as unsupported.
- **The entry point** (ROOT) is the Swift source in no target (for runlet, the Xcode
  app shell; scripts too), and the files of each `executableTarget`, as Go's
  `package main` folders are the entry point. It may use any part. Source in no target
  under a graph package's source roots (`Sources/`, …), and source in a package outside
  the graph, is nobody's.
- **Dependencies** are the products the graph's non-test targets name from remote
  packages (`.package(url:)`). A product only test targets name is a test dependency, as
  Rust's dev-dependencies are: never in `dependencies`, and never `unused`. A product is taken to be imported under its own name
  (`.product(name: "MCP", package: "swift-sdk")` as `import MCP`); a bare string that
  names no local target names a product of the same name. SwiftPM lets a product bundle
  modules of other names; with no dependency sources at hand the reader cannot know, so
  such a product goes in the layout's `always_used`, as for the other languages. Any
  import that is no part, no local target and no product is a system framework and is
  not checked.

## What a part offers, takes and keeps

- **Offers.** `public` and `open` top-level declarations: `func`, `struct`, `class`,
  `enum`, `protocol`, `actor`, `typealias`, `let` / `var`, `macro`. A type lists its public
  members, those in its `extension` blocks included. Public members of an extension of a
  type the part does not declare (`extension String`) are offered under that type's name.
  `internal`, `fileprivate` and `private` are kept. A `package` declaration is offered,
  since every target of its package sees it (runlet has none).
- **Signature and description.** For a function, initializer, subscript or type: the
  declaration up to its body, on one line, cut as the other readers cut it. For a stored
  `let` / `var`: its name and its written type (`shared: HostRuntime`), never its
  initializer, so a new initial value is no change of shape; with no written type, its
  name alone. For a computed property: its name, type and `{ get }` or `{ get set }`.
  The description is the first line of the `///` lines or `/** */` comment
  directly above it. A part's purpose, for a member, is the doc comment at the top of the
  file named after the target (`RunletEngine.swift`) when there is one.
- **Takes.** `import X` brings in all of X. The names a file takes from part X are the
  identifiers it uses that X offers, as Go's are the `pkg.Name` a file uses. The same
  identifiers give `export_uses`. A name two imported parts both offer counts for each.
- **Private reach.** Code that builds cannot reach another target's `internal` names;
  only `@testable import` can.
  - In a part's or the entry point's source, `@testable import X` with any internal name
    of X used is a private reach, naming those names.
  - In tests, a part's own test target may use `@testable` freely. Which test target
    owns which part is seamful's rule, not SwiftPM's: the test target named `<X>Tests`
    owns `X`; one named otherwise owns `X` when `X` is its only local target dependency.
    Any other test that uses an internal name through `@testable import` is a
    `test-reach`. In runlet that is `RunletHostTests` reaching `RunletHostUI` (4 files).
- **Entries (what starts the app).** A `@main` type, as one entry at the type; the top
  level of `main.swift`; and a type that conforms to `AppIntent` or a protocol whose name
  ends in `Intent` (at `perform()`), `AppShortcutsProvider` (at `appShortcuts`), or
  `ParsableCommand` / `AsyncParsableCommand` (at `run()`). A SwiftUI `App` is started
  through its `@main`, so it is no rule of its own. The conformance is read from the
  declaration's inheritance list, as written. For runlet: `RunletApp`, 4 intents and
  `RunletShortcuts`.
- **Plain writes.** `.write(to:` (on `Data` or `String`), `createFile(`,
  `FileHandle(forWritingTo:` / `forUpdating`, and `execute`, `statement`, `prepare`,
  `sqlite3_exec` or `sqlite3_prepare*` given a literal `INSERT`, `UPDATE`, `DELETE`,
  `REPLACE`, `CREATE` or `ALTER` statement, with the table named, as Go names it.

## The recipe: `bank/swift/`

- `recipe.toml`: `role = "language"`; params `root = "."`, `package_file =
  "Package.swift"` (from the root: params are substituted once, so one cannot name
  another), `use_tests = "Tests/UseTests"`. Layout: `language = "swift"`, `module_root =
  "{root}"`, `package_file = "{root}/{package_file}"`, `use_tests = "{use_tests}"`,
  `dependencies = "{root}/{package_file}:dependencies"`, `always_used = []`. Shape
  `interfaces`, produced by `builtin:swift-interfaces`.
- Commands: `test = { run = ["swift", "test"], when = "Package.swift:targets" }`, kept
  only when the project has a root manifest. No lint: Swift has no standard one, and
  `swift build` as a stand-in is slow. An app over several packages, like runlet, runs
  its tests from a script that a recipe in `.seamful/recipes/local/` names; the lookup
  order already lets a local recipe do that.
- `guide.md` in the form of Go's: what is read, what is a part, tests, what is not yet
  read, the commands.

## Tests and use-case tests

- A file under a test folder (above) holds a test when it has an `@Test` function, or a
  `func test…` in a class inheriting from `XCTestCase`.
- A use case crosses targets, so its test lives in one test target that may depend on
  every part: `{use_tests}/<UseName>Tests.swift`, the use's name in UpperCamelCase. For
  runlet, `use_tests` is `Apps/Runlet/Support/Tests/RunletUseTests`; the adoption adds
  that test target to `RunletAppSupport`.
- A part's own `test` names a file in its own test target.

## A new part

`new_part` adds `.target(name: "<Name>")` to the `package_file` manifest's `targets: [`
and writes `Sources/<Name>/<Name>.swift` beside it, holding the purpose as a `///`
comment, so `agree`, which reads the tree again, finds the part at once. When that
manifest lists no targets as written, it writes a one-target package of its own instead,
which the agent wires in with `.package(path:)`.

## Parse errors inside a body (all tree-sitter readers)

tree-sitter-swift lags the language: in runlet it does not parse a multi-pattern
`catch A, B`, regex literals, and some `await` and generic forms. Today any error node
makes a file `unreadable` (`sitter.Syntax.parse`), and `check` fails on an unreadable
file of a part. In runlet that is 5 source files, each with every error inside a function
body.

The rule changes for every tree-sitter reader: a file stays readable when every error
node is inside a body node of its language, and no closing `}` is missing. Each language
names its body nodes: Swift `function_body`, `computed_property`, `lambda_literal`; Go
and Rust `block`; TypeScript `statement_block`. The missing `}` is what recovery leaves
when it folds the declarations after a broken body into it (Go: `func Start() {` followed
by `func Exported…` loses `Exported`); a missing `)` or `!` stays inside its expression.
What can be missed is whatever is inside the broken expression: a use, a plain write, and
in Rust and TypeScript an import written inside a body (an inline `use`, an `import()`).
Such a file is listed by `map` as read around a parse error, with the line: information,
not a warning. Any other error still makes the file `unreadable`. For runlet, the 5 source
files are read (two have a missing `)` or `!`, none a missing `}`); `ActivityTests.swift`
and `ControlChangeTests.swift`, with errors at declaration level, stay unreadable tests.

Known risk: recovery that swallows a declaration without leaving a missing `}`. None is
seen in runlet or in the cases tried. The guide names it.

## Where it lives

- `src/seamful/extract/swift.py`, holding `LANGUAGE`, built on `sitter` as `go.py` is;
  `"swift"` in `extract.LANGUAGES`; `tree-sitter-swift` in `pyproject.toml`.
- The body rule in `sitter.Syntax`, each language passing its body node types.
- REFERENCE.md: a Swift row in the languages table and a paragraph like Go's.
  FOUNDING.md: Swift among the languages read.

## Testing

- `tests/fixtures/swiftapp`: a root manifest depending by path on a second local
  package, and a third package nothing depends on (not read); a remote `.product`;
  a `.systemLibrary`; a target with `exclude:` (unreadable); a single-target package
  with its files directly in `Sources/`; a test-only remote product; an app shell outside any target with
  `@main`, and an Xcode-style `AppUITests/` folder; an `AppIntent`; an
  `executableTarget`; public and internal declarations, with extensions of its own types
  and of `String`; an own-target `@testable` (allowed), one from a test target owning by
  its single dependency (allowed), and a cross-target one (a test reach); a plain file
  write and an SQL write; a body-confined parse error (a multi-pattern `catch`), one at
  declaration level, and one that leaves a `}` missing.
- `tests/test_swift.py`, mirroring `tests/test_go.py`.
- The body rule tested for each grammar, with the swallowing case for Go.
- The `swift` recipe: loaded by `tests/test_recipes.py::test_bank_recipes_load`, and
  `seamful add swift --adopt` on the fixture in `tests/test_swift.py`, as `test_go.py`
  does for Go.

## Size

L: a new reader about the size of `go.py` (~700 lines) and a rule every tree-sitter
reader shares. Nothing agreed or stored changes shape; the map's output gains the files
read around a parse error. It grows if runlet shows a target is too coarse a part
(`RunletHost` has 39 files): parts below a target would be a design of their own.
