---
name: seamful
description: Take an idea to working software with an agreed, checked architecture using the seamful CLI. Use for /seamful, and for any work in a repository that contains a .seamful/ folder.
---

# Seamful

Seamful keeps the shape of an app honest; you supply the judgment, and the person
decides what the product is. The tool never calls a model and never guesses.

## Before anything else

```bash
command -v seamful || echo "not installed"
seamful map      # the parts, what does not fit, what to look at, the next step
```

If the tool is missing, tell the person and install it with
`uv tool install git+https://github.com/pkronstrom/seamful`. It reads Python, TypeScript, Go, Rust, Swift and bash; how each maps
to parts is in `seamful recipes <language>`. Do not read seamful's source: what you need is in this
folder, in the commented `.seamful/bones.toml`, and in what the tool prints.

## What are you doing? Read the one that applies

This file is always in force. Read a chapter only when its moment comes.

| You are | Read |
|---|---|
| starting a product: there is no `PRODUCT.md` yet | `starting.md` |
| putting an existing app on its bones: code, and no `.seamful/` folder | `adopting.md` |
| rebuilding an old app from what it does, not from how it is arranged | `rewriting.md` |
| making a change that needs a design: new parts, a new technology, moved data | `changing.md` |
| choosing or adding a technology | `recipes.md` |
| looking at warnings, or the list of what does not fit has stopped shrinking | `lean.md` |
| reviewing a shape, or handing one to a reviewing agent | `principles.md` |
| handing part of the work to another agent | `delegating.md` |
| unsure of a field in `.seamful/bones.toml`, a `seam:` comment or a warning's code | `bones.md` |

## Every change, in an app that has its bones

1. **Before you change code:** `seamful map <file>`. The card says what the part is
   for, what it offers and needs, who uses it, what in it does not fit yet, and
   which tests to run.
2. **Change the code** and run those tests.
3. **`seamful agree --dry-run`** tells you what the change costs:

| It says | What you do |
|---|---|
| "Nothing would change in the shape." | commit as usual |
| changes, and no yes needed | `seamful agree "<what this is>"` and carry on |
| "Needs the person's yes" | stop, as "The stop" below says; after the yes, agree |
| "Cannot be agreed until…" | fix what it names |

- **Place new code** at the first of these that fully works: a function that
  exists; a new function in the part whose job it is; only then a new part.
- **A command or screen the person would name has a use case.** Update its
  `story` and `steps` when what the person does or sees changes. For a new one:
  write it in the bones, hold the stop (the dry run will say it cannot be agreed
  until its test exists; that is expected), then build it with its test and its
  `seam: use` comment, and agree once.
- **When the dry run says the change touches a part with things that do not fit,**
  fix the one in your way if that is small, in the same change, and say so. Never
  add to that list to get past a failure.
- **The dry run also lists what can be tightened in the parts the change touches.**
  Do it, and remove what it calls stale: tightening needs no yes.
- In the tool's output "the cutter" is the bones; "fits" means the code matches.

## The stop: when the person's yes is needed

First have the shape reviewed: a fresh-context agent reads the bones, the code or
stubs and the tests against `PRODUCT.md` and the use cases, with `principles.md` as
its list (`delegating.md` says what to give it). Fix what it finds. Then give the
person, short:

1. **What changes,** in two or three sentences in their words, and the dry run's
   weight line.
2. **Each new concept, one sentence apiece:** what it is, and why it is not part of
   something that exists. If you cannot say why, it should not be new.
3. **What the review found** and what you changed, in a line or two.
4. **Your questions,** one at a time, only where you need their direction.

Offer the picture: the dry run's `Where it fits` block, `seamful map --use <name>`,
a sketch of what they will see, or `seamful view`.

Then say what a yes means ("With your yes I build this and record the shape. You
will next hear from me when you can try it.") and wait. A yes to something else
does not count. A yes given earlier to a design (a ticket, a plan) counts while the
dry run adds nothing that design did not name: no other part, stored data, use
between parts or dependency. Anything beyond it is a new stop. A yes covers what
follows from it and only tightens. `seamful agree` commits everything under the
project folder, so have nothing unrelated there.

A change that needs no yes but that the person would notice gets item 1 in your
closing message.

## Rules

- **The shape changes only through `seamful agree`.** Never commit
  `.seamful/bones.toml` or `.seamful/shapes/` with plain git.
- **A `fail` is fixed, not worked around.** A `[[misfit]]` entry in the bones is for
  code that was there before them, and takes the person's yes. A warning you decide
  to keep is accepted with an entry of its code and a `why`; that needs no yes.
- **In an adopted app, old lint and format failures stay.** The last line of
  `seamful check` (`Checked: …`) has their counts: yours must not add to them.
- **Use cases define "complete".** Build the least that satisfies them; a new use
  case, like a new part, is the person's decision.
- **An assumption that forks the product is a question you should have asked.**
- **Make the smallest complete change,** and say what you left out or could not test.
