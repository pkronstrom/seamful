# Seamful reference

The bones file, the pointers, the misfit list, what each language reader sees, and every
command in full. The [README](../README.md) is the short version; the reasons behind the design
are in [FOUNDING.md](FOUNDING.md).

The tool calls the bones the **cutter** in some of its output: the agreed shape laid over the
code like a cookie cutter, where what sticks out is a misfit.

## A project

```
PRODUCT.md              what it is for, for whom, and what it must not become
AGENTS.md               points agents at the files below
.seamful/
  bones.toml            the bones; changes only through `seamful agree`
  shapes/               shape files, produced from the code (interfaces.txt for what the
                        parts offer, pointers.txt for the `seam:` comments)
  decisions.md          optional: technical choices and their reasons, written by the agent
  manifest.toml         what each recipe contributed
  recipes/snapshots/    a copy of every recipe in use, under its name, each file as
                        `<file>.snap` (`recipes/snapshots/python/recipe.toml.snap`)
  recipes/local/        recipes of this project's own
```

```toml
[parts.journal]                  # a part; its name is where its code lives under the package
purpose = "The record of the day. The only part that stores what happened."
uses = ["clock"]                 # the parts its code may use; default []
keeps = { journal = "the SQLite file under the data folder" }   # the stored data it owns,
                                 # and where that lives, in words
built_with = ["SQLite"]          # short labels; default [], read as "plain code"
# optional: test = "<path>" (a test of its own: named, the file must exist and hold a
# `def test_`); path = "<file or folder from the project root>" (its code is there,
# outside the package: the part is run, not imported, so it offers nothing and no part
# with code may use it; a service outside the app may name it in `uses`: it runs it)

[parts."reports/weekly"]         # a part inside another part's folder has its own entry;
purpose = "The week on one page" # the parent keeps its `__init__.py` and loose files
uses = ["journal"]

[parts.clock]
purpose = "What time it is, in one place, so tests can set it."

[parts.turbo]                    # a service outside the app: no code
outside = true
purpose = "The model server on this machine. It may be absent."
# optional: uses = ["<part>"], the parts it calls, and the parts at a `path` it runs

[uses.check-in]                  # one thing the app is for
story = "I type what I'm starting and it records the time."
steps = ["types: worklog fixing the login bug", "sees: the time, and what it ended"]
stores = ["journal"]             # the kept data it changes
# optional: trigger = "<what starts it, in words>" when no person does, and then steps may
# be left out; test = "<path>"; later = true; through = ["<part>", …]

[[misfit]]                       # what does not fit yet, and why it is lived with
kind = "import-not-allowed"      # a finding's code, as `seamful check` prints it; or
                                 # twin (two parts or paths do the same job) or fused
                                 # (one part does several jobs), which only a person sees
about = "clock -> journal"        # what it is about (`subject` in --json)
why = "clock still counts the day's entries; moving it is planned"   # required
```

An unknown section or field is an error. A part's name is where it lives under the
package: `cli` is `src/<package>/cli.py` or the folder `cli/`, and `reports/weekly` is
inside the folder of `reports`. Every file or folder directly under the package is a part
and must be declared; a part inside another exists only when the bones name it or a rule
makes it one, and a file belongs to the deepest part it is in. Names in `keeps` are unique
across the bones.

### Groups and rules

A part may say that others belong to it, and give them all one rule:

```toml
[parts.plugins]
purpose = "Finds the plugins and loads one by name"
members = ["menu"]                                  # parts that belong to it and live elsewhere
each = { uses = ["api"], loaded_by = "plugins" }    # the rule for every member
```

With `each`, every folder or file directly under the part (its `__init__.py` is its own
code) and every part in `members` is a member. A member needs no entry: it is a part the
moment it exists, it may use what the rule names, and its purpose is the first line of its
docstring (with none, a `missing-description` warning). An entry for a member adds `uses`
or `keeps` to the rule. A member uses a sibling or the part it is under only when the rule
or its entry names it; the part's own code may use its members. A part is a member of at
most one part that has a rule. `members` without `each` changes no check. A part with
`members`, no `each` and no code of its own is a label for showing them together: it needs
no file, and is never `module-missing`, `unused-part` or `serves-no-use`. It is a heading
in `seamful map` with no row of its own, and is not counted among the parts in the weight
line or in "N of M parts fit"; its card says it is a label and lists its members.

A part with a `path` may have a rule too, for a folder outside the package whose files or
folders all follow one contract:

```toml
[parts.nodes]
purpose = "The library of steps: each reads one JSON object and writes one"
path = "nodes"
each = { uses = ["db"] }         # no loaded_by: nothing imports them

[parts.scheduler]
outside = true
purpose = "Runs the steps on a schedule"
uses = ["nodes"]                 # it runs them
```

