from pathlib import Path

from seamful import bones, gitops
from seamful.cli import emit
from seamful.errors import SeamfulError

AGENTS = """# {name}

This is a seamful project. Use the `seamful` skill before changing code; the shape
changes only through `seamful agree`.

- What this is for, and what it must not become: `PRODUCT.md` (when present)
- The agreed shape: `.seamful/bones.toml` (the parts, what each uses and keeps, which
  belong to another and the rule for those, the use cases, what does not fit yet) and
  `.seamful/shapes/`. Search tools skip hidden folders, so open these by path.
- Two comments attach code to it: `seam: use <use-case>` where a use case enters the
  code, `seam: writes <data>` where kept data is written.
- Run `seamful map` for the overview and the next step.
- Before changing a file, run `seamful map <path of the file>`: the card of its part,
  with what does not fit there yet and the tests to run.
"""


COMMIT = "chore: seamful init"


def run(args) -> int:
    root = Path.cwd()
    if (root / ".seamful" / "manifest.toml").exists():
        raise SeamfulError("already a seamful project")
    if not gitops.is_repo(root):
        gitops.git(root, "init", "-q", "-b", "main")
    wanted = {
        ".seamful/manifest.toml": "version = 1\n",
        "AGENTS.md": AGENTS.format(name=root.name),
        bones.FILE: bones.HEADER,
    }
    created = []
    for relative, content in wanted.items():
        path = root / relative
        if path.exists():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        created.append(relative)
    gitops.commit(root, created, COMMIT)
    emit(
        args,
        {"created": created, "committed": COMMIT},
        f"Initialised: {', '.join(created)}\nCommitted: {COMMIT}",
    )
    return 0
