# Seamful

A CLI, recipes and agent skills for taking an idea to delivered software with a
coherent architecture. Version 0.1.0.

Read `docs/FOUNDING.md` first: Part 1 is the philosophy every decision is checked
against, Part 2 is the design.

When something new doesn't fit the existing design, rework the design so it fits
coherently; don't bolt it on. Before 1.0 there is no backwards compatibility:
no migration paths, aliases or leftovers from the old way.

Task tracker: aven
Next work: `aven list --ready` · before starting: `aven context <ref>` · state: `aven edit <ref> --status active|done`
Anything else: the `aven` skill. Keep task refs out of commits and docs.
