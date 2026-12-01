# Swift

Seamful reads Swift with tree-sitter: it needs no Swift toolchain to read, only to run the
project's own tests.

What it reads:

- The package graph: the manifest `--param package_file=<path>` names (from the root;
  `Package.swift` by default) and every manifest its `.package(path:)` dependencies lead
  to. A package the graph does not reach is not read. For an app whose Xcode project holds
  only a thin shell, name the package that depends on all the others.
- A manifest is read as written: `.target`, `.executableTarget`, `.testTarget` and the
  other kinds, with `name:`, `path:` and `dependencies:` as plain strings,
  `.target(name:)`, `.byName(name:)` or `.product(name:package:)`. A target whose name or
  path is computed, or that narrows its files with `sources:` or `exclude:`, cannot be
  read and fails `check` on its manifest line.
- A part is a `.target` that holds Swift files, named by its module (`Store`). Its files
  are under its `path:`, or `Sources/<name>` (or `Source`, `src`, `srcs`), or directly
  under `Sources/` in a package of one target. C targets, system libraries, binaries,
  plugins and macros are no parts.
- The entry point is the Swift code in no target (an Xcode app's own folder, scripts) and
  each executable target. Code under a package's `Sources/` that no target claims, and
  code in a package outside the graph, belongs to nobody.
- A file imports a part with `import Store`; it takes the names the part offers that the
  file uses. A part offers what it declares `public`, `open` or `package`: functions,
  types with their public members (those of its extensions too, and of extensions of
  other types, under that type's name), typealiases and values. A signature is the
  declaration up to its body on one line; a stored property's is its written type, never
  its initial value. A description is the first sentence of the `///` or `/** */` comment
  above; a part's purpose, the comment at the top of the file named after it.
- A dependency is a product the graph's non-test targets name from a remote package,
  imported under its name. Put a product imported as a module of another name in
  `always_used`. Any other import is the system's and is not checked.
- Private reach: a `@testable import` that uses an `internal` name of another part. A
  part's own test target may: the one named `<Part>Tests`, or one whose only local
  dependency is the part.
- What starts the app: a `@main` type, each executable target's `main.swift`, and the
  `perform()` of an `AppIntent` (or a protocol whose name ends in `Intent`), the
  `appShortcuts` of an `AppShortcutsProvider`, the `run()` of a `ParsableCommand`.
- A plain write is `.write(to:)`, `createFile`, `FileHandle(forWritingTo:)` or
  `(forUpdating:)`, and `execute`, `statement`, `prepare`, `sqlite3_exec` or
  `sqlite3_prepare*` given a literal statement that changes what is stored.
- tree-sitter-swift lags the language (a `catch A, B`, regex literals). A file whose
  parse errors all sit inside function bodies is still read, and `map` names it: a use or
  a write inside the broken expression may be missed. Should a declaration ever go
  missing from such a file, rewrite the line the error is on.

Tests: a file under a folder named `Tests` or ending in `Tests` (SwiftPM's
`Tests/<Name>Tests/`, Xcode's `AppUITests/`); it holds a test with an `@Test` function or
a `func test…` in an `XCTestCase`. A use case crosses targets, so its test lives in one
test target that may depend on every part: `<use_tests>/<UseName>Tests.swift`. Add that
test target to the package once.

A new part is a `.target` added to the `package_file` manifest, with
`Sources/<Name>/<Name>.swift` beside it.

Not yet for Swift: `seamful map --use <name> --draft` and the path the tool follows from a
`seam: use` pointer, a dry run line that says which parameters of a function changed, and
parts below a target.

The commands it runs: `swift test`, when the root has a `Package.swift`. An app over
several packages runs its tests from a script a recipe in `.seamful/recipes/local/` names.
