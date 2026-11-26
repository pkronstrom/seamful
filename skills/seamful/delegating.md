# Handing work to another agent

Agreed parts are what makes handing over safe: once the shape is agreed, each part
has a card that says what it offers, what it may use and which tests prove it.

**Hand over**
- **Reading before a design:** how an unfamiliar part works, what an old app does
  from outside. Ask for conclusions with file and line, not for file contents.
- **A review of the shape before a stop:** a fresh agent reads the bones, the stubs
  and the tests against `PRODUCT.md`, the use cases and `principles.md`. Give it
  the files, not your reasoning, or it will agree with you.
- **Building, after the agree:** one part or one use case per agent, when they do
  not share files. Two agents never work in the same part.

**Keep yourself**
- Everything the person decides: the product questions, the stop, the yes.
- Editing `.seamful/bones.toml` and running `seamful agree`, once per feature. One
  agent holds the shape, also when another workflow has its building agents commit.
- Placing a feature, and deciding that something is a misfit.

**What to give a building agent**
- The card of its part (`seamful map <part>`), pasted.
- The use case it serves (`seamful map --use <name>`) and the tests that must pass.
- These limits, in these words: "Change only files of this part and its tests. Do
  not edit `.seamful/` or run `seamful agree`. Do not import a part the card does
  not list under NEEDS.
  If you cannot finish inside those limits, stop and say what you would need."

**When it reports**
- Run `seamful agree --dry-run` yourself. "Nothing would change in the shape" (or
  only what you expected) is the check that it stayed inside its part. Anything
  else is yours to resolve, not the agent's to argue.
- Run the tests yourself before telling the person anything is done.
