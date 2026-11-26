# What a good shape is: the list to review against

Give this file, unchanged, to whoever reviews a shape or looks for what to tighten,
with the tool's output (`seamful map`, `seamful map --imports`, `seamful map --use`,
`seamful map --data`) and `PRODUCT.md`. It is about the shape between parts only.
Naming, style and what happens inside a function belong to the linter and the tests.

## The principles

1. **Everything exists for a use case.** A part, stored data, a dependency or an
   exported function that no use case needs should go.
   *Look at:* "Worth a look": nothing uses it, no use case reaches it, and
   `entry-no-use` for commands and routes with no use case.
   *Test:* imagine it deleted. If the complexity vanishes, it was a pass-through
   and should go. If it reappears in every caller, it earns its place.
2. **One job per part.** You can say what a part is for in one sentence without
   "and" or "also".
   *Look at:* each `purpose`; a part with a large share of the app's lines; a part
   most others use for unrelated things. Split by job, never by size.
3. **One job in one place.** The same decision or the same handling of the same
   data is not written twice.
   *Look at:* two parts that offer the same functions under other names; two use
   cases that reach the same end by different paths. Most duplication is in
   private code and shows in no output: search the source for the second place
   that builds the same object, reads the same file, or makes the same choice.
4. **One owner per kind of stored data.** One part writes it; everyone else asks
   that part.
   *Look at:* `seamful map --data`, "also written by" under "Does not fit yet",
   and `write-not-kept` under "Worth a look": a plain write to a file or a
   database that no `seam: writes` comment ties to an owner.
5. **A part shows only what its users need.** Its exported functions are few and
   each is used; nobody reaches past them into its private names.
   *Look at:* a part's card (OFFERS against USED BY, and against its SIZE: an
   interface nearly as big as the code behind it hides nothing; the tool does not
   flag that); `private-reach`, also through an object (`service._backend`);
   `unused-export`; "Missing seam": sibling parts take many names from many parts.
6. **Depend on little.** A part uses only what it needs to do its one job.
   *Look at:* `seamful map --imports`: a part that uses many others; "Can be
   tightened": an allowed use the code no longer needs. A dependency handed in
   as an argument shows in neither: search the source for it.
7. **No circles.** If A needs B, B does not need A, directly or through others.
   *Look at:* "in a cycle with" under "Does not fit yet".
8. **Dependencies point at what changes least.** What many parts stand on uses few
   others and changes rarely; what changes often is used by few.
   *Look at:* `seamful map --imports` (who uses whom, how many each way); a
   much-used part that itself uses parts that change with every feature.
9. **Grow by adding, not by changing what exists.** A new feature of a familiar
   kind is a new part beside the others, not edits across existing ones. An
   interface made for that is real once two things use it; with one it is a guess.
   *Look at:* "Parts touched by the last N agreed changes" in `seamful map`;
   whether features of one kind have a place of their own ("Could be a rule").
10. **What changes together lives together.** Parts that keep changing in the same
    agreed changes are one part cut in the wrong place, or two that share something
    unsaid.
    *Look at:* `git log --grep '^agree: ' --name-only` for parts that recur together.
11. **Each use case is proven from outside.** Its test drives the app the way a
    person or a caller does, so it survives any change of shape.
    *Look at:* the TESTS line of a card; a use case with no test, or with one that
    only imports something; `test-reach` (`seamful check` lists each): a test that
    reaches into a part's private names says the part has the wrong shape.

## Conventions this app seems to mean

An app also has conventions of its own ("a plugin uses only the interface", "only
the store touches the database"). They are worth most once the bones hold them:
in `uses` and `keeps`, or for every part under one parent in one `each` rule,
which also holds a part added later. Signs of one that is meant and not kept:

- "Could be a rule" in `seamful map`: it holds for most of a set and not all.
  Start there: it says who keeps it, who does not, and what it would remove;
- a name promises a shape (`plugins`, `adapters`, `handlers`; `api`, `core`);
- "Missing seam": something was built to be gone through, and is gone around;
- the README or `PRODUCT.md` says one shape and the imports show another.

Propose at most one, and none when nothing is clearly meant: as a rule in the
person's words, with who keeps it today and who does not. Say so if it would let
any part use something it may not use today. Whether the app means it is the
person's decision. "Seen, not something the bones can hold" stays words.

## When two of them pull apart

- **Boundaries before reuse.** Do not merge look-alikes across different owners of
  stored data, or between the app and an outside service.
- **Use cases before structure.** A tidier shape that breaks a use-case test, or
  drops something a person does, is wrong.
- **Fewer concepts before fewer lines.**
- **Small steps before the right shape.** Propose the next step that leaves the
  app working, not the shape it should have had from the start.

## What to hand back

Read `.seamful/decisions.md` first and do not propose again what it records as
decided against. Then at most five items, most valuable first, each with:

- **The principle,** by number and name.
- **The evidence,** as the tool printed it or as file and line.
- **The step,** in one sentence: what moves where, or what goes.
- **If we skip it:** the concrete situation in which this costs something. No
  case, no finding.
- **Cost and risk:** its size (S, M, L, XL) and which use-case tests prove nothing
  was lost.
- **What you are unsure of.** Principles 2, 3 and 10 are judged, not computed: say
  how sure you are and what would change your mind.

Leave out what you cannot tie to a principle. Do not propose a new part, layer or
abstraction unless it removes more than it adds; say what it removes.
