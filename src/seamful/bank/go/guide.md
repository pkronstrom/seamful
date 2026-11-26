# Go

Seamful reads Go with tree-sitter: it needs no Go to read, only to run the project's own
lint and tests.

What it reads:

- The module root is the folder of `go.mod` (`--param root=<folder>` names another). A
  part is a package: a folder under it that holds `.go` files beside its tests, named by
  its path from the module root (`internal/tui`). `internal/`, `cmd/` and `pkg/` are
  folders like any other. A folder that only holds packages is no part; the bones may make
  it a label. `testdata`, `vendor`, folders starting with `_` or `.`, and folders with a
  `go.mod` of their own are not read.
- The `package main` folders are the entry point: they may use any part. Each is the
  command its folder names, and its `func main` is where that command starts.
- An import path that starts with the module path names a part; any other, but the
  standard library, is a dependency, matched against the `require` of `go.mod` (those
  marked `// indirect` apart). The names an import takes are those the file uses as
  `pkg.Name`.
- A part offers its capitalised names: functions, types (a struct with its exported fields
  and methods), consts and vars. A signature is the declaration's parameters and results
  on one line; a description is the first line of the comment block directly above it.
- Importing an `internal/` package from outside the tree of its parent is a private reach.
  The compiler refuses it, so this shows only in code that does not build. A lowercase
  name is not reported: no other package can reach it.
- What starts the app: each `func main`, a function given in a field of a value whose type
  is another package's (`&cobra.Command{RunE: func…}`), and a function passed to a method
  call at the top level, in `init` or in `main` (`http.HandleFunc("/x", h)`). Methods a
  library calls through an interface it is given (a model's `Update`) are not seen.
- A plain write is `os.WriteFile`, `os.Create`, `os.CreateTemp`, `os.OpenFile` with a flag
  that writes, `ioutil.WriteFile`, and `Exec`, `ExecContext`, `Prepare` or
  `PrepareContext` given an `INSERT`, `UPDATE`, `DELETE`, `REPLACE`, `CREATE` or `ALTER`
  statement.
- A part's purpose, for a member, is its package doc comment, from `doc.go` when there is
  one.

Tests: `_test.go` files are tests, beside the code as Go has them. A use case crosses
packages, so its test is a package of its own: `tests/uses/<name, - as _>_test.go`, which
`go test ./...` runs; it holds a test when it has a `func Test…`. A part's own `test` names
a `_test.go` file in its folder.

Not yet for Go: `seamful map --use <name> --draft` and the path the tool follows from a
`seam: use` pointer, a dry run line that says which parameters of a function changed, and
stubs.

The commands it runs: `go vet ./...` for lint and `go test ./...` for tests.
