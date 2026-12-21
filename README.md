# Seamful

![seamful](assets/banner.png)

Coding agents write code fast, and the architecture drifts just as fast. A few weeks in, the
structure is whatever piled up. Seamful keeps it deliberate.

You and your agent agree on the app's **bones**: its parts, what each one is for, which
other parts it may use, and which stored data it owns. A command-line tool checks the code
against them on every change. An import or a data write that breaks them fails, and the
bones change only through one labelled `agree:` commit that you said yes to.

- **Deterministic.** The CLI never calls a model. The agent skill brings the judgment; the
  tool brings the facts.
- **Python, TypeScript, Go, Rust, Swift and bash.** A small tool of scripts gets bones
  like an app: running another script is using it.
- **New or existing apps.** Start from an empty folder, or put an app you already have onto
  its bones and pay down what does not fit over time.

## What it looks like

`seamful map` shows the parts and what needs attention:

```
Parts
  part      what it is for                                       lines
  cli       the worklog command: start a task, list the day          8   32%
  journal   the record of the day                                   12   48%
  clock     what time it is, in one place, so tests can set it       5   20%
Everything fits the cutter: 3 parts.
Can be tightened, no yes needed
  cli may use clock and does not: take it out of its uses
The app now:  3 parts  3 connections  3 functions  1 dependency  27 lines  1 use case
```

When a change crosses a seam that was not agreed, it stops there:

```
$ seamful agree --dry-run
fail (2)
  cycle: import cycle: clock, journal
  import-not-allowed: clock imports journal, and clock's uses does not name journal (src/worklog/clock.py:12) [clock -> journal]
Cannot be agreed until the 2 failures above are fixed.
```

The fix is either the code (move the work to where it belongs) or the bones (say yes to the
new connection). A break you choose to live with for now goes on the **misfit** list, with a
reason, and stays visible on every change that touches it. ("The cutter" is the tool's name
for the bones laid over the code.)

## Install

You need [uv](https://docs.astral.sh/uv/) (it fetches Python 3.11+) and git.

```bash
uv tool install git+https://github.com/pkronstrom/seamful   # the CLI
npx skills add pkronstrom/seamful -g                        # the skill, for your agents
```

The skill works in any agent that reads `SKILL.md` skills. In Claude Code the repository is
also a plugin: `claude --plugin-dir <checkout>` gives you `/seamful:seamful`. Seamful is not
on PyPI; a package of that name there is something else.

## Quick start

With an agent: open Claude Code (or your agent) in an empty folder and type `/seamful`,
then say what you want to build. The skill asks about the product, proposes the bones for
your yes, builds the first use case and agrees the shape. For an existing app, run it in
the app's folder; it follows the adoption chapter of the skill.

With the CLI alone:

```bash
mkdir worklog && cd worklog
seamful init                                    # git, AGENTS.md, a commented .seamful/bones.toml
seamful add python cli sqlite --param package=worklog --param module=journal
# describe the parts in .seamful/bones.toml, write the code
seamful agree "worklog: a journal, a clock and the command"
seamful map                                     # where things stand, and the next step
seamful check                                   # the shape, plus the recipes' lint and tests
```

## Commands

| Command | Does |
|---|---|
| `seamful init` | makes the folder a project: git, `AGENTS.md` and a commented `.seamful/bones.toml` |
| `seamful recipes [name]` | lists the recipes (languages, a CLI, SQLite), or one recipe's params and guide |
| `seamful add <recipes...>` | scaffolds recipes, one commit each; `--adopt` records them for code that exists |
| `seamful agree <label>` | records the current shape as one `agree:` commit; `--dry-run` says what would change |
| `seamful check` | compares the code with the agreed shape and runs the recipes' lint, format and tests |
| `seamful map [part]` | the parts, what does not fit, what to look at and the next step; or one part's card |
| `seamful view` | one offline HTML page that shows the architecture |

Every command takes `--json`.

## Learn more

- [docs/REFERENCE.md](docs/REFERENCE.md): the bones file, `seam:` pointers, misfits, the
  language readers and every command in full.
- [docs/FOUNDING.md](docs/FOUNDING.md): why it works this way.
- [skills/seamful/](skills/seamful/SKILL.md): the skill the agent follows.
- [pane/](pane/README.md): an optional Claude Code side pane that shows where a project stands.

## Development

```bash
uv sync
uv run pytest -q              # offline
uv run pytest -q -m network   # scaffolds the real recipes with uv
```

## License

[MIT](LICENSE)