Its members are the folders and `.py` files directly under that path, named
`<part>/<name>` (`nodes/fetch-http`); a name that starts with `_` or `.`, and any other
file, is the part's own code. A member that is a folder with no `__init__.py` takes its
purpose from the one `.py` file directly in it. A member is run, not imported, like its
part. An outside part that names a part at a `path`, or a member, in `uses` runs it: like
every edge of an outside part this is declared and not checked, its card says `RUNS`, and
naming a part with a rule reaches every member for the use cases it serves and makes it
the member's user. A part at a path, and each member, is started from outside and is
never `unused-part`. An entry about the members (`nodes/* -> db`, `outbox: nodes/*`) works
as for any group.

`seamful map` shows the parts under their groups. The parts in no group come first, then
each group under a heading, its members indented:

```
Parts
  part           what it is for                                     lines
  cli            the todo command: every top-level command           1,130   11%
  models         what a todo is: TodoItem, Status and Priority         106         offers 26 names, used by 6 of 6 members of plugins
  http-clients   browsers and agents calling the running server                    outside the app
  plugins/*   6 parts   4,363 lines   43% of the app   3 of 6 keep the rule
    each may use: backends, config, core, models; loaded by: plugins
    server       server plugin: REST API, Web UI and MCP endpoint    1,207   12%
    graph        graph plugin for todo dependency tracking             584         ✗ 2 past the rule
  engine/*   2 parts   827 lines   8% of the app
    models       what a todo is: TodoItem, Status and Priority         106
```

The columns are fixed: the part, what it is for (its first sentence, cut at 60 characters),
its lines, and its share of the app when that is a tenth or more. What a part is built
with, what it keeps and where it is are on its card. A group is every part that has members:
those a part names in `members`, those its `each` rule makes, and the parts directly in its
folder. Its heading is `<part>/*`, how many members it has, their lines and share, and with
a rule how many keep it; the next line is the rule in words. A member that uses what
neither the rule nor its own entry allows carries `✗ N past the rule`, N being the names it
takes there. A part with code that a rule names says how many names it offers and how many
members import it. A group with code of its own also has its row among the parts in no
group. A part's card says `MEMBER OF` with the rule that holds for it, and a group's card
`MEMBERS` and `THEIR RULE`.

`loaded_by` names the one part that may load the members by name: a call of
`importlib.import_module` or `__import__` whose string is, or starts with, the dotted path
of the part or of a member (`f"app.plugins.{name}"`). That is no use of them and makes no
cycle; in any other part it is an `import-not-allowed`. Such a call of a part no rule
holds for is a use like an import. A part's name in any other string is nothing. A member
is reached, for the use cases it serves and for `unused-part`, wherever the part that loads
it is, and what it offers counts as used.

### Pointers

Where a file's place cannot say how code attaches to the bones, a comment does. A pointer
is a comment that holds `seam:` and one of two kinds, after `#`, `//`, `--` or `/*`, in
any text file git tracks or would track, and in every source file of a part, whether
or not git ignores it. It is about the line it ends, or, alone on its
line, about the line below, and it belongs to the part its file is in. In a file in no
part it attaches nothing: `seamful map` lists it under "Code in no part".

```python
@app.command()
def add(text: str):  # seam: use check-in      this is where the use case enters the code
    ...

# seam: writes journal                         this code writes that kept data
connection.execute("INSERT INTO journal ...")
```

| Pointer | Means |
|---|---|
| `seam: use <use-case>` | the function or statement where this use case enters the code; that function is in use, and its part is started from outside. A use case may have several |
| `seam: writes <data>` | this code writes that kept data; in a part that does not keep it, it is a second writer |

Either may name several, with commas between: `seam: writes journal, totals`.

A statement that plainly writes a table needs no comment. Where an `execute`, `executemany`
or `executescript` call is given a statement that starts with `INSERT`, `UPDATE`, `DELETE`,
`REPLACE`, `CREATE` or `ALTER`, the tool reads the table each statement names (`INSERT [OR
…] INTO t`, `REPLACE INTO t`, `UPDATE t`, `DELETE FROM t`, `CREATE TABLE [IF NOT EXISTS]
t`, `ALTER TABLE t`, without quotes or a schema before a dot). When `t` is the name of
something a part keeps, that line is a `seam: writes t` pointer: the keeper's own write in
the part that keeps it, a second writer in any other. A table that is no kept name is a
`write-not-kept` warning as before. So data kept as tables is best named in `keeps` as the
tables are named.

