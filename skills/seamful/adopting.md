# Adopting an app that already exists

The aim is to get the app onto its bones quickly, so that the next feature is built
the seamful way. The bones say what the app is meant to be. Where the code does not
fit them, you record that in the bones and leave it; the list of what does not fit
is shown at every change and shrinks as features pass through. This is not a code
review and you fix nothing while adopting.

Work on a branch. Until the first agree, do not commit `.seamful/bones.toml`
yourself (`seamful init` and `seamful add` make their own commits). The only edits
to the app's code are `seam:` comments.

1. **Is it worth it?** Ask what the person wants to keep building on this app. A
   small app that is finished and tidy gains little; say so and stop.
2. **Set up.** `seamful init`, then
   `seamful add <recipes> --adopt --param package=<name>` for the technology already
   in use. `--adopt` records the recipe, writes none of its files, and drafts one
   `[parts]` entry per part it finds, with `uses` taken from today's imports.
   A recipe may need more parameters; the error names them, and
   `seamful recipes <name>` prints its guide. A recipe that records
   a shape from a file the app does not have (the tables in a `.sql` file, when
   this app keeps them in code) is refused: leave it out and note that in
   `.seamful/decisions.md`. `init` writes an `AGENTS.md`; when the app already has
   a `CLAUDE.md` or `AGENTS.md`, move its few lines there. For a technology that
   needs a recipe and has none, follow `recipes.md`.
3. **Look.** `seamful map` lists the parts with their size, who imports whom, and
   the code in no part. `seamful map --entries` lists where something outside
   starts the app (commands, routes, tools). Read the README and those entry
   functions. You do not need to read every part.
4. **Write the use cases, with the person.** Draft them from the README and the
   entries, as a walk-through in their words; five or six that carry the app are
   enough to start, and more are added when a feature needs them. Ask what is
   missing and what nobody uses any more: a use case the person drops is the
   cheapest deletion there is. For each:
   - put `# seam: use <name>` on the line above its entry function;
   - run `seamful map --use <name> --draft` and paste the drafted block, filling
     in the words. Its `stores` come from the `seam: writes` pointers of step 5.
     It cannot follow calls through objects, frameworks or inheritance, and says
     how many it skipped: a part that the path it prints lacks goes in `through`;
   - name the test that already exercises it with `test = "<path>"`. When none
     does, record a misfit (`kind = "use-no-test"`, `about` the use case); do not
     name a test of something else.
   Write a short `PRODUCT.md` from the walk-through: what the app is for, who uses
   it, what it must not become.
5. **Make the bones say what is meant.**
   - Give each drafted part one honest `purpose`. If it needs "also", write it.
   - Trim each `uses` to what the part should use. The draft lists what it imports
     today; a command line that reaches into storage directly is not meant to.
   - When the files or folders under one part are meant to follow one rule, say
     it once on that part, with no entry for each:
     `each = { uses = ["<part>"], loaded_by = "<the part that loads them>" }`.
     `seamful map` then shows how many keep it. Write no rule the app does not mean.
   - Code outside the package that the app needs becomes a part with `path`. A
     service the app calls, or that calls the app, is a part with `outside = true`.
   - What the app remembers goes in `keeps` on the one part that should own it.
     Put `# seam: writes <data>` where it is written; writers that are not the
     owner then fail by themselves.
6. **Accept what does not fit.** Run `seamful agree --dry-run`. Each failure gets a
   `[[misfit]]` entry in the bones, never a comment in code: `kind` (its code),
   `about`, and `why` (what should happen instead, what would make it worth doing).
   - an import the bones do not allow, a second writer, and a reach into private
     names (a warning in `seamful map`): `about` is what the line prints in `[…]`
     at its end (`cli -> store`, `orders: cli`); a cycle: its parts, with commas;
   - members past their rule: one entry for each target (`about = "plugins/* -> ui"`);
   - two paths doing the same job, or one part doing several: `kind = "twin"` or
     `"fused"`, `about` the parts or file paths. The tool cannot see these; you can.
   If a trim produces more entries than it is worth, the trim was wrong: put the
   part back in `uses`. Other warnings (missing descriptions, a part no use case
   reaches, `write-not-kept` for a store no part keeps, `entry-no-use` for
   commands with no use case) can wait. Old lint and test failures are not yours
   to silence.
7. **Show, then agree.** Follow "The stop" in `SKILL.md`, and add the "Does not
   fit yet" block from `seamful map` with what it means: this is what the app
   would shed to be the shape you just described, and nothing in it has to be done
   now. With their yes: `seamful agree "the app as it is, with what does not fit listed"`.
8. **Build the next feature.** That is the proof, and from here the daily loop in
   `SKILL.md` applies. A misfit is fixed when a feature passes through it and the
   fix is small, or as its own piece of work when the list stops shrinking or
   the person asks: read `lean.md` then.

Do not propose a target architecture for the whole app at once, and do not write a
separate debt list: the "Does not fit yet" block is the list, and the tool keeps it
true.
