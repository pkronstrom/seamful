"""What the tool drafts from the code without judgment: the functions where something
outside starts the app, and the path of a use case through the parts. The language the
layout names does the reading; a language that cannot follow calls yet says so."""

from dataclasses import dataclass, field
from pathlib import Path

from seamful.errors import SeamfulError
from seamful.extract import language_of


@dataclass
class Draft:
    hops: list[tuple[str, str]] = field(default_factory=list)
    stores: list[str] = field(default_factory=list)
    not_followed: int = 0
    entries: list[dict] = field(default_factory=list)


def entries(root: Path, manifest, pointers: list) -> list[dict]:
    """{part, name, file, line, how, uses, no_use} for each function where something outside
    starts the app, as the layout's language finds them. By file and line."""
    language = language_of(manifest.layout())
    return language.entries(root, manifest, pointers) if language else []


def follower(root: Path, manifest):
    """What follows calls through the parts, for `draft`; None when the layout's language
    cannot follow them yet."""
    language = language_of(manifest.layout())
    return language.follower(root, manifest) if language else None


def not_followed(manifest) -> str:
    """Why a use case's path cannot be drafted in this tree."""
    language = language_of(manifest.layout())
    title = language.title if language else "this app"
    return f"following calls is not available for {title} yet"


def draft(follow, pointers: list, use: str) -> Draft:
    """The path of a use case through the parts, from each `seam: use` pointer that names
    it, as `follow` (from `follower`) finds it."""
    if follow is None:
        raise SeamfulError("following calls is not available for this language yet")
    return follow(pointers, use)
