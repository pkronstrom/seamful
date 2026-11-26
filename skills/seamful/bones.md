# The bones, the pointers and what the tool requires

- **`.seamful/bones.toml`**, the agreed shape, in three sections. An unknown section
  or field is an error.
  - `[parts.<name>]`, a part: `purpose` (one sentence); `uses` (the parts its code
    may use); `keeps` (the stored data it owns, and where that lives in words:
    `keeps = { orders = "the SQLite file under the data folder" }`; one name is
    kept by one part); `built_with` (short labels such as `["SQLite"]`; none reads
    "plain code"). Optional: `path` and `outside = true` (see "A part's name"),
    `members` and `each` (see "A part with members"), `test`.
  - `[uses.<name>]`, a use case: `story`; `steps` (what the person does and sees);
    `trigger` (in words, when no person starts it: `"every night at two"`; then
    `steps` may be left out); `stores` (the kept data it changes); optional `test`
    and `through` (see "A use case is served"); optional `later = true` (planned,
    not built: no test or pointer, `through` lists its parts, and `through` and
    `stores` may name what is not declared yet; taking it off is a new use case).
  - `[[misfit]]`, something that does not fit yet: `kind`, `about`, `why`. See
    "What does not fit".
- **The bones say what is intended**, not what the code happens to do. Code that
  breaks them is either fixed or accepted with a `[[misfit]]` entry.
- **What follows is how Python is read.** In TypeScript a part is a file or folder
  under `src/`, in Go a package, in Rust a module or a crate; what counts as
  exported, an entry and a test is in `seamful recipes <language>`.
- **A part's name is where it lives:** `[parts.orders]` is the file or folder
  `orders` directly under the package. A part inside another is named by its path,
  `[parts."shop/orders"]`, and exists only when the bones name it or a rule makes
  it one: otherwise a folder inside a part is that part's code. Every part has
  its own `uses`; naming a part allows its own code only, not the parts inside
  it. The package's own `__init__.py` and `__main__.py` are the entry point: they
  wire the parts together, may import any of them, and hold no logic.
  - Code that lives outside the package (a `scripts/` folder, job files) becomes a
    part by giving it `path = "scripts"`: such a part is run, not imported, so it
    records no interface and no part's `uses` may name it, but its imports are
    checked like any part's. It may have an `each` rule (no `loaded_by`): its
    folders and files are then members.
  - A service outside the app is a part with `outside = true`: a `purpose` and no
    code. The parts that call it name it in their `uses`; its own `uses` lists
    the parts it calls or runs (a part with `path`). Neither is checked.
  - Python files in no part are listed by `seamful map` under "Code in no part".
- **A part with members.** `members = ["menu"]` names parts that belong to it and
  live elsewhere; `each = { uses = ["api"], loaded_by = "plugins" }` is one rule
  for every member (`loaded_by` is optional).
  - With `each`, every file or folder directly under the part and every part in
    `members` is a member. A member needs no entry: it is a part the moment it
    exists, may use what the rule names, and its purpose is the first line of
    its docstring. An entry for one adds `uses` or `keeps` to the rule.
  - A member uses a sibling, or the part it is under, only when the rule or its
    entry names it. The part's own code (its `__init__.py`) may use its members.
  - `loaded_by` names the one part that may load the members by name: a call of
    `importlib.import_module` or `__import__` given their dotted path. That is no
    use and makes no cycle; in any other part it is an `import-not-allowed`.
  - `members` without `each` changes no check. With no code of its own either,
    the part is a label: a heading over its members in `seamful map`, no file.
- **A part's interface is what it exports:** its top-level functions and classes, or
  its `__all__`. For a folder, what its `__init__.py` offers. Keep it to what the
  part's users need; helpers get a leading underscore; classes a framework calls
  into stay unexported.
- **A stub** is a function whose body is only a one-line docstring and
  `raise NotImplementedError`. Every exported function, class and method should
  have a one-line description; a missing one is a warning.
- **Pointers** are comments that tie code to the bones, alone on the line above the
  line they are about, or at its end when that keeps the line short. They count
  only in a file of a part or of the entry point. There are two:
  - `# seam: use <use-case>`: on the line above the function where the use case
    enters the code (above its decorators is fine).
    Give every use case one; it may have several.
  - `# seam: writes <data>`: on code that writes data a part `keeps`. In a part
    that does not keep it, this fails as `second-writer`. A plain SQL write that
    names a kept table counts the same with no comment.
  - Either may name several, with commas: `# seam: writes runs, outbox`.
- **A use case is served** by every part the imports reach from the part where
  its `seam: use` pointer is, and by the outside parts those may use. `through`
  adds parts the imports do not reach (one handed in as an argument or loaded by
  name). A part no use case reaches or names is a warning (`serves-no-use`).
  `seamful map --use <name>` draws the path; none is written in the bones.
- **What does not fit** is one list, the `[[misfit]]` entries: "Does not fit yet"
  in `seamful map`, `DOES NOT FIT` on a part's card. Code carries no mark. `kind`
  is the finding's code as `seamful check` prints it, and `why` is required:
  - `import-not-allowed` and `private-reach`: `about = "<from> -> <to>"`, one entry
    for each pair of parts, as the finding prints it in `[…]`; the entry point is
    `entry`. The tool records which names on how many lines, so more of the same
    needs the person's yes;
  - `second-writer`: `about = "<data>: <part>"`, a part with code or an outside one;
  - the members of a part (`✗ N past the rule` in `seamful map`): one entry for
    each target, `about = "plugins/* -> ui"`, or `"<data>: plugins/*"` for a
    `second-writer`. It accepts the members and names recorded at its agree;
    another member or name fails until fixed or given an entry of its own;
  - `twin` (two parts or paths do the same job) and `fused` (one part does
    several): `about` names the parts or file paths. Only you can see these;
  - other findings such as `cycle` (`about` is its parts, with commas) and
    `use-no-test` (`about` is the use case), and any warning, by its code.
  The list shrinks without asking and grows only with the person's yes, except
  by a warning, which never fails. Remove
  an entry reported as `misfit-stale` (it matches nothing any more) and shorten
  one reported as `misfit-smaller`.
- **Warnings never fail.** `seamful map` lists them under "Worth a look". Fix
  one, or accept it with a `[[misfit]]` of its code and a `why`; no yes needed. The less obvious ones:
  - `write-not-kept`: a file writes a file or a database and has no `seam: writes`
    comment. Name the data under a part's `keeps` and mark the line with
    `# seam: writes <data>`. In a misfit, `about` is the file;
  - `private-reach` and `test-reach`: another part, or a test, reads a part's
    private names, also through an object (`service._backend`). Offer what is
    needed, or test through what is offered. For `test-reach`, `about` is the part;
  - `entry-no-use`: commands or routes with no use case; `seamful map --entries`
    lists them. Give those the person would name a use case. `about = "entries"`.
- **Tests `agree` requires:** one per use case (or a `[[misfit]]` of the kind
  `use-no-test` saying why not yet), `tests/uses/test_<name>.py` (a `-`
  in the name becomes `_`) or the file its `test` names, with at least one
  `def test_`. A part has a test of its own only when it names one with
  `test = "<path>"`.
- **`.seamful/shapes/`** is written by the tool. Never edit it.
- **`.seamful/decisions.md`**: your technical choices, one line and one reason each.
