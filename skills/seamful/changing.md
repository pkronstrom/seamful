# A change that needs a design

For the first version of a product and for every change after it that adds or moves
parts, brings a technology, or changes what is stored. Small changes follow the
daily card in `SKILL.md`.

1. **Describe.** Product questions, one at a time, with sketches where it shows.
   Name the use case that is new or changes.
2. **Consolidate first, when the signs are there:** two parts offering the same
   thing under other names, use cases with the same path and data, a family of
   near-identical names, each feature of this kind costing more than the last.
   Only then read `lean.md`. It is its own piece of work, done before the feature.
3. **Place.** Show how the parts change, in plain words. If the
   change brings a technology that keeps data, is reachable from outside, or needs
   secrets or its own tooling, read `recipes.md` first.
4. **Shape.** From a clean tree: edit `.seamful/bones.toml`; write the stubs with
   their `seam: use` pointers, and the use-case tests. A stub imports nothing
   it does not use yet, or the lint fails. The new tests fail until it is built.
5. **Show, and wait for the yes.** Run `seamful agree --dry-run` and follow "The
   stop" in `SKILL.md`; its review comes first. Do not agree yet: an agreed stub is
   a shape that does not work.
6. **Build.** Fill the stubs. `seamful check` as you go. Parts that share no files
   can be built by separate agents: read `delegating.md`.
7. **Finish, and agree once.** When the use-case tests pass, run
   `seamful check --strict` (in an adopted app it passes when only the old lint and
   format counts are left), then `seamful agree "<what this is>"`. Tell the person
   how to try it, what you left out, and what you could not test. Offer
   `seamful view`.
