# Starting a product: the person shapes it

Do not write a product description for the person to approve. Shape it with them, and
keep it short: a long run of questions with no end in sight is its own failure.

1. **Say how long this takes.** Before the first question, name the four to six topics
   you will ask about, in their words (for example: how you log, the screen, stopping
   and fixing, the export). Put the position in each question's header: "2 of 5".
2. **Ask only what forks the product:** a choice whose options lead to different
   products. One per message, two or three options, your recommendation. Use the
   host's question tool when there is one. Ask about the product only. Aim for five
   or six questions and stop at eight.
3. **Sketch what will be seen.** A screen, a command's output, a summary: a small
   text mock-up beside each option that changes it.
4. **Everything else, assume and show.** Names, defaults, edge cases and anything with
   an obvious answer are yours to decide. They are shown in the walk-through, at the
   place where they matter, and never asked one by one.
5. **Play it back as a walk-through.** Take the person through the app in the order
   they would meet it: a day or a session, one use case after another, each step a
   line, with a sketch where something is seen. Mark every assumption where it
   appears ("assumed: an entry runs until the next one"). Then ask one question: is
   this the product, or what should change? Change it and replay only the part that
   changed. Nothing is written or scaffolded before this yes.
6. **Write it down**, from the walk-through: `PRODUCT.md` (the problem, who it is for,
   what it does, non-goals, a glossary) and the use cases in the bones.
7. **Propose the first version and what comes later**, and ask what a full product
   would still need. A use case that is planned and not in the first version
   stays in the bones with `later = true`: it needs no test and may name parts that
   do not exist yet. Other work goes into the project's tracker; with no tracker,
   a "Later" section at the end of `PRODUCT.md`.
   **When the first version is still too big**, cut it by these, in this order:
   - one thin path from start to end first: the use case that proves the app
     works at all, with the least behind it;
   - then the use cases that make new parts or stored data: they settle the shape,
     so they come before the ones that only reuse it;
   - a use case that stores something comes before the ones that read it;
   - split a use case that is too big by its steps (the first two now), by its data
     (one kind now), or by who starts it (the person now, the schedule later).
   Once the use cases are in the bones, `seamful map --use` lists for each what it
   needs that is not declared or agreed yet. The order is yours to judge.
8. **Show the parts.** Write the proposed parts and the use cases into
   `.seamful/bones.toml` as a draft, every part with what it `uses`, what it
   `keeps` of what the app remembers, and its `built_with`, so what the person
   sees is what would be agreed. Then show, each after one sentence saying what it
   shows, the output of `seamful map` (the Parts table), the card of each part
   (`seamful map <part>`), and each use case (`seamful map --use <name>`: its
   steps now, its path once there is code). Paste the output; do not redraw it.
   Invite changes: merge these, why is this separate.
   **Ask about the overall shape when it forks the app.** When the product will
   grow by many features of one kind (commands, integrations, formats), offer a
   small core with an explicit interface and each feature as a plugin beside it,
   against plain parts. Offer it only when two such features are in the first
   version or planned; with one, the interface would be a guess. Say what it
   buys (a new feature touches nothing that exists) and what it costs (the
   interface must be designed first, and changing it later touches every plugin).
   With that shape: the core's interface is one part, the plugins live under one
   part whose rule is one line, `each = { uses = ["<the interface>"] }`, and no
   part of the core names a plugin. A new plugin then costs no bones lines: it is
   a part once its file or folder exists. Write the choice in `.seamful/decisions.md`.
9. **Look ahead before settling the parts.** List the features an app like this
   usually grows and ask of each: would it land in an existing part without a new
   concept? Where a more general concept costs nothing now, take it and name it that
   way. Build nothing for later features; write the reasoning in the decisions file.
10. **Suggest how to build it, and let the person choose.** For each thing that
    matters (the language, what draws the screen, where data is kept, how it is
    delivered), name what you would use and why in one line, with an alternative
    where there is a real one. Suggest what fits the product: recipes
    (`seamful recipes`) are a head start, not the menu. For each choice say which it
    is: has a recipe; needs one and none exists; or just a library. For the middle
    kind, follow `recipes.md` and ask the person whether to add one. The person may
    pick or leave the rest to you. Then fill in or correct each part's `built_with`
    to match.
11. **Name what could sink it.** List the two or three assumptions the product
    stands on and you do not control: an outside service's limits or terms, data
    that may not exist, how a platform behaves. Probe each with something small (one
    request, one sample file). Each that fails or stays uncertain is a question for
    the person before the yes.
12. **Get the yes through "The stop"** in `SKILL.md`: the shape review first.
13. **Scaffold** after their yes (`seamful add` needs a clean tree: set the bones
    draft aside with `git stash`, add, then bring it back): `seamful add <recipes...> --param package=<name>`
    (`--dry-run` first) for the choices that have a recipe. Only recipes that carry
    suggestions draft anything into the bones. Then build the first version as
    `changing.md` says from its step 6, and agree once when its tests pass.

Record every technical choice in `.seamful/decisions.md`, whoever made it. A choice
that costs money, needs an account or is hard to leave always goes to the person.