`use` and `writes` must name a declared use case or something a part keeps
(`pointer-unknown` fails otherwise). `seamful agree` records the pointers in
`.seamful/shapes/pointers.txt`, sorted and without line numbers, so a pointer that moves
with its line changes nothing. Each distinct pointer is one line; when several lines of a
file carry the same one, the line counts them
(`writes journal in store (src/worklog/store.py, 3 lines)`). The same file records what each
accepted misfit between two parts covers: one line for each name, in each file, that one
part breaks the bones with: each name an import imports, the dotted start of a string
that names a part, each private name reached
(`misfit import-not-allowed cli -> hours: format_day (src/worklog/cli.py)`).

### What does not fit yet

The bones state what is intended, not what the code happens to do. What does not fit them
yet is a **misfit**. There is one list of them, the `[[misfit]]` entries of the bones,
each with a `kind`, an `about` and a `why`. The tool's findings are the evidence; an entry
accepts one. The code carries no mark.

| `kind` | `about` |
|---|---|
| `import-not-allowed`, `private-reach` | `<from> -> <to>`, one entry for each pair of parts (`entry` is the entry point) |
| `second-writer` | `<data>: <part>`: a part whose code says `seam: writes <data>`, or writes a table of that name, and does not keep it, or an outside part that writes it |
| `cycle` | the parts, with commas between; it accepts any cycle among them |
| `serves-no-use`, `unused-dependency`, `unused-part`, `unused-export`, `use-too-long`, `stub-unfilled`, `missing-description`, `code-outside`, `unreadable`, `use-no-test` | as printed with the finding, in brackets or in its message |
| `write-not-kept` | the file: a part writes a file or a database there, and no `seam: writes` comment in that file says which kept data it is. A write to standard output or standard error (`json.dump(x, sys.stdout)`, or to a name bound to one) is no such write |
| `test-reach` | the part: its tests reach into its private names |
| `entry-no-use` | `entries`: the count of commands and routes with no use case, once a `seam: use` pointer marks any |
| `twin`, `fused` | the parts or file paths: two that do the same job, one that does several. Only a person sees these |

A misfit does not fail. Without its entry, an `import-not-allowed` or a `second-writer`
fails. An entry that no longer matches aworkloghing, or names a part or path that is gone, is
a warning (`misfit-stale`), which `seamful agree --dry-run` says too, with what to remove.
When a cycle is smaller than its entry, or a `twin` or `fused` entry names something that
is gone beside what is left, a warning (`misfit-smaller`) names what to take out of
`about`. The list may shrink freely and grows only with the person's yes: a new entry
needs it (except one that accepts a warning, which never fails and needs none), and so does more under an agreed entry between two parts (another name, another
file, or the same on more lines: `more of import-not-allowed (cli -> hours): parse_day in
src/worklog/cli.py`).

One entry may be about the members of a part: `about = "plugins/* -> core"`, one for each
target, and `about = "<data>: scripts/*"` for a `second-writer`. It accepts exactly what
the pointers file recorded when it was agreed, which member and which name (`misfit
import-not-allowed plugins/* -> core: TodoService by plugins/ai (…)`); at each agree that
list becomes what is still true of it. Aworkloghing else fails: another member, another name,
or a member that was repaired and breaks the rule again. An entry of its own
(`plugins/ai -> core`) accepts that, and needs the yes like any new misfit.

`seamful map` shows the list in one block:

```
Does not fit yet: 6 (9 at the first agree). 16 of 19 parts fit the cutter.
  cli       uses plugins against the cutter (3 lines)   src/todo/cli.py
  core      in a cycle with formatters, plugins, ui
  todos     also written by cli                         src/todo/cli.py
Since the first agree: connections 79 → 71
```

