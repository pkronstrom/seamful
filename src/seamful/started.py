"""What starts a part from outside the code: the commands the layout's `entry_points`
lists."""

from pathlib import Path

from seamful import weight
from seamful.appmap import AppMap
from seamful.extract import language_of


def commands(read, layout: dict | None) -> dict[str, str]:
    """Command name -> what it runs, such as `pantry.cli:main`. Nothing when the layout names
    no entry points, or the file or key is missing. `read(path)` gives a file's text or None."""
    value = weight.lookup(read, (layout or {}).get("entry_points"))
    if not isinstance(value, dict):
        return {}
    return {name: target for name, target in sorted(value.items()) if isinstance(target, str)}


def started(root: Path, layout: dict | None, app_map: AppMap) -> dict[str, list[str]]:
    """Part name -> what starts it, as a person reads it: `the <name> command` for each
    command that runs something in it, as the layout's language finds them. Only the parts
    something starts."""
    language = language_of(layout)
    return language.started(root, layout, app_map) if language else {}


def command(name: str) -> str:
    """A command that starts a part, in words."""
    return f"the {name} command"
