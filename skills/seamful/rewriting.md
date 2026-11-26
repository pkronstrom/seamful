# Rewriting an app from what it does

Use this when the old structure is the problem: the app is organised around
something the product does not need, and adopting it would put more on the "Does
not fit yet" list than on the bones. You take the old app's behaviour and leave its
structure behind. It pays when the old app can be read from outside (a README,
route or command lists, test names); when it cannot, say so and adopt instead.

A rewrite is also the cheapest moment to change the product: drop what nobody
uses, merge two ways of doing one thing, simplify a screen. Those are the person's
decisions; your job is to put them as questions.

1. **Keep the old app read-only** beside a fresh folder, and `seamful init` the new
   one. Never design inside the old tree.
2. **Read only the outside:** the README or agent notes, packaging and deploy files,
   the list of routes or commands, the names of the tests, what the screen shows.
   Read an entry function only until you know what the person gets.
3. **Write the inventory** in `docs/inventory.md` of the new project: the use cases
   in the person's words; what the app remembers; the outside services; what
   existing callers depend on by name (routes, field names, files on disk); and a
   list headed "could not tell what this is for".
4. **Clear that list before designing.** For each item read just enough to call it a
   behaviour to keep or a leftover. Limits, queues and clean-up jobs hide here:
   they have no use case, and a rewrite that skips this step loses them.
5. **Ask keep, drop or merge,** one question per message, the simpler option
   recommended, only where the answer changes the product. Always ask who calls
   the app today, and what it must never do to the machine it runs on.
6. **Play it back as a walk-through,** marking what changes from the old app, and
   get the yes. From here follow `starting.md` from its step 6.
7. **`PRODUCT.md` gets two more sections:** "Kept for existing callers" and
   "Qualities with no use case" (memory limits, queuing, what is tolerated as
   input).
8. **Put the old code away and design the parts afresh.** Scaffold the recipes
   first, then draft the whole product in the bones and show it.
9. **Cut to one thin use case** by the rules in `starting.md`. Mark the use cases
   that are not in the first version `later = true` in the bones, each with its
   parts in `through`, and take the parts only they need out of `[parts]`.
10. **Build it.** Look into the old code only by use case, for one hard detail (a
    protocol, a file format, how a model is called), never for how it is arranged.
    Write each such look in `.seamful/decisions.md`.
11. **Before each later use case,** compare the old routes and test names for it
    with yours and say what you are leaving out.
12. **Before switching over,** run the old app's callers, or its outside-facing
    tests, against the new one.
