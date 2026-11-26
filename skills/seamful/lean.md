# Keeping an app lean as it grows

An app built by agents bloats because adding is free and nobody sees the total. The
one gate every structural change passes is `seamful agree`, and the cost of growth
is shown there: the weight line of the dry run, and the blocks of `seamful map`.

## Reading what the tool lists

- **"Worth a look"** is a to-do list for deleting, not noise: what nothing calls,
  what nothing imports, what no use case reaches. Check each before deleting. When
  the real user is outside the code (a framework calls it, another program imports
  it), say so and the warning goes: a `seam: use` pointer on the function, or a
  part with `outside = true` whose `uses` names the part. A freshly written stub
  is listed until something imports it.
- **"Does not fit yet"** is what the person accepted, and how the count has moved.
- **"Can be tightened, no yes needed"** is what can leave the bones today without
  changing what the code may do: an allowed use nothing imports, a use in a rule
  that no member needs, a member's entry that adds nothing, a misfit entry that
  happens less or not at all. Do it, and agree: the dry run ends "No yes needed".
- **"Could be a rule"** and **"Missing seam"** are about four or more sibling
  parts: the uses most of them keep to, and the names they take from many parts.
  They are evidence for a proposal to the person, never something to apply.
- **"Seen, not something the bones can hold"** is for a reviewer: no field says it.
- **"Parts touched by the last N agreed changes"**: a high median means features spread.
- **The weight line.** If a small feature costs a new part or many functions, say
  so and offer the cheaper form.
- Dropping a use case flags what only it needed. That is how things get deleted.

## When the list of what does not fit stops shrinking

Features remove a misfit only when they pass straight through it. What is left is
structural (a cycle, a part doing several jobs, the same job in two places), and
no feature will ever be in its way enough. Those need a decision.

1. **Raise it** when the count has not fallen over the last few agreed changes,
   when you have worked around the same misfit three times, or when the person
   asks. Finish the feature in hand first.
2. **Have a fresh agent look,** given `principles.md` and nothing of your own
   reasoning. That file says which tool output it needs and what it hands back.
   "Could be a rule" and "Missing seam" often name what several misfits share.
3. **Choose one** of its steps, the one in the part that changes most often.
   Misfits that are one tangle underneath are taken as one.
4. **Ask before you build:** what moves, what the person would notice (nothing),
   its size, and three answers: fix this now; plan them all as ordered tasks; not
   now. After "not now", write a reason that will still hold later into
   `.seamful/decisions.md`, and do not raise it again until the list changes.
5. **Fix it as its own piece of work,** never inside a feature. In the working
   tree: move the callers, delete the old path, then make the bones say the
   tighter shape: the misfit entry gone or made smaller, the allowed use that is
   no longer needed removed, what the part exports narrowed. The use-case tests
   prove nothing was lost.
6. **One agree at the end.** Run `seamful agree --dry-run`. If it shows only
   tightening, agree. If it needs a yes for something new, that is "The stop" in
   `SKILL.md`, with the dry run as its evidence.

## Finding the one idea behind several

Several features often turn out to be one concept (check-ins, timer marks and flow
marks are all "something that happened at a time").

**Signs,** before placing a feature:

- two parts whose exported functions match once their own names are set aside;
- use cases with the same path and the same stored data;
- parts that keep changing in the same agreed changes;
- a family of names (`add_note`, `add_mark`) or a `kind`, `type` or `mode` parameter;
- each new feature of a familiar kind costing more than the last.

A sign proves nothing. Judge: can these be given one name the person would use?
If yes, propose it in their words ("these three things you do are one thing
underneath; what you would do differently is nothing"), with the Parts table
before and after. It is its own piece of work, done before the feature.

**Do not merge** things that only look alike across different owners of stored
data or between the app's code and an outside service. When look-alikes are
separate on purpose, write that in `.seamful/decisions.md`.

**It was good when** the same use-case tests pass, no distinction was lost, and
parts, connections and dependencies did not rise. A merged part that keeps gaining
optional parameters afterwards was merged wrongly: propose splitting it.

When the parts are first drawn, let the features this kind of app will grow inform
the cut and the names, and build nothing for features that do not exist.
