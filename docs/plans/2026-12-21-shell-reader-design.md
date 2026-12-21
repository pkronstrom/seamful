# Reading shell scripts: design

Status: built. Date: 2026-12-21. Reviewed by GPT-6.3 Astra (high); scriptlet practice
researched from the Google Shell Style Guide, ShellCheck, bats-core, clig.dev and the
git, kubectl and gh plugin patterns.

## Goal

Seamful reads bash, so a small tool made of scripts is held to its bones the way an app is:
the same bones, the same gate, the same findings. There is no lighter mode. The first tool is
squire (`~/Projects/own/formulae-arcanae/skills/squire`): a 260-line dispatcher that reads
`channels.ini` and runs one connector per channel from `connectors/`, handing it the message
through `SQUIRE_*` variables.

Done when squire is adopted with the skill only, and `seamful map`, the agree dry run and
the misfit list work on it.

## The model: running a script is using it, with no change to the bones

The draft removed the rule that a part at a `path` "is run, not imported" and that no part
with code may use it. The review showed that is not needed: a tool's scripts are ordinary
parts under the module root, and a reader may report running one as a use, as an import is.
The `path` exception is spread over the bones check, the shapes, `unused`, the dry run and
the view, and Python cannot see a subprocess call, so removing it would allow uses no reader
records. It stays as it is.

```text
 [parts.squire]  a program: offers its commands
 ┌─────────────────────────────┐  runs "$(self_dir)/connectors/…"  ┌──────────────────────┐
 │ command send, receive, …    │ ────── load by name ─────────────▶ │ [parts.connectors]   │
 │ keeps: channels             │                                    │ each = { loaded_by = │
 └─────────────────────────────┘                                    │   "squire" }         │
                                                                    │ ntfy, telegram       │
                                                                    └──────────────────────┘
```

## What was built

- **Scripts.** A `.sh` or `.bash` file, or a file with no suffix whose `#!` line names bash
  or sh, directly or through `env`. A part is a script or a folder of scripts directly under
  the root, named without its suffix. `.bats` files and the tests folder hold tests; a bats
  file is parsed with each `@test "…" {` read as a function.
- **No entry point.** Every program is a named part. The entry point is exempt from the
  rules of `uses`, so a dispatcher there would escape them.
- **Offers.** A program (a `#!` line) offers the literal arms of its `case "$1"`, at the top
  level or in a function the top level calls, as `command <name>`; a library offers its
  functions, `_name` apart, as `name()`.
- **Uses.** Sourcing or running a project file through a path from the script's own folder
  (`$(dirname "$0")`, `${BASH_SOURCE%/*}`, `$BATS_TEST_DIRNAME`, or a variable or function of
  the file holding one). A use always records a name: the functions sourcing takes, else
  the path, so a use that breaks the rules is never recorded empty. A path that goes on with
  a variable, or names a folder, is a load by name of the part at the folder; the load a
  rule's `loaded_by` allows is no use, as in TypeScript.
- **Not followed:** paths from the working folder or `PATH`. What they run is outside the
  tool and is no dependency.
- **Started:** each program no other part runs, sources or loads by name; a member of a
  folder loaded by name is started by its loader.
- **Writes:** `>`, `>>`, `&>`, `>|` and `tee` to a file; not `/dev/…`, a descriptor, or a
  variable set from `mktemp`. Always unnamed.
- **The recipe:** `bash`, with `shfmt -d` for format and `bats --allow-empty-suite -r` for
  tests over the root. Its guide carries the scriptlet practice: find the tool's files from
  its own folder, a rule for a folder of plugins with the contract in the header of the part
  that runs them, one `case "$1"` per program, libraries without a `#!` line, errors to
  stderr with 0/1/2, secrets on stdin, and when a part should stop being a script.

## Left out, and why

- **What a program reads from its environment as an offer.** "Read and never set" also
  catches defaults, locals and `HOME`; both remedies, a list of standard names or a prefix
  param, add a concept. Better evidence later: what the caller exports and the callee reads.
- **ShellCheck.** It takes files, not a folder, and a recipe command is an argument list
  with no glob. Running it needs the source files passed in by the tool, which is a new
  recipe concept.
- **Scaffolding a new tool.** This slice adopts; a file `agree` writes gets no mode to run,
  so a new part is a library, `<name>.sh`.
- **A script with no suffix outside the root** is not counted as code in no part:
  `Language.is_source` sees only a path.
- **More recipes.** A `plugins` or `bash-cli` recipe would be a second name for a group with
  `loaded_by`, so the patterns live in the guide.
- `map --use --draft`, parameters in the dry run, stubs.

## Open

- Messages still say "imports" for a run. A word per language would be a new concept for
  one word; it stays until a second reader needs it.
- Whether two-part bones pay for themselves on a tool this size is for the squire adoption
  to show.
