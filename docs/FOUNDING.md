# Seamful: founding document

Status: version 0.1.0. It reads Python, TypeScript, Go, Rust and Swift apps, and tools
made of bash scripts. Everything in this
document describes what is built, except the section
[Planned and not built](#planned-and-not-built).

The tool was reshaped after five trial adoptions (see
[What the trial adoptions showed](#what-the-trial-adoptions-showed)). The language of
the bones was then made smaller in five stages, all built and described here; where the
build differs from their design is in
[What the smaller language built](#what-the-smaller-language-built).

## What seamful is

Seamful is a skeleton to grow an app on, and a guard against organic bloat. One person
and their coding agents use it to agree what the app's parts are, and to see every
later change to that shape before it is accepted.

It is not a code-review tool and not a debt scanner. It does not find what is wrong
with an app. It holds the shape that was agreed and shows what departs from it.

> Recipes suggest. The bones decide. Shape files record. `check` compares.
> `agree` accepts.

It has three pieces:

- **A CLI** (`seamful`) that is deterministic and never calls a model.
- **Recipes**, the building blocks: a language, an interface, a database. Each is a
  folder with a small TOML file and supporting files.
- **One agent skill** (`skills/seamful/`) that carries the judgment.

The repository also holds a pane for Claude Code (`pane/`) that shows
`seamful map --json` beside the chat.

## The model in four words

| Word | What it is |
|---|---|
| **Cutter** | `.seamful/bones.toml`: the parts, what each may use, what data each keeps, the use cases. It states what is intended, not what the code happens to do. |
| **Rig** | How code attaches to the cutter: folders by default, and `seam:` comments (pointers) where position cannot say. |
| **Overhang** | What does not fit the cutter yet. One word for it everywhere: a **misfit**. The list shrinks freely and grows only with the person's yes. |
| **Gate** | `seamful agree`. Every change to the shape passes it. |

This is the reflexion model with a shrink-only baseline (see
[Sources of ideas](#sources-of-ideas)).

## The two design rules

Every change to seamful itself is checked against these.

1. **A new concept is admitted only if it replaces one or removes a manual step.**
2. **The agent supplies judgment only:** what a part is for, the use cases, which two
   things are the same job, the person's yes. Everything derivable is computed by the
   CLI, with no model, fast.

Before 1.0 there is no backwards compatibility: what the model does not use is
removed.

## What a change costs

Once an app is on its bones:

| The change | What it costs |
|---|---|
| Work inside a part | Nothing. `seamful agree --dry-run` says "Nothing would change in the shape." Commit with git. |
| A new or changed exported function | One `seamful agree "<label>"`, and no stop. |
| A new part under a rule (a member) | No line in the bones. One `seamful agree "<label>"`, and no stop. |
| A new use case | About four lines in the bones, one `seam: use` pointer, one test, and one stop for the person's yes. |

The dry run decides which row applies. These changes need no yes: a line of a shape
file (a function, a field, a `use` pointer), wording of the bones that changes no
meaning, `built_with`, where a test is, a use case planned for later, and whatever
only tightens (see philosophy 9). Every other change needs the person's yes: parts,
what any part may use (judged part by part, with the rules applied), a rule that is
withdrawn, a purpose, outside services, stored data, use cases, dependencies, a new
misfit, and more names or lines under an accepted one.

---

# Part 1: Philosophy

1. **The tool is deterministic; the agent judges.** Seamful computes what fits, what
   was written, what changed and what fails. Everything that needs judgment goes to
   the agent driving it.

2. **Recipes suggest; the project decides.** A recipe proposes parts and never
   dictates them. The only binding shape is the project's own bones file.

3. **The shape is agreed before it is built, and changes only by agreement.** A
   change to the bones or the shape files is one labelled `agree:` commit. Nothing
   prevents an agent from agreeing with itself. What seamful gives is that it cannot
   happen unseen: the commit is labelled, and a plain commit agrees nothing.

4. **Shapes are recorded from their real source.** The interfaces come from the code,
   the pointers from the comments in it, a schema from the file the app applies. The
   tool produces the record and compares it, so it cannot disagree with the code for
   long. What the tool cannot see is said plainly (see [Known gaps](#known-gaps)).

5. **Each piece of guidance lives in the strongest mechanism that can hold it.** A
   check beats a rule. What loads into every session is paid for in every session,
   so the `AGENTS.md` that `seamful init` writes is a dozen lines.

6. **The agent asks about the product and proposes the technology.** The person is
   asked what the thing should do, for whom, and what it must not do. The agent
   suggests the technology, with a reason each. A choice that costs money, creates an
   account or is hard to leave goes to the person.

7. **The project does not depend on seamful.** Seamful adds a `.seamful/` folder, an
   `AGENTS.md` when there is none, and `seam:` comments in the code. Remove those and
   a normal project remains, without its architecture record.

8. **Small, vertical steps, and the person tries the result.** Agents make the
   smallest complete change and say what they left out. Passing checks do not make
   work done. The person trying it does.

9. **The bones are a ratchet: loosening needs the person's yes; tightening what
   exists is free and pointed out.** Taking a part out of a `uses` list, removing a
   dependency, and removing a misfit or making one smaller need no yes, and the dry
   run then ends "No yes needed: this tightens the shape, and nothing in it is
   loosened." What can be tightened today is listed by `seamful map`, and by the dry
   run for the parts a change touches. A rule (`each`) holds parts that do not
   exist yet, so a shape once agreed does not loosen as the app grows.

---

# Part 2: Design

## A project

```
PRODUCT.md              the person's: what it is for, for whom, what it must not become
AGENTS.md               says this is a seamful project and where things are
.seamful/
  bones.toml            the bones; changes only through `seamful agree`
  shapes/               shape files, written by `agree` (interfaces.txt, pointers.txt, ...)
  decisions.md          optional: technical choices and their reasons, written by the agent
  manifest.toml         what each recipe contributed
  recipes/snapshots/    a copy of every recipe in use, each file as `<name>.snap`
  recipes/local/        optional: recipes that belong to this project
```

`seamful init` writes `AGENTS.md`, the manifest and a bones file that holds only a
commented example. `PRODUCT.md` and `decisions.md` are written by the agent. Search
tools skip hidden folders, so `AGENTS.md` names the paths. The CLI and the skill are
installed once for the person, not per project (see `README.md`). The skill is a
short core every session reads (`SKILL.md`) and nine chapters, each read in its moment.

## The bones

Three sections: the parts, the use cases, and what does not fit.

```toml
[parts.orders]                   # a part; its name is where its code lives
purpose = "Order rules"          # required
uses = ["store", "stripe"]       # the parts its code may use; default []
keeps = { orders = "the SQLite file under the data folder" }   # the stored data it owns
built_with = ["SQLite"]          # short labels; none reads "plain code"
test = "tests/test_orders.py"    # optional: its own test; named, it must exist

[parts."orders/tax"]             # a part inside another: it exists because it is named
purpose = "Tax rules per country"

[parts.plugins]                  # a part that others belong to
purpose = "Finds the plugins and loads one by name"
members = ["menu"]               # parts that belong to it and live elsewhere
each = { uses = ["api"], loaded_by = "plugins" }   # the rule for every member

[parts.jobs]                     # a part whose code is outside the package
purpose = "Nightly imports"
path = "scripts"                 # a file or folder from the project root

[parts.stripe]                   # a service outside the app: it has no code
outside = true
purpose = "Charges a card and reports the result"
uses = ["web"]                   # optional: the parts it calls

[uses.place-an-order]            # a use case: one thing the app is for
story = "I pick what I want and get a total."
steps = ["picks the items", "sees: the total"]
stores = ["orders"]              # the kept data it changes
# optional: trigger = "every night at two" (when no person starts it; then steps may
# be left out); test = "<path>" (the default is tests/uses/test_place_an_order.py);
# through = ["<part>"] (parts that serve it and that the imports do not reach);
# later = true (planned, not built: no test or pointer needed, and through and
# stores may name what is not declared yet)

[[misfit]]                       # what does not fit yet, and why it is lived with
kind = "import-not-allowed"      # a finding's code, or twin, or fused
about = "orders -> web"          # as printed with the finding; `plugins/* -> web` is
                                 # about the members of plugins
why = "web still formats the total; moving it is planned"   # required
```

An unknown section or field is an error. A minimal file is parts with a purpose.

- **A part** is an entry under `[parts]`, and its name is where it lives: for Python
  a file or folder of that name directly under the package. A part in the code that
  is not declared fails (`undeclared-module`). So does a declared part with no code
  (`module-missing`).
- **A part inside another** is named by its path (`orders/tax`) and has its own
  entry and its own `uses`. It exists only when the bones name it or a rule makes it
  one: otherwise a folder inside a part is that part's code. The outer part's own
  code is its `__init__.py` and its loose files.
- **A part with `each` gives its members one rule.** Every file or folder directly
  under it, and every part it names in `members`, is a member. A member needs no
  entry: it is a part the moment it exists, it may use what the rule names, and its
  purpose is the first line of its docstring. An entry for a member adds `uses` or
  `keeps` to the rule. A member uses a sibling, or the part it is under, only when
  the rule or its entry names it; the part's own code may use its members. A part
  is a member of at most one part that has a rule.
- **`loaded_by`** in a rule names the one part that may load the members by name: a
  call of `importlib.import_module` or `__import__` whose string is, or starts with,
  the dotted path of the part or of a member. That is no use of them and makes no
  cycle; in any other part it is an `import-not-allowed`. A member is reached, for
  the use cases it serves and for `unused-part`, wherever the part that loads it is.
- **A label** is a part with `members`, no `each` and no code of its own. It shows
  its members together and needs no file. `members` without `each` changes no check.
- **Part A may import part B only when A's `uses` names B.** Naming a part allows
  that part's own code, not the parts inside it. An import the bones do not allow
  fails (`import-not-allowed`). A call that loads a part by name, where no rule
  holds for that part, is a use like an import; a part's name in any other string is
  nothing. An import cycle fails (`cycle`).
- **A part's interface is what it exports:** its top-level functions and classes, or
  its `__all__`. For a folder, what its `__init__.py` offers. Names with a leading
  underscore are private. Reading another part's private names is a warning
  (`private-reach`), also through an object (`service._backend`) when exactly one
  part the file imports defines the name. That interface is the seam between a part
  and its users; there is no separate list of seams.
- **The entry point** is the package's own `__init__.py` and `__main__.py`. It is not
  a part. It may import any part. In a misfit's `about` it is written `entry`.
- **A part with `path`** has its code outside the package, such as a `scripts/`
  folder. It is run, not imported: it records no interface and no part's `uses` may
  name it. Its imports are checked like any part's.
- **An outside service** is a part with `outside = true`: a purpose and no code. A
  part that calls it names it in `uses`; its own `uses` names the parts it calls.
  Nothing in the code is checked against either.
- **What starts a part.** The commands under `[project.scripts]` are found. A part
  that one of them starts, or that an outside part uses, is not unused.
- **`keeps` is the stored data a part owns:** a name, and in words where it lives.
  One name is kept by one part. A `seam: writes` pointer says where it is written.
  A plain write to a file or a database, in a file with no such pointer, is a
  warning (`write-not-kept`). Who reads data is not recorded.
- **A use case** has a `story`, and `steps`, a `trigger` or both. Its path through
  the parts is not written down. A part serves a use case when the imports that
  exist reach it from a part where the use case enters the code (a `seam: use`
  pointer), or when `through` names it. Imports accepted as misfits count. A part
  reaches the outside parts it may use; an outside part that calls a serving part
  serves too, and so does a part that holds one. `stores` names kept data.
- **Tests.** Every use case has a test file with at least one `def test_`: the one
  its `test` names, or `tests/uses/test_<name>.py`. `agree` checks that the file
  exists and does not run it. A use case nothing tests yet says so as a misfit
  (`use-no-test`). A part has a test only when it names one (`seam-no-test`).
- **A stub** is a function whose body is only a docstring and a bare
  `raise NotImplementedError`. A file `agree` creates for a declared part with no code
  holds the part's purpose as its docstring.

## Pointers

Where a file's place cannot say how code attaches to the bones, a comment does. A
pointer is a comment that holds `seam:` and one of two kinds, after `#`, `//`, `--`
or `/*`, in any text file git tracks or would track, and in every source file of a
part, whether or not git ignores it. It is about the line it ends, or, alone on its
line, about the line below. It belongs to the part its file is in.

| Pointer | Means |
|---|---|
| `# seam: use <use-case>` | The function or statement where this use case enters the code. That function is in use, and its part is started from outside. A use case may have several. |
| `# seam: writes <data>` | This code writes that kept data. In a part that does not keep it, that is a second writer and fails (`second-writer`) until a misfit entry accepts it. |

- A pointer must name a declared use case or kept data. Otherwise `pointer-unknown`
  fails.
- A pointer in a file in no part attaches nothing. `seamful map` lists it under
  "Code in no part".

## What does not fit: misfits

A misfit is something that does not fit the bones and is lived with for now. There is
one list of them, the `[[misfit]]` entries of the bones, each with a `kind`, an
`about` and a `why`. The tool's findings are the evidence; an entry accepts one.
Code carries no mark: the `seam: misfit` comment of the earlier language is gone.

| `kind` | `about` |
|---|---|
| `import-not-allowed`, `private-reach` | `<from> -> <to>`, one entry for each pair of parts. The pointers file records which names on how many lines, so more of the same needs the yes. |
| `second-writer` | `<data>: <part>`: a part whose `seam: writes` pointer names data another part keeps, or an outside part that writes it directly. One entry for each writer. |
| either of those, about the members of a part | `plugins/* -> core`, one entry for each target, or `<data>: plugins/*`. It accepts exactly the members and names the pointers file recorded when it was agreed; at each agree that list becomes what is still true of it. Another member, another name, or a member that was repaired and breaks the rule again fails, until an entry of its own (`plugins/ai -> core`) accepts it. |
| `twin`, `fused` | Parts or file paths. Two parts or paths do the same job; one part does several. Only a person can see these. |
| `cycle`, `serves-no-use`, `unused-dependency`, `unused-part`, `unused-export`, `use-too-long`, `stub-unfilled`, `missing-description`, `code-outside`, `unreadable`, `use-no-test` | What the finding is about, as printed with it. |
| `write-not-kept`, `test-reach`, `entry-no-use` | The file that writes; the part whose tests reach into it; `entries`. |

- A misfit does not fail. Any warning can be accepted as one, by its code.
- An entry that matches nothing any more is a warning (`misfit-stale`). One that
  names more than is still true is `misfit-smaller`.
- The list shrinks without asking. A new entry, and more names or lines under an
  accepted pair or writer, need the person's yes at `agree`.

`seamful map` shows the list in one block. On an app of 24 parts, with lines left out:

```
Does not fit yet: 7. 17 of 24 parts fit the cutter.
  plugins/*    uses ui against the cutter (3 lines)              src/dodo/plugins/graph/tree.py, src/dodo/plugins/ntfy_inbox/inbox.py
  cli          uses plugins/server against the cutter (1 line)   src/dodo/cli.py
  ui           uses backends against the cutter (6 lines)        src/dodo/ui/interactive.py
```

A part fits when no misfit is in it. The entries about the members of one part
stand together. The first line can also say the count at the first `agree:` commit
(`6 (9 at the first agree)`), and a last line says how the parts and connections
moved since (`Since the first agree: connections 79 → 71`) when either did.

## What can be tightened, what could be a rule, the missing seam

After the misfits `seamful map` prints up to four blocks, each only when it has
something to say. None of it fails or is applied by the tool. Shortened, from two runs:

```
Can be tightened, no yes needed
  cli may use storage and does not: take it out of its uses
  the rule of plugins lets members use undo and none does
Could be a rule
  plugins/*   may use only: backends, config, core, models, plugins/ai, resolve, ui   5 of 6 keep it
              not: plugins/ai (also uses cli_context, plugins)
              would remove: 15 allowed uses
Seen, not something the bones can hold
  plugins/*   5 of 6 offer: ConfigVar, register_config   (not: plugins/wordcount)
Missing seam
  plugins/*   the 6 members take 19 names from 8 parts
              models     taken by 6: Status, Priority, TodoItem, TodoItemView
```

- **Can be tightened** is what could leave the bones today without changing what the
  code may do: a part in `uses` that no import needs, a part a rule names that no
  member imports, a member's entry that repeats the rule, a misfit that happens for
  fewer members or names than were recorded, an entry that is stale or smaller.
- The other three are about each set of four or more sibling parts. **Could be a
  rule**, for a set with no `each` yet: the fewest parts that hold what four in five
  of them use, who does not keep it, how many allowed uses it would take out of the
  bones, and the one part that loads them by name. **Seen, not something the bones
  can hold**: the names four in five of them offer, and who uses them. **Missing
  seam**, when they take names from four or more parts outside the set: which names,
  from which part, by how many members.
- These three are evidence. A rule is proposed by the agent and decided by the person.

## Shape files

Shape files live in `.seamful/shapes/`. `agree` writes them, and `check` compares
them with what the code gives now. Nobody edits them by hand: `check` reports that
too.

| File | Holds | From |
|---|---|---|
| `interfaces.txt` | What each part exports: functions with their signatures, classes with their annotated fields and public methods. No bodies, no descriptions, no stub marker, so filling a function in changes nothing. | the Python code, by the `python` recipe |
| `pointers.txt` | Every pointer in a file of a part, sorted, without line numbers, so a pointer that moves with its line changes nothing. Each distinct pointer is one line, and the line counts how many lines of the file carry it. Then, for each pair a misfit entry accepts, which names in which file on how many lines. It exists once the project has a pointer or such an entry. | the `seam:` comments, the imports and the bones |
| a recipe's own | For example `schema.sql` from the `sqlite` recipe. | an authored file (`produce = "builtin:file:<path>"`) or a command that prints the shape |

The bones file and the shape files, as the most recent `agree:` commit holds them,
are the agreed shape of the app.

## Commands

| Command | Does |
|---|---|
| `seamful init` | Makes the folder a project: a git repository if there is none, `AGENTS.md`, the manifest, a commented bones file, and one commit. |
| `seamful recipes [query]` | Lists the recipes that can be added. |
| `seamful add <recipes...>` | Adds a set of recipes, one commit each. `--param name=value`, `--dry-run`, `--adopt`. |
| `seamful agree <label>` | Accepts the current shape as one commit. `--dry-run` says what would change, where it fits, and whether the person's yes is needed. `--all` with it prints every change line. |
| `seamful check` | Compares the code with the agreed shape and runs the recipes' lint, format check and tests. `--strict`. |
| `seamful map [name]` | The overview, with the parts under their groups. With a name: the card of a part, or of the part a file is in. `--use [NAME]`, `--use NAME --draft`, `--entries`, `--data`, `--imports`. |
| `seamful view` | Writes one HTML page that shows the architecture and opens it. `--at REF`, `--out PATH`, `--no-open`. |

Every command is non-interactive and takes `--json`: the blocks of `map` are
`groups`, `misfits`, `tighten`, `rules`, `seen`, `missing_seams` and `agreements`
there, and the dry run has `where` and `tighten`. There is no TUI: the agent's
conversation is the wizard. An agent does not need to read seamful's source.

### `add`

`seamful add` needs a clean tree. It plans the whole set first: it binds each
recipe's `needs`, orders providers first, and stops on any conflict before writing.
Each recipe is one `scaffold:` commit, added once, and a step that fails is undone.

With `--adopt` the code already exists. Each recipe gets its manifest entry and its
snapshot, and none of its scaffold runs. When the bones declare no part yet, it
drafts one `[parts]` entry for each part found in the package, with an empty
`purpose` and `uses` from today's imports. That draft is a to-do list and agrees
nothing.

### `check`

| Severity | Findings |
|---|---|
| fail | malformed bones (`bones-invalid`), `undeclared-module`, `module-missing`, `import-not-allowed`, `cycle`, `second-writer`, a file of a part that does not parse (`unreadable`), `pointer-unknown`, `use-no-test`, `seam-no-test`, `shape-source-missing`, bones or a shape file that differ from what was agreed (`bones-changed`, `shape-changed`), a file a recipe created that is gone (`file-missing`), a failing lint, or lint or tests that cannot be run (`check-failed`) |
| pending | functions not written yet (`stub-unfilled`), failing tests (`test-failed`). With `--strict` these fail. |
| warn | `missing-description`, `use-half-described`, `use-too-long`, `serves-no-use`, `unused-export`, `unused-dependency`, `unused-part`, `private-reach`, `test-reach`, `write-not-kept`, `entry-no-use`, `misfit-stale`, `misfit-smaller`, `code-outside`, a file outside any part that does not parse, a failing format check |

Misfits are taken out of the findings and listed under `does not fit yet (N)`. A
check ends with what ran and how each command went, such as
`Checked: structure, shapes, lint failed (61), format failed, tests passed.`

### `agree`

The only way the shape changes.

1. `seamful agree --dry-run` prints, in this order:
   - what stops the agreement;
   - `Where it fits`, once something is agreed: each part that is new, or may now
     use something it could not, as its row of the Parts table under the heading of
     its group, then what it uses and who uses it, with `+` before what is new;
   - in plain words what would change: parts, stored data, use cases, dependencies,
     misfits, and a rule that comes, changes or goes (`New rule for speech: each
     member may use tracked_dict.`, `The rule of plugins is withdrawn.`);
   - `May now use` (needs the yes) and `May no longer use` (needs none), a line for
     each part as `<part> -> <what>`, judged with the rules and the entries of
     members applied; and `Newly accepted as not fitting` (needs the yes);
   - the changed lines of each shape file, as a summary when there are more than 40;
   - for each part the change touches, what does not fit in it (`This change touches
     cli, which has 1 thing that does not fit yet: …`) and what can be tightened;
   - the weight, and whether the person's yes is needed and for what.

   It writes nothing, and exits with 1 when something stops the agreement.
2. `seamful agree "<label>"` creates a file for any declared part that has none. It
   then requires sound bones, code that matches them, pointers that name what is
   declared, and the test files. It does not run lint or tests.
3. It writes the shape files and commits everything under the project folder as `agree: <label>`.
   When neither the bones, a shape file nor the dependencies differ from the last
   agree, it refuses: ordinary work is committed with git.

Two limits. `agree` commits every changed and new file in the tree, so starting from
a clean tree is a rule for the agent. And nothing stops a plain `git commit` of the
bones or a shape file: it agrees nothing, and the next `check` fails with
`bones-changed` or `shape-changed`.

### `map`

Nothing `map` prints is committed, so none of it goes stale. It does not run the
recipes' lint and tests.

- **`seamful map`**: the Parts table, with fixed columns: the part, what it is for
  (its first sentence, cut at 60 characters), its lines, and its share of the app
  when that is a tenth or more. The parts in no group come first; then each group
  under a heading, `plugins/*   6 parts   4,363 lines   43% of the app   3 of 6 keep
  the rule`, with the rule in words and the members indented. A member past its rule
  carries `✗ N past the rule`; a part a rule names says how many names it offers
  and how many members use it; a label is a heading only. Then: the parts with
  source files git ignores; code in no part, and source the tool does not read; the
  state of each shape file; the findings; what does not fit yet, and the four blocks
  after it; `Parts touched by the last 10 agreed changes: 1 at the median, 3 at the
  most`; the warnings under "Worth a look"; the next step, marked `planning` or
  `building`; and the app's weight. Before any part has a purpose it also prints
  who imports whom.
- **`seamful map <part or file>`**: the card of a part. What it is built with, where
  it is, its size, what it offers (with each description), what it needs and keeps,
  who uses it, the use cases it is part of, what does not fit in it
  (`DOES NOT FIT`) and the tests to run before changing it (`TESTS`). A member's
  card says `MEMBER OF` with its rule; a group's says `MEMBERS` and `THEIR RULE`.
  This one call is what an agent runs before changing code.
- **`seamful map --use NAME`**: what starts it, what the person does and sees, then
  the path through the parts as the imports give it, with what is stored, and the
  parts named in `through`. Without a name: every use case with its path and hops,
  and for one that is not agreed yet or is marked `later`, what it needs that is
  not declared or agreed.
- **`seamful map --use NAME --draft`**: drafts the block of a use case that has a
  `seam: use` pointer, by following direct calls from there through the imports to a
  depth of 8. A `seam: writes` pointer reached adds to `stores`. It prints the block
  to paste, the path it followed, and how many calls it could not follow.
- **`seamful map --entries`**: the functions where something outside starts the app,
  each with its part, place and `use` pointer: what the entry points run, what is
  called under `if __name__ == "__main__":`, and top-level functions decorated by,
  or handed by name to, an object the file assigns or imports from the app's own
  package (`@app.get(...)`, `app.add_command(run)`). A decorator straight from a
  library module (`@click.command()`) is not seen.
- **`seamful map --data`**: what the app remembers: who owns each kept name, where
  it is, who else writes it, and which use cases change it.
- **`seamful map --imports`**: who imports whom today; `uses` is written from it.

### `view`

`seamful view` writes one HTML page, in one file that loads nothing, and opens it.
It draws the parts as tiles sized by their lines, a part with a rule as a band around
its members and what they may use, and as lines only what a rule does not say: an
allowed use, and in red what does not fit. In an app of more than fifteen parts an
allowed use is drawn only for what is chosen or pointed at. Beside the picture are
the lists `Does not fit yet`, `Can be tightened`, `Could be a rule`, `Seen, not
something the bones can hold` and `Missing seam` (each only when it has items), the
use cases, and what did not fit at each agreed change. Choosing an item lights its
parts. What is not agreed yet is marked. `--at <ref>` shows the tree at a commit,
with no findings. The page is drawn from what `seamful map --json` holds.

## Working on an app

The steps are in the skill (`skills/seamful/`). In short:

- **Starting** (`starting.md`). The agent shapes the product with the person before
  anything is scaffolded: a few questions about what forks it, a walk-through, the
  use cases, the parts drafted into the bones and shown, then `seamful add`.
- **The daily loop** (`SKILL.md`). Before changing code, `seamful map <file>`: the
  card says what the part is for, who uses it, what does not fit in it yet and which
  tests to run. After it, `seamful agree --dry-run` says what the change costs, as
  in [What a change costs](#what-a-change-costs), and what can be tightened in the
  parts it touched. The agent never grows the misfit list to get past a failure.
- **The stop.** When the yes is needed the agent says what changes, pastes `Where it
  fits` and the dry run, explains each new concept in a sentence, asks where it
  needs direction, and waits.
- **A change that needs a design** (`changing.md`): describe, consolidate first when
  the signs are there, place, shape with stubs and tests, review the shape with a
  fresh-context agent, stop, agree, build, finish with `seamful check --strict`.
- **Adopting an app that exists** (`adopting.md`). The aim is to get the app onto
  its bones quickly, so that the next feature is built on them. `seamful init`,
  `seamful add <recipes> --adopt`, five or six use cases written with the person,
  honest purposes, `uses` trimmed to what each part should use, one `each` rule
  where the parts under a folder are meant to follow one, `keeps` on the one owner.
  What then fails is accepted with `[[misfit]]` entries, each with its reason.
  Nothing is fixed while adopting, and the only edits to the code are `seam:`
  comments. No separate debt list is written: the "Does not fit yet" block is it.

## Keeping it lean

An app that grows through agents bloats because adding is free and nobody sees the
total. Seamful has one gate every structural change passes, `agree`, and shows the
cost of growth there. More is in `skills/seamful/lean.md`.

### Use cases

A use case is one thing the app is for. It has two sides:

| Side | What it describes | Checked against |
|---|---|---|
| What the person meets (`steps`, `trigger`) | what the person does and sees, or what starts it | a test that drives the app from outside |
| What it touches (`stores`, `through`, the `seam: use` pointer) | the stored data it changes, and the parts that serve it | the bones: the data must be kept by a part; the path is computed from the imports |

- A new use case needs the person's yes: feature creep has to show itself at the gate.
- A part, an outside service or stored data that no use case reaches is flagged
  (`serves-no-use`). Dropping a use case flags what only it needed. That is the
  mechanism for deleting.
- A use case defines "complete": build the least that satisfies those in play.
- More than eight steps is a warning (`use-too-long`).

### The weight of a change

`seamful agree --dry-run` ends its list of changes with what the change costs and
what the app weighs:

```
This change:  +1 part  +2 connections  +7 functions  +1 dependency  +420 lines
The app now:  6 parts  9 connections  41 functions  5 dependencies  2,100 lines  4 use cases
```

A new dependency, like a new connection, needs the person's yes. A rule's uses count
once among the connections, and a member adds what its own entry names.

### What nobody uses

Reported as warnings, under "Worth a look" in `seamful map`: an exported function
nothing calls (`unused-export`), a dependency nothing imports (`unused-dependency`),
a part nothing uses (`unused-part`). A function called only by tests is still
reported: a test does not keep dead code alive. An entry function, a function with a
`seam: use` pointer and a part that something starts are in use. Three more
warnings point at what the bones do not hold yet: a plain write with no `seam:
writes` comment in its file (`write-not-kept`), tests that reach into a part's
private names (`test-reach`), and, once any `seam: use` pointer exists, the count of
commands and routes with no use case (`entry-no-use`).

### Finding the one idea behind several

Several features often turn out to be one concept. Seeing that is the agent's
judgment, and the tool does not compute signals for it. `lean.md` lists the signs
the agent looks for, the cases where look-alikes must stay apart, and what makes a
consolidation good. What the tool gives is the record of a judgment made (`twin`,
`fused`), the weight, and the use-case tests as the safety net. None of this covers
bloat inside function bodies. That stays with code review.

## Recipes

A recipe is a folder with a `recipe.toml`. The bank shipped with seamful holds three:
`python`, `cli` and `sqlite`.

`recipe.toml` holds: a `name`, a `role`, what it `provides` and `needs`; `[params]`;
`[[scaffold]]` steps (`files` copies templates, `set` writes one key of a TOML file,
`deps` adds dependencies through uv); `[suggest.parts.<name>]`, a part to draft into
the bones; `[[shape]]`, something to record and keep agreed; and `[commands]` for
`test`, `lint` and `format`, as argument lists, never shell strings. A language
recipe also has a `[layout]`: where the package, the tests, the dependencies and the
entry points are. `{name}` in a value or a template is replaced by that parameter.
That is the whole format the tool reads; an example is in
`skills/seamful/recipes.md`. A recipe may carry a `guide.md` and a `patterns/` folder
for the agent to read.

- **What a recipe scaffolds is tooling, not the app.** Application code comes from
  the stubs the agent writes.
- **`python`** brings `uv`, `ruff`, `pytest`, a `src/` layout and the interfaces
  shape. **`cli`** adds `typer` and a command. **`sqlite`** records one `.sql` file
  as the schema shape, so a change to the tables needs agreeing.
- **Lookup order:** `.seamful/recipes/local/`, then the folders in
  `$SEAMFUL_RECIPES_PATH`, then the bank. When a recipe is added, a snapshot of it
  goes into the project.
- **Which technologies need a recipe,** what to ask the person when none exists, and
  how to write a local one: `skills/seamful/recipes.md`.

## The manifest

`.seamful/manifest.toml` records, for each recipe added: its id, source and digest,
its parameters, what its `needs` were bound to, the files it created with their
hashes, the keys it set, the dependencies it added, and its commands, layout and
shapes. `check` fails when a file a recipe created is gone. Nothing removes a recipe.

## Git

- `seamful init` creates a local repository when there is none. A remote is optional.
- `seamful add` requires a clean tree and makes one `scaffold:` commit per recipe.
- `agree: <label>` commits are the history of the architecture.
  `git log --grep '^agree: '` lists every accepted change to the shape.
- Seamful never rewrites history and never pushes.

## How it works inside

- **Nothing is stored.** Every call recomputes its analysis from the working tree.
  There is no database and no cache between runs. Within one run each file is parsed
  once.
- **Python is read with its own `ast`, the other languages with tree-sitter.** Parts, exports, signatures, imports,
  calls that load by name, private reaches, plain writes and stubs all come from
  it. So do the path of a use case and the parts that serve it: nothing about them
  is stored. Pointers are found with `git grep`, and read in every source file of a
  part; in Python files they are read from real comments only.
- **The baseline comes from git.** The agreed shape is what the most recent commit
  whose subject starts `agree: ` holds. The agreed bones and shape files are read
  from that commit. For the weight before a change, that commit is exported to a
  temporary folder and weighed. The trend reads the first and the latest `agree:`
  commit, and the parts each agreed change touched come from the files it changed,
  in one git call. Agreed bones in an older language count as nothing agreed, and
  `view --at` such a commit fails and says so.
- **Python, TypeScript, Go, Rust, Swift and bash are read,** each by the reader its language recipe
  names (see "Languages" in [REFERENCE.md](REFERENCE.md)). Source in other languages is
  counted and listed by `seamful map`. A pointer in such a file is read, and attaches when the file sits in
  a part's folder. Such source makes no parts and no interface.

## What the trial adoptions showed

Five trial adoptions were run: pantry, babble, nanomcp, seamful itself and dodo. They
showed that the tool points at a quarter to a third of an app's debt, that 45 to 60%
of an agent's effort went to seamful's own structure, and that the small-change loop
is the part that works. That is why seamful is a skeleton and a guard and not a
review tool. The round that followed was required to remove more than it added.

That round removed the requirement of a contract, the default place for contract
tests and its layout key `seam_tests`, and `[[accepted]]` (now `[[misfit]]`).

## What the smaller language built

The smaller language (2026-11-12) first removed: the sections `[areas]`, `[modules]`,
`[outside]` and `[data]` (now `[parts]` with `outside` and `keeps`); `used_by` (now
`uses`, from the other side); the `flow` of a use case (the path is computed);
`started_by`, `contract`, `trust_boundary`, `runs_in`, `via`, `public`, `readers`,
`lifetime`, `states` and `copy_of`; the `seam: misfit` comment; and the findings
`flow-not-allowed` and `module-misplaced`. Knowingly lost: who reads which data,
what crosses each hop, and a flag that an outside service's replies are not trusted.

Stages 2 to 5 then built: the warnings `write-not-kept`, `test-reach`,
`entry-no-use` and `private-reach` through an object; groups and rules, with loading
by name narrowed to real import calls; the dry run's lists, rule sentences and
`Where it fits`; the four blocks after the misfits and the parts each agreed change
touched; the Parts table under groups; and the rebuilt view page. `seamful convert`,
which rewrote bones of the language before, is gone.

Where the build differs from the design of the smaller language:

- There is no pattern catalogue and no `--patterns`.
- A rule proposal the person turned down is not remembered by the tool.
- "Built to be gone through" is not a block. "Missing seam" is the nearest.
- A member that was repaired and breaks its rule again fails like a new member.
- The signals for a shallow part and for parts that change together were built and
  then removed.
- Misfits are not grouped by what they mean for the shape. Only the entries about
  one `<group>/*` stand together.
- The source was to end under 7,000 lines. It was 7,503 lines of Python then; the
  TypeScript, Go and Rust readers took it to about 11,400.

## Planned and not built

Nothing in this section exists in the code.

**Planned:**

- **A Rust rewrite of the CLI,** for speed.
- **A rewrite mode.** Extract the use cases from an old app, then design the parts
  afresh without reading the old structure.
- **An export of the map to an architecture language,** such as LikeC4.

**Described in the first design and never built:** a commit hook and a CI rule that
reject ordinary commits touching the bones or a shape file; secrets declared in
recipes; consolidation signals computed by the tool (twins, name families, hubs,
pass-throughs, a weight series); data-ownership checks from a database recipe; in
recipes: questions, compiled rule files, resources, human steps, smoke checks,
concept and delivery recipes, a personal library; removing a recipe, `recipe new`
and `recipe lint`; a type checker in the `python` recipe; a built-in backlog; areas,
processes and a use-case player in the view; other agent harnesses than Claude Code;
testing on Windows and Linux.

## Known gaps

- **The path draft cannot follow calls through objects, framework callbacks or
  inheritance.** It counts the calls it skipped and says so. A part it misses is
  named in `through`.
- **"Serves a use case" is coarse.** In an app whose use cases all enter in one
  part, every part that part reaches serves all of them.
- **A folder inside a part is silently that part's code** unless the bones name it
  or a rule makes it a member. So "Could be a rule" sees only siblings that are
  parts already, and a part with `path` cannot have a rule.
- **Writes are seen only where they are plain** (`open` to write, `write_text`,
  `dump`, `execute`). Data ownership is as true as the `seam: writes` comments are.
- **A private name reached through an object is seen only when exactly one part the
  file imports defines it.** A dependency handed in as an argument is not seen, and
  a shallow part is not flagged: both stay a reviewer's judgment.
- **`twin` and `fused` are declared, never computed.**
- **Nothing stops a plain commit of the bones** (see [`agree`](#agree)). It is caught
  at the next `check`, not prevented.

## Open points

- **The name.** `seamful` is taken on PyPI and as a GitHub organisation, so the tool
  installs from this repository.

## Sources of ideas

- **The reflexion model** (Murphy, Notkin, Sullivan, 1995): state the intended
  structure, map the code onto it, and compute where the two differ. The cutter, the
  rig and the overhang are that model.
- **The shrink-only baseline,** as in dependency-cruiser's `--ignore-known` and
  ArchUnit's freezing rule: known violations are recorded, may only go down, and a
  new one is stopped.
- Railset (problem first, plan before building, the person tries the result). Matt
  Pocock's engineering skills (tracer bullets, deep modules, a glossary). Ponytail
  (the smallest complete change, declared shortcuts). Karpathy's guidelines (state
  assumptions). John Ousterhout (deep modules). Microsoft's API Extractor (a
  committed API report that changes only deliberately).