A misfit about a use case (`use-no-test`, `use-too-long`) is in no part, and shows on the
card of each part where that use case enters the code, and in the dry run's `This change
touches …` line when a touched file holds its `seam: use` pointer. A part fits when no
misfit is in it. The first line counts what does not fit now, beside
what the first `agree:` commit held; with nothing that does not fit it is one line,
`Everything fits the cutter: 19 parts.`, or while something fails, `2 things fail; nothing
is accepted as not fitting.` The entries about the members of one part
(`plugins/*`) stand together, where the first of them is. The last line says the parts and connections that
moved between the first `agree:` commit and the latest, read from the bones those commits
hold, and is left out when neither did.

### What can be tightened, what could be a rule, the seam

Loosening the bones needs the person's yes; tightening them needs none, and `seamful map`
says when it has become possible. After the misfits it prints up to four blocks, each only
when it has something to say (`tighten`, `rules`, `seen` and `missing_seams` in `--json`,
each a list whose items carry their lines as `text`; an item of `tighten` names its
`parts`, the others their `set`, such as `plugins/*`, and a missing seam its `targets`,
each `{part, names, members}`):

```
Can be tightened, no yes needed
  cli may use backends and does not: take it out of its uses
  the rule of plugins lets members use api and none does
  plugins/mail keeps the rule of plugins: its entry adds nothing, remove it
  plugins/* -> ui no longer happens for plugins/graph: 1 of 2 members still does
  misfit import-not-allowed (cli -> hours) no longer happens; remove the entry
Could be a rule
  plugins/*   may use only: config, models   4 of 5 keep it
              not: plugins/ai (also uses core)
              would remove: 6 allowed uses
              use no sibling: 5 of 5
              loaded by name only by: plugins
Seen, not something the bones can hold
  plugins/*   4 of 5 offer: register   (not: plugins/ai)
              are used only by: cli, plugins
Missing seam
  plugins/*   the 5 members take 9 names from 4 parts
              models   taken by 5: Task, Status
              api offers 14 names today, 2 of these
```

**Can be tightened** lists what could be taken out of the bones today without changing
what the code may do: a part in `uses` that no import of the part needs (an outside part
cannot be checked and is never listed; a use stands when the entry point imports both
parts, since it may hand one to the other; a test is not the part's code, so what only a
test imports is listed); a part a rule names that no member imports; in a member's entry, a
use the rule gives already (`plugins/mail may use models by the rule of plugins: take it
out of its uses`), or the whole entry when it holds nothing else; a misfit between two
parts, or about the members of a part, that happens for fewer members or names than the
pointers file recorded; and an entry that is stale or smaller, which `seamful check` still
lists as a warning. `seamful agree --dry-run` prints the block for the parts the change
touches (`tighten` in its `--json`), a stale entry apart as before.

The other three are about each set of four or more sibling parts: the parts directly under
one part or folder, with the parts that part names in `members`. The parts of the package
itself are no set, since no part could hold their rule. **Could be a rule**, for a set with
no `each` yet: the fewest parts that hold what at least four in five of them use within
what the bones allow them, who does not keep it, how many allowed uses the rule would take
out of the bones (those that leave the entries, less those the rule names), whether four in
five import no sibling, and the one part that loads them by name. It prints nothing when
the rule would take out none. **Seen, not something the bones can hold**: the names that
four in five of them offer, and the parts that import or load them. **Missing seam**, when
the members take names from four or more parts outside the set: for each such part the
names taken and by how many members, the six most used and a count of the rest; and for a
part the rule names, how many of the names taken elsewhere it offers already. None of this
fails or is applied: a rule is proposed by the agent and decided by the person.

A part may import another only when its own `uses` names it; the entry point (the
package's `__init__.py` and `__main__.py`) is no part and may import any. `uses` that
names an outside part is declared and not checked, and so is what an outside part says it
calls. Allowing a new use needs the person's yes; taking one away tightens the shape and
needs none. A part's interface is what it exports: its top-level functions and classes,
its `__all__`, or for a folder what its `__init__.py` offers. Every use case has a test
that drives the app from outside (`tests/uses/test_<name>.py`, or the `test` it names). A
part has a test of its own only when it names one.

A part serves a use case when a `seam: use` pointer for it is in the part, when the use
case names it in `through`, or when it is reached from one of those through the imports
that exist; an outside part is reached from a part that may use it, and reaches what it
calls or runs. A part that serves
none is a warning (`serves-no-use`). Rewording a use case (its `story`, its `steps`, the
words of its `trigger`) is a plain line of the dry run, `The wording of <name> changed.`,
and needs no yes; a change to its `stores` or `through` needs it.

A use case with `later = true` is planned and not built yet, so the plan stays in the
bones. It needs no test and no `seam: use` pointer, and its `through` and `stores` may
name parts and data that are not declared yet. It serves nothing: a part only it reaches
still gets `serves-no-use`. `seamful map --use` lists it after the others, marked
`later:`, with what it needs that is not declared or not agreed yet, and ends with
`6 use cases, 2 later`. Adding, changing or removing one is a plain line of the dry run
and needs no yes; taking `later` off is a new use case.

## Languages

The language recipe's layout names the language (`language = "python"`), and that
language alone reads the code. Each supplies the same things for each part: its files,
its imports of other parts with the names taken and where, what it exports with a
signature and a line of description, where another part reaches what it keeps private, its
lines, the functions something outside starts, its plain writes with the table named, and
its loads by name. The `seam:` pointers are read the same in every language.

| | A part | Offers | Private reach |
|---|---|---|---|
| Python (`python`) | a module or package under `src/<package>` | its top-level names, or `__all__` | `_name` from another part |
| TypeScript (`typescript`) | a file or folder directly under `src` (`--param root=` names another); a folder's `index.ts`, or what its `package.json` points at, is its face; `src/index.ts` is the entry point | what its face exports | importing a file inside another part's folder past its face |
| Go (`go`) | a package: a folder under the folder of `go.mod` (`--param root=` names another) holding `.go` files beside its tests, named by its path (`internal/tui`); the `package main` folders are the entry point | its capitalised names | importing an `internal/` package from outside the tree of its parent |
| Rust (`rust`) | in a workspace, a member crate, named by its path (`crates/sim`); in one crate, a top-level module (`src/store.rs` or `src/store/`), with `lib.rs`, `main.rs` and `src/bin/` the entry point; `--param unit=crate\|module` chooses, else `Cargo.toml` does | `pub` items; a module also offers what its crate sees (`pub(crate)`) | a path through a module its parent keeps private |
| Swift (`swift`) | a SwiftPM `.target` in the package graph `--param package_file=` starts (default `Package.swift`), named by its module (`Store`); the code in no target and each executable target are the entry point | `public`, `open` and `package` declarations | a `@testable import` that uses another part's `internal` names, but from the part's own test target |
| Bash (`bash`) | a script or a folder of scripts under the root (`--param root=` names another), named without `.sh` or `.bash` | a program its dispatched commands, a library its functions | calling a function that starts with `_` of a library it sources |

TypeScript is read with tree-sitter, with no Node needed. `.ts`, `.tsx`, `.mts` and `.cts`
are source and `.d.ts` is not; `*.test.ts`, `*.spec.ts`, `__tests__/` and the layout's
tests folder hold tests. Imports are `import … from`, `import "…"`, `import type`,
`export … from`, `import("…")` (a load by name when its string is built) and `require("…")`;
relative paths, the root `tsconfig.json` `paths` and `baseUrl`, and the project's own
packages by name are resolved to files, and any other name is a package, checked against
`package.json` for `unused-dependency`. A signature is the declaration's parameters and
return type on one line, cut; a description is the first line of the `/** */` comment
before it, or else of the `//` lines directly above it. What starts the app: the files a `package.json` points at with `bin`, `main`
or `exports`, and functions a top-level call registers on an object the file makes or
imports from the app (`app.get("/x", …)`). Plain writes are `writeFile`, `appendFile` and
`createWriteStream`, and `.run`, `.exec`, `.prepare` and `.query` given a statement that
changes what is stored.

