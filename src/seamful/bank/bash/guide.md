# Bash

Seamful reads bash with tree-sitter: it needs no shell to read, only to run the tool's own
format check and tests. A small tool of scripts has bones like any app: its parts, what
each may run, the data it keeps, and its use cases.

What it reads:

- A script is a `.sh` or `.bash` file, or a file with no suffix whose `#!` line names bash
  or sh (`#!/usr/bin/env bash`). A part is a script or a folder of scripts directly under
  the root (`--param root=<folder>` names another), named without `.sh` or `.bash`. `.bats`
  files and the `tests` folder hold tests.
- A script with a `#!` line is a program: something runs it. It offers the commands its
  `case "$1"` dispatches, at its top level or in a function its top level calls
  (`main "$@"`): the literal arms, an option (`-h`) or a pattern (`*`) apart. A script
  without one is a library: something sources it. It offers its functions, those starting
  with `_` apart, each described by the comment block directly above it.
- A part uses another by sourcing it or by running it, through a path from the script's
  own folder: `"$(dirname "$0")/lib.sh"`, `"${BASH_SOURCE%/*}/x"`, `$BATS_TEST_DIRNAME`,
  or a variable or function that holds such a path. Sourcing takes the functions the file
  calls. A path that goes on with a variable past a folder, `"$here/connectors/$name"`, or
  that names a folder of scripts, is a load by name of the part at that folder: a rule
  with `loaded_by` says which part may do it. A path from the working folder or found on
  `PATH` is not followed; what it runs is outside the tool.
- What starts the tool: each program no other part runs, and the commands it dispatches.
  A program another part runs, or a member of a folder another part loads by name, is
  started by that part.
- Calling a function that starts with `_` of a library another part sources is a private
  reach.
- A plain write is a redirect that writes a file (`>`, `>>`, `&>`) and `tee` given a file;
  not to `/dev/…`, to a file descriptor, or to a file `mktemp` made. Reading a config file
  is no write: say what the tool keeps in `keeps`.
- A part's purpose is the comment block at the top of its first script, after the `#!`
  line.

Write a tool's scripts so the bones can see them:

- Find the tool's own files from the script's folder, never from the working folder.
- When a folder of scripts is run by name (plugins, connectors), make it a part with a
  rule (`each = { loaded_by = "<the dispatcher>" }`), and write the contract the members
  follow, argv, stdin, environment, stdout and exit code, in the header comment of the
  part that runs them. Changing that contract is changing the tool.
- Dispatch the commands of a program with one `case "$1"`, so they are its offers.
- Put a function more than one program needs in a library (`lib/*.sh`, no `#!` line) and
  source it, instead of copying it.
- Errors go to stderr, and the exit code says what went wrong: 0 done, 1 failed, 2 used
  wrongly.
- Hand a secret to a program on stdin or a file descriptor, never in its arguments.

When a part stops being a script: over about a hundred lines with more than straight
control flow, when it needs data structures (nested records, parsing JSON or INI in awk),
or real error handling across steps (retries, failures reported per item). Rewrite that
part only, keep the contract it is run by, and ask the person: it changes `built_with`
and may add a language recipe.

Tests: a use case's test is `tests/uses/<name>.bats`; it holds a test when it has an
`@test`. Run the tool through `run` and check `$status` and `$output`; put stubs of the
programs it calls outside the tool first on `PATH`.

Not yet for bash: what a program reads from its environment is not recorded as what it
offers, a script with no suffix outside the root is not counted as code in no part, and
`seamful map --use <name> --draft`, the parameters a dry run names and stubs are not read.
ShellCheck is not run: it takes files, not a folder, and a recipe command has no glob.

The commands it runs: `shfmt -d <root>` for format and `bats -r <root>` for tests, which finds every `.bats` file under the root.
