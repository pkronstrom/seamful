# Technology and recipes

## Does this technology need a recipe?

A library is just a dependency and a line in `.seamful/decisions.md`, unless it brings
something that should be agreed or set up. A technology needs a recipe when it:

- keeps data (a database, a file format the app owns);
- is reachable from outside the app (routes, commands other programs call);
- needs secrets or an account;
- needs its own tooling or configuration.

A screen library or an argument parser needs none. A database does: without a recipe
its tables are not part of the agreed shape, and a new column goes unseen.

## When it needs one and none exists

`seamful recipes` lists what there is. If the technology needs a recipe and none is
listed, tell the person and ask. Do not go ahead without asking, and do not write one
unasked:

> There is no recipe for <technology> yet. With one, <what would be recorded and
> checked, in a sentence>. Shall I add a small one for this project now, or go on
> without it?

- **Add one:** write a local recipe (below), show it in two lines, then `seamful add`.
- **Go without:** record in `.seamful/decisions.md` what is therefore not checked.

A local recipe that works well can be offered to the seamful bank later; that is the
person's call.

## Writing a local recipe

A folder `.seamful/recipes/local/<name>/` with a `recipe.toml`, and beside it whatever
it scaffolds. Commit it, then `seamful add <name> --param <param>=<value>` (the tree
must be clean; `--dry-run` shows the plan).

```toml
name = "sqlite"
role = "capability"              # language | framework | capability | interface | packaging | infrastructure | delivery | cross-cutting | tracking
provides = ["sql-store"]         # what it offers other recipes, by name
needs = ["python"]               # recipes or offered names it requires; a trailing ? makes one optional

[params]                         # "" means the person or you must give it with --param
module = ""                      # params of the recipes it needs (such as package) are inherited

[[scaffold]]                     # optional steps, run in order
op = "files"                     # copies templates/ into the project; fails if a file exists
from = "templates/"

[[scaffold]]
op = "set"                       # one key in a TOML file; tables merge, lists are unions
file = "pyproject.toml"
key = "tool.pytest.ini_options.testpaths"
value = ["tests"]

[[scaffold]]
op = "deps"                      # through the package manager
add = ["some-library"]
dev = ["some-tool"]

[suggest.parts.db]               # optional: a part to draft into the bones
purpose = "Storage"

[[shape]]                        # optional: something to record and keep agreed
name = "schema"
file = "schema.sql"              # written under .seamful/shapes/
produce = "builtin:file:src/{package}/{module}.sql"
```

`{name}` in any value, template path or template file is replaced by that parameter.

`produce` is one of:

- `"builtin:file:<path>"`: the text of a file you maintain, such as the tables or an
  API description. Any change to that file then needs `seamful agree`.
- an argument list, such as `["python", "-m", "{package}.db", "dump-schema"]`: a
  command that prints the shape. It must print the same text for the same code.

Keep a recipe to what must be recorded, checked or set up. How to use the library
well belongs in a short `guide.md` or a `patterns/` folder next to `recipe.toml`.