Go is read with tree-sitter, with no Go needed. `_test.go` files are tests, and so is
every Go file under the layout's tests folder; `testdata`, `vendor`, folders starting with
`_` and folders with a `go.mod` of their own are not read. An import path that starts with
the module path names a part; any other but the standard library is a dependency, matched
to the longest module the `require` of `go.mod` names (those marked `// indirect` apart),
for `unused-dependency`. The names an import takes are those the file uses as `pkg.Name`.
A part offers its capitalised functions, types (a struct as a class, with its exported
fields and methods), consts and vars; a signature is the parameters and results on one
line, cut, and a description is the first line of the comment block directly above, or
above the group a const, var or type is in. What starts the app: each `func main`, as the
command its folder names; a function given in a field of a value whose type is another
package's (`&cobra.Command{RunE: func…}`); and a function passed to a method call at the
top level, in `init` or in `main` (`http.HandleFunc("/x", h)`). Methods a library calls
through an interface it is given are not seen. Plain writes are `os.WriteFile`,
`os.Create`, `os.CreateTemp`, `os.OpenFile` with a flag that writes and `ioutil.WriteFile`,
and `Exec`, `ExecContext`, `Prepare` and `PrepareContext` given a statement that changes
what is stored. A use case's test is `tests/uses/<name, - as _>_test.go`, a package of its
own that `go test ./...` runs, since a use case crosses packages; it holds a test when it
has a `func Test…`.

Rust is read with tree-sitter, with no Rust needed. Only the files under each crate's `src`
are its code, and only the crates the workspace names are read (a vendored crate it
excludes is none); a crate's `tests` folder, `#[cfg(test)]` modules and `#[test]` functions
hold tests. A use of another part is a path into it: `use crate::store::…`, `crate::store::x`
in code, `super::` and `self::` resolved and a name a `use` gives followed; as crates, a
path that starts with a crate the crate depends on by `path`, directly or through
`[workspace.dependencies]`, `-` written `_`. Paths of more than one name in a macro's tokens
are read too; what a macro makes is not. The names taken are the first past the modules of
the part, and through a glob every name the file mentions. Dependencies are the `[dependencies]` of `Cargo.toml`, and of a workspace its
`[workspace.dependencies]` with those of each member named without a glob, for
`unused-dependency`; dev and build dependencies are never reported. A part offers
functions, structs and enums (as classes, with their offered fields), traits, type aliases,
consts, statics, the methods of an `impl` of no trait, macros with `#[macro_export]` and
`pub use` re-exports, each only when every `mod` on its way is offered too; a signature is
the parameters and return type on one line, a description the first sentence of the `///`
lines above, and a part's purpose its `//!` lines. What starts the app: each `fn main` of a
command (`main.rs` by the package or its `[[bin]]`, `src/bin/x.rs` as `x`), and a function
handed to a method called on what a type of another crate makes (`Router::new().route("/x",
get(list))`). Plain writes are `fs::write`, `File::create`, an `OpenOptions` chain that sets
`.write(true)`, `.append(true)` or `.create(true)`, and `execute`, `execute_batch`,
`prepare` and `prepare_cached` given a statement that changes what is stored, outside test
code. A use case's
test is `tests/<name, - as _>.rs`, an integration test that `cargo test` runs; it holds a
test when it has a `#[test]`.

