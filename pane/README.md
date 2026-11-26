# The seamful pane

A Claude Code mod that shows where a seamful project is, beside the chat: recipes
added, whether the code matches the agreed shape, how many functions are written, what
differs, and the next step. It reads `seamful map --json` in the session's folder and
refreshes after file edits, after `seamful` and `git` commands, and when a turn ends.

Load it for a session:

```bash
claude --plugin-dir path/to/seamful/pane
```

It opens by itself in a seamful project when the terminal is wide enough for a side
pane. `/seamful-pane` opens it at any width, and in any folder.