Swift is read with tree-sitter, with no Swift toolchain needed. The package graph is the
manifest `package_file` names and every manifest its `.package(path:)` dependencies lead
to; a package it does not reach is not read. A manifest is read as written: a target whose
name or path is computed, or that narrows its files with `sources:` or `exclude:`, is
`unreadable` on its manifest line. A part's files are under its `path:`, or
`Sources/<name>` (or `Source`, `src`, `srcs`), or `Sources/` itself in a package of one
target; C targets, system libraries, binaries, plugins and macros are no parts. Code in
no target is the entry point's, but under a package's source roots, or in a package
outside the graph, where it is nobody's. A file under a folder named `Tests` or ending in
`Tests` is a test. `import Store` takes the names `Store` offers that the file uses. A part
offers its `public`, `open` and `package` functions, types with their public members (of
its extensions too, and of extensions of other types under that type's name), typealiases
and values; a signature is the declaration up to its body on one line, a stored
property's its written type without its initial value; a description is the first sentence
of the `///` or `/** */` comment above, and a part's purpose the comment at the top of the
file named after it. Dependencies are the products the graph's non-test targets name from
remote packages, imported under their name, for `unused-dependency`; any other import is
the system's. A `@testable import` that uses another part's `internal` names is a private
reach, but from the test target named `<Part>Tests` or the one whose only local dependency
is the part. What starts the app: a `@main` type, each executable target's `main.swift`,
and the `perform()` of an `AppIntent` (or a protocol whose name ends in `Intent`), the
`appShortcuts` of an `AppShortcutsProvider` and the `run()` of a `ParsableCommand`. Plain
writes are `.write(to:)`, `createFile`, `FileHandle(forWritingTo:)` or `(forUpdating:)`,
and `execute`, `statement`, `prepare`, `sqlite3_exec` and `sqlite3_prepare*` given a
statement that changes what is stored. A use case's test is
`<use_tests>/<UseName>Tests.swift` in one test target; it holds a test with an `@Test`, or a
`func test…` in an `XCTestCase`. A new part is a `.target` added to the `package_file`
manifest.

Bash is read with tree-sitter, with no shell needed. A script is a `.sh` or `.bash` file, or a
file with no suffix whose `#!` line names bash or sh; `.bats` files and the layout's tests
folder hold tests. There is no entry point: every script is in a part. A script with a `#!`
line is a program, which offers the literal arms of the `case "$1"` it dispatches by, at its
top level or in a function its top level calls, written `command <name>` in the interfaces
file; one without is a library, which offers its functions, those starting with `_` apart,
each with `()` and the comment above it. A part uses another by sourcing it or running it
through a path from the script's own folder: `$(dirname "$0")`, `${BASH_SOURCE%/*}`,
`$BATS_TEST_DIRNAME`, or a variable or function of the file that holds one, followed by a
literal path. Sourcing takes the functions the file calls; running or naming a script takes
its path. A path that goes on with a variable past a folder, or names a folder, is a load by
name of the part at that folder. A path from the working folder or `PATH` is not followed,
and a program found there is no dependency: bash has none. Calling another part's `_name`
is a private reach. What starts the tool: each program no other part runs or loads by name,
and the commands it dispatches. Plain writes are a redirect with `>`, `>>`, `&>` or `>|`, and
`tee` given a file; not to `/dev/…`, a file descriptor or a variable set from `mktemp`. A
part's purpose is the comment block at the top of its first script. A use case's test is
`<use_tests>/<name>.bats`; it holds a test with an `@test`. A new part is a library,
`<name>.sh`: a file written by `agree` gets no mode to run. Not read: what a program reads
from its environment, and a script with no suffix outside the root.

Every reader that uses tree-sitter reads a file whose parse errors all sit inside function
bodies, with no `}` missing: what it declares is intact. `map` names each such file and
the line, since a use or a write inside the broken expression may be missed. Any other
parse error makes the file `unreadable`.

Python only, for now: `seamful map --use <name> --draft` and the path `map --use` follows
from a `seam: use` pointer (TypeScript, Go, Rust, Swift and bash print that this is not available yet), the dry
run's line on which parameters of a function changed, and stubs (`stub-unfilled`).

## Commands

| Command | Does |
|---|---|
| `seamful init` | git, `AGENTS.md`, `.seamful/` with a commented `bones.toml` |
| `seamful recipes [query]` | lists recipes; outside a project, those of the bank and `$SEAMFUL_RECIPES_PATH`; with a recipe's name, its params and its guide. A recipe declares each param in `[params]` with its default, or with none as `name = { about = "what it is" }`, which `seamful add` asks for by those words; a command may be `{ run = [...], when = "<file>:<key>" }`, kept only when the project's file has that key |
| `seamful add <recipes...> --param name=value` | scaffolds a set of recipes, one commit each, and drafts their suggestions into `.seamful/bones.toml` (`--dry-run` to plan); `--adopt` is for code that already exists: it writes each recipe's manifest entry and a snapshot of it (every file named `<name>.snap`), and none of its scaffold; when the bones declare no part yet it drafts one `[parts.<name>]` per part found in the package, with an empty `purpose` and `uses` from today's imports: a to-do list, agreed by nothing; a recipe whose shape is the text of a file the app does not have is refused, and nothing is written |
| `seamful agree <label>` | checks the shape, writes `.seamful/shapes/`, commits everything under the project folder as `agree: <label>` (in a larger repository, nothing outside it); the agreed shape is what the most recent `agree:` commit holds, so a plain `git commit` agrees nothing; `--dry-run` says what stops it, then in plain words what would change (a summary when that is more than 40 lines; `--all` prints every line; changed functions and fields stand under the name of their part, `[cli]`, as in the interfaces file; a function whose signature changed is one line that says which parameters were added, removed or changed, and `--all` prints both signatures), for each part the working tree touches, compared with HEAD, what does not fit in it yet (`This change touches cli, which has 1 thing that does not fit yet: …`; at most two are named, then `and 3 more (seamful map cli)`), what can be tightened in those parts with no yes, where what the change adds fits (see below), what it weighs against the last agree (`Since the last agree: …` once there are commits after it; a rule's uses count once among the connections, and a member adds what its own entry names), and whether the person's yes is needed and for which kinds of change (taking away an allowed use, a dependency or a misfit tightens the shape and needs none); after the sentences come three lists, each only when it has lines: `May now use` (needs the yes) and `May no longer use` (needs none), a line for each part as `<part> -> <what>`, judged from what each part is said to use before and after with the rules and the entries of members applied, so a rule that gives every member what its entry gave it needs no yes and one that gives any member more does; and `Newly accepted as not fitting` (needs the yes), a new entry as `<kind> (<about>): <why>` and more under an agreed one; a rule that comes, changes or is withdrawn is a sentence of its own (`New rule for plugins: each member may use api; plugins loads them by name.`), and withdrawing one always needs the yes; with a failure its last line says it cannot be agreed until that is fixed |
| `seamful check [--strict]` | compares the code with the agreed shape and runs the recipes' lint, format check (a warning) and tests, and ends with what ran and how each command went (`Checked: structure, shapes, lint failed (58), format passed, tests passed (347).`; the count is the one the command printed, when it printed one); a failing test fails, and is only pending while a stub is unfilled; `--strict` fails on stubs too, and then on such a test; what does not fit yet does not fail and is listed under `does not fit yet (N)`; a source file of a part that its language cannot read fails, since the recorded shape would leave it out; warnings (what nobody uses, a part reading another's private names, also through an object when exactly one part the file imports defines the name, a test doing the same, a plain write to a file or a database in a file with no `seam: writes` comment, commands and routes with no use case, source files that belong to no part, use cases that are half described or have more than 8 steps, a part that serves no use case) never fail |
| `seamful map [name]` | the parts as a table under their groups (see "Groups and rules"), a line for each part that has source files git ignores (they are read like any other, are in no agreed commit, and are never counted as a change), the code in no part, the source in other languages that the tool does not read, how many things do not fit yet and how many parts fit, how many parts the last ten agreed changes touched (the median and the most, from the files each changed), what can be tightened, what could be a rule and the seam (see above), what is worth a look (every warning but the format check's, which like lint and the tests is `check`'s to run, and a misfit entry that is stale or smaller, which stands with what can be tightened; several `missing-description`, and several `test-reach`, are one line with their count and parts, and `check` lists each; a folder of unread source or of code in no part names its files when there are three or fewer), the next step and the app's weight; with a part, or the path of a file in a part, its card (what it offers, needs and keeps, what does not fit in it, and the tests to run before changing it: its own, those of its use cases, and the test files that import it); `--use [name]` follows a use case through the parts along the path the tool can follow from its `seam: use` pointers (with a `shares` line naming the other use cases whose pointer is on the same function: `shares` in `--json`), and without a name lists every use case with its path and hops, and for a use case that is not agreed yet the parts and data it needs that are not agreed either; `--use <name> --draft` drafts the block of a use case that has a `seam: use` pointer, by following direct calls from that function or statement through the imports to a depth of 8 (only code that runs: a function or class defined inside another is followed when the code around it calls it, returns it or hands it on, and an import inside a function binds its name there only): each first step into another part is a hop, a `seam: writes` pointer reached adds to `stores`, and it prints the whole `[uses.<name>]` block to paste (with `through` only when the keeper of something it stores is not reached through the imports, or the bones name parts there already), the path it followed, how what it stores differs from the bones, and how many calls through objects it could not follow; `--entries` lists the functions where something outside starts the app (what the entry points run, what is called under `if __name__ == "__main__":`, that comparison and no other, top-level functions with a decorator such as `@app.get(...)` or `@cli.command` that is an attribute of a name the file assigns (`app = typer.Typer()`) or imports from the app's own package (`from .app import router`), so `@tenacity.retry`, `@pytest.fixture` and `@click.command()` straight from the module make none, and top-level functions registered by a call of such a name that is a statement by itself and is handed the function by name: `app.add_command(run)` at the top level of the file, or a decorator applied by hand, `app.command()(run)`, anywhere in it), each with its part, place and every `use` pointer it carries (`uses` in `--json`), or a dash when it has no use case: it is a function that carries no pointer, calls no function that carries one nor an object its file makes beside one, and is called by none in its file; such a function is in use, its part is started from outside, and the interfaces file records its name without its parameters (`add(…)`), so a new flag on a command changes no shape; `--data` shows who owns what the app remembers and where it is; `--imports` prints who imports whom today, by part, which is what `uses` is written from |
| `seamful view [--at REF] [--out PATH] [--no-open]` | one HTML page, in one file that loads nothing, that shows the person the architecture: the parts as tiles sized by their lines, each with what it is for on one line when there are ten parts or fewer, and under it while pointed at or focused when there are more, a part with a rule as a band around what its members may use, and as lines only what a rule does not say: an allowed use, and in red what does not fit (a second writer's line is `also writes <data>`); an outside part says which way its lines go (`the app calls it`, `it calls the app`, `it runs these`), and what it runs is joined to it by a dashed line, to the band of a part with a rule; the top line counts what is worth a look, which the side lists as `seamful map` does, closed when it is more than five; beside it the lists `Does not fit yet`, `Can be tightened`, `Could be a rule`, `Seen, not something the bones can hold`, `Missing seam` (each only when it has items), the use cases and what did not fit at each agreed change, and choosing an item lights its parts in the picture; in an app of more than fifteen parts an allowed use is drawn only for what is chosen or pointed at; `--at` shows the tree at a commit, with no findings, and fails with `the bones at <commit> are in an older language and cannot be shown` when they are |

Before its change lines, `seamful agree --dry-run` prints `Where it fits` once something
is agreed: each part that is new, or may now use something it could not, as its row of the
Parts table, under the heading of its group when it is a member, then what it uses and who
uses it. `+` stands before a part that is new and before each use that is new; a part that
only loses something is not shown, and a new label has no row. What a rule gives a member
is in the heading, and its line says `what the rule gives` and then what its entry adds.

```
Where it fits
  plugins/*   7 parts   4,368 lines   43% of the app   4 of 7 keep the rule
    each may use: backends, config, core, models; loaded by: plugins
+   hello     hello plugin: greets whoever lists their todos       5
      uses: what the rule gives
      used by: nothing
+ reports     weekly numbers from the todos (no code yet)
      uses: + core
      used by: + cli
```

In `--json` it is `where`, a list of `{part, new, uses, new_uses, used_by, new_used_by}`.

Every command takes `--json`. `seamful map --json` holds what the page of `seamful view`
is drawn from: beside the parts (`modules`, each with `label`), `groups` as
`{name, uses, loaded_by, members, past}` (`uses` and `loaded_by` are the rule, null for a
group with none; `past` is, for each member past the rule, how many names it takes there);
each use case with `enters`, the parts where its `seam: use` pointers are; each misfit with
`by`, the names each part takes (`{part: [names]}`, empty for a misfit that is not between
two parts) and `enters`, for one about a use case the `{part, file}` of each of its
`seam: use` pointers; and `agreements`, each agreed change with its `label`, `commit`, the `misfits`
its bones held (as `kind: about`) and its `parts` (name, and whether it had a rule), both
null when its bones are in an older language. The overview of a commit (`view --at`) holds
every `[[misfit]]` entry of its bones in `misfits`, with what the code there shows of it.

