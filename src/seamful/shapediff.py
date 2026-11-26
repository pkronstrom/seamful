"""What agreeing now would change, in plain words: the agreed bones and shape files
against the working bones and what the code would produce."""

import re
from dataclasses import dataclass

from seamful import bones, gitops, pointers, shapes, weight
from seamful.extract import language_of
from seamful.manifest import Manifest
from seamful.project import Project

MAX_SHAPE_LINES = 40
# changes that tighten the shape: a permission, a dependency or a misfit goes
TIGHTER = {"uses-lost", "dependency-removed", "misfit-removed", "misfit-smaller"}
# changes that do not need the person's yes; every other kind does
NO_YES = TIGHTER | {"shape-line", "wording", "built-with", "test-place", "later-use"}
NO_YES |= {"members", "rule-added", "rule-changed"}  # a rule needs it for what it lets a part use
NO_YES |= {"warning-accepted"}  # a warning never fails, so accepting one loosens nothing
# the three lists of a dry run: what parts may now use and what is newly accepted as not
# fitting need the person's yes; what parts may no longer use does not
GAINED, LOST, ACCEPTED = "May now use", "May no longer use", "Newly accepted as not fitting"
# (how the kinds start, what the yes sentence calls them), in the order it says them: every
# kind that needs the person's yes
YES = (
    (("part-", "path", "details"), "the parts"),
    (("outside-",), "the outside services"),
    (("uses-", "rule-"), "who may use whom"),
    (("data-",), "what the app remembers"),
    (("use-",), "the use cases"),
    (("misfit-", "second-writer-"), "what does not fit"),
    (("dependency-",), "the dependencies"),
)


@dataclass(frozen=True)
class Change:
    kind: str  # "part-added", "uses-gained", "shape-line", …
    text: str  # one line, in plain words
    shape: str | None = None  # the heading it is listed under: a shape, or one of the three lists
    part: str | None = None  # for a line of the interfaces file: the part it is in


def _sentence(text: str) -> str:
    text = text.strip()
    return text if not text or text[-1] in ".!?" else text + "."


def _names(names: list[str] | tuple[str, ...]) -> str:
    return ", ".join(names)


def _test(name: str, before: str | None, after: str | None) -> list[Change]:
    """Where a part's own test or a use case's test is: a detail that needs no yes."""
    if before == after:
        return []
    return [Change("test-place", f"Other details of {name} changed: test.")]


def _built_with(name: str, before: tuple[str, ...], after: tuple[str, ...]) -> list[Change]:
    if before == after:
        return []
    if not after:
        return [Change("built-with", f"{name} no longer says what it is built with.")]
    return [Change("built-with", f"{name} is now built with {_names(after)}.")]


def _path(name: str, before: str | None, after: str | None) -> list[Change]:
    """Where a part's code lives, when that is, or was, outside the package."""
    if before == after:
        return []
    if after is None:
        return [Change("path", f"{name} is now in the package: it can be imported.")]
    return [Change("path", f"{name} is code at {after}, outside the package: run, not imported.")]


def _rule(each: bones.Each) -> str:
    said = f"each member may use {_names(each.uses) or 'nothing more'}"
    return said + (f"; {each.loaded_by} loads them by name" if each.loaded_by else "")


def _parts(old: bones.Bones, new: bones.Bones, written: set[str]) -> list[Change]:
    """The parts that came, went and changed, and their rules. `written` are the parts
    with an entry: the purpose of any other is its docstring, and no detail of the bones."""
    changes = []
    for name, spec in new.parts.items():
        before = old.parts.get(name)
        if before is None and spec.outside:
            changes.append(Change("outside-added", f"New outside service: {name}."))
        elif before is None:
            purpose = _sentence(spec.purpose)
            changes.append(Change("part-added", f"New part: {name}. {purpose}".rstrip()))
        was = before or bones.PartSpec(name, "", outside=spec.outside)  # what a new one says is new
        changes += _path(name, was.path, spec.path)
        if spec.each and not was.each:
            changes.append(Change("rule-added", f"New rule for {name}: {_rule(spec.each)}."))
        elif spec.each != was.each:
            said = f"is now: {_rule(spec.each)}" if spec.each else "is withdrawn"
            kind = "rule-changed" if spec.each else "rule-withdrawn"
            changes.append(Change(kind, f"The rule of {name} {said}."))
        if spec.members != was.members:
            said = f"are now {_names(spec.members)}" if spec.members else "are no longer named"
            changes.append(Change("members", f"The members of {name} {said}."))
        changes += _built_with(name, was.built_with, spec.built_with)
        if before is not None:
            changed = [f for f in ("purpose", "outside") if getattr(before, f) != getattr(spec, f)]
            changed = [f for f in changed if f != "purpose" or name in written]
            if changed:
                said = f"Other details of {name} changed: {', '.join(changed)}."
                changes.append(Change("details", said))
            changes += _test(name, before.test, spec.test)
    for name, spec in old.parts.items():
        if name not in new.parts:
            what = "outside service" if spec.outside else "part"
            kind = "outside-removed" if spec.outside else "part-removed"
            changes.append(Change(kind, f"Removed {what}: {name}."))
    return changes


def _may(declared: bones.Bones) -> dict[str, set[str]]:
    """Part -> what it may use, with the rules and the entries of members applied; and
    another part's members, by name, for the part a rule names as loading them."""
    may = {name: set(declared.needs(name)) for name in declared.parts}
    for part in declared.parts.values():
        if part.each and part.each.loaded_by not in ("", part.name):
            may.setdefault(part.each.loaded_by, set()).add(f"{part.name}/* by name")
    return may


def _allowed(old: bones.Bones, new: bones.Bones) -> list[Change]:
    """What each part may now use and could not, and what it may no longer use, pair by
    pair: however the bones word it, the first needs the person's yes."""
    was, now = _may(old), _may(new)
    changes = []
    for kind, heading, before, after in (
        ("uses-gained", GAINED, was, now),
        ("uses-lost", LOST, now, was),
    ):
        for name in after:
            # what a part that goes could use goes with it
            if name in now and (more := sorted(after[name] - before.get(name, set()))):
                changes.append(Change(kind, f"{name} -> {_names(more)}", heading))
    return changes


def where(old: bones.Bones, new: bones.Bones, known: set[str]) -> list[dict]:
    """Where what a change adds fits: {part, new, uses, new_uses, used_by, new_used_by} for
    each part that is new, or may now use something it could not. `known` are the parts
    that were agreed, by an entry or by their code."""
    was, now = _may(old), _may(new)
    gained = {name: now[name] - was.get(name, set()) for name in new.parts}
    return [
        {
            "part": name,
            "new": name not in known,
            "uses": sorted(now[name]),
            "new_uses": sorted(gained[name]),
            "used_by": new.users(name),
            "new_used_by": [user for user in new.users(name) if name in gained[user]],
        }
        for name in new.parts
        if name not in known or gained[name]
    ]


def _kept(old: bones.Bones, new: bones.Bones) -> list[Change]:
    """The stored data that came, went, moved to another part or lives somewhere else."""
    was, now = old.keepers, new.keepers
    changes = []
    for name, part in now.items():
        where = new.parts[part].keeps[name]
        if name not in was:
            changes.append(Change("data-added", f"New stored data: {name}, owned by {part}."))
        elif was[name] != part:
            said = f"Stored data {name}: owner changed from {was[name]} to {part}."
            changes.append(Change("data-owner", said))
        if name in was and old.parts[was[name]].keeps[name] != where:
            said = f"Stored data {name} is now kept: {_sentence(where)}"
            changes.append(Change("data-stored-in", said))
    changes += [
        Change("data-removed", f"Removed stored data: {name}.") for name in was if name not in now
    ]
    return changes


def _does(use: bones.UseSpec) -> tuple:
    """What a use case does: what it stores, the parts named as serving it, and whether a
    person starts it. Its story, its steps and the words of its trigger are wording."""
    return use.stores, use.through, bool(use.trigger.strip())


def _uses(old: bones.Bones, new: bones.Bones) -> list[Change]:
    changes = []
    for name, use in new.uses.items():
        before = old.uses.get(name)
        story = _sentence(use.story)
        if use.later:  # the plan, not the shape: said in a line, whatever changed
            if before is None or not before.later:
                changes.append(Change("later-use", f"Planned for later: {name}. {story}".rstrip()))
            elif before != use:
                changes.append(Change("later-use", f"The plan for {name} changed."))
        elif before is None or before.later:
            changes.append(Change("use-added", f"New use case: {name}. {story}".rstrip()))
        elif _does(before) != _does(use):
            changes.append(Change("use-changed", f"What {name} does changed."))
        else:
            if (before.story, before.steps, before.trigger) != (use.story, use.steps, use.trigger):
                changes.append(Change("wording", f"The wording of {name} changed."))
            changes += _test(name, before.test, use.test)
    for name, before in old.uses.items():
        if before.later and name not in new.uses:
            changes.append(Change("later-use", f"No longer planned: {name}."))
        elif not before.later and (name not in new.uses or new.uses[name].later):
            changes.append(Change("use-removed", f"Removed use case: {name}."))
    return changes


SETS = ("cycle", *bones.DECLARED_MISFITS)  # the misfits whose `about` is a set of names


def _about(entry: bones.MisfitSpec) -> tuple[str, frozenset[str]]:
    """What a `[[misfit]]` entry is about: the names of a set, in any order, or one thing."""
    names = entry.about.split(",") if entry.kind in SETS else [entry.about]
    return entry.kind, frozenset(name.strip() for name in names)


def _misfits(old: bones.Bones, new: bones.Bones) -> list[Change]:
    """The `[[misfit]]` entries that came and went: a new one needs the person's yes; one
    that goes, or names fewer of the names an agreed one did, does not."""
    before = {_about(e): e for e in old.misfit}
    after = {_about(e) for e in new.misfit}
    changes, smaller = [], set()
    for e in new.misfit:
        kind, names = _about(e)
        was = next((key for key in before if key[0] == kind and names < key[1]), None)
        if (kind, names) in before:
            continue
        if was is None and kind in bones.WARNINGS:
            said = _sentence(f"Warning accepted: {kind} ({e.about}): {e.why}")
            changes.append(Change("warning-accepted", said))
        elif was is None:
            changes.append(Change("misfit-added", f"{kind} ({e.about}): {e.why}", ACCEPTED))
        else:
            smaller.add(was)
            gone = _names(sorted(was[1] - names))
            said = f"Smaller misfit: {kind} ({e.about}), no longer {gone}."
            changes.append(Change("misfit-smaller", said))
    changes += [
        Change("misfit-removed", f"No longer a misfit: {e.kind} ({e.about}).")
        for key, e in before.items()
        if key not in after and key not in smaller
    ]
    return changes


def dependency_changes(project: Project, manifest: Manifest) -> list[Change]:
    """Direct dependencies added or removed since the shape was last agreed."""
    layout = manifest.layout()
    before = weight.dependencies(lambda f: gitops.show_agreed(project.root, f), layout)
    after = weight.dependencies(weight.reader(project.root), layout)
    added = [Change("dependency-added", f"New dependency: {n}.") for n in after if n not in before]
    removed = [
        Change("dependency-removed", f"Dependency removed: {n}.") for n in before if n not in after
    ]
    return added + removed


SIGNED = re.compile(r"((?:async )?[\w.]+)(\(.*)")  # a function of the interfaces file


def _signature_change(before: str, after: str, parameters) -> str | None:
    """What changed between two signatures of one function: `added due: str = ''; removed
    tags; changed n: int → n: float; returns int → str`. None when that cannot be said.
    `parameters` reads a signature, as the language's `parameters` does."""
    old, new = parameters(before), parameters(after)
    if old is None or new is None:
        return None
    returns = (old.pop("->"), new.pop("->"))
    said = [f"added {new[name]}" for name in new if name not in old]
    said += [f"removed {name}" for name in old if name not in new]
    said += [f"changed {old[n]} → {new[n]}" for n in old if n in new and old[n] != new[n]]
    said += [f"returns {returns[0]} → {returns[1]}"] if returns[0] != returns[1] else []
    return "; ".join(said) or None


def _signatures(lines: list[str], parameters) -> list[str]:
    """The changed lines of one part in the interfaces file, with a function whose signature
    changed said on one line, as what changed: `~ add: added due: str = ''`. That is a name
    with one line removed and one added; any other line stays as it is, so a function that
    moved to another part is one that went and one that came."""
    signed = [match.groups() if (match := SIGNED.fullmatch(line[2:])) else None for line in lines]
    ends: dict[str, dict[str, list[str]]] = {}
    for line, found in zip(lines, signed, strict=True):
        if found:
            ends.setdefault(found[0], {"-": [], "+": []})[line[0]].append(found[1])
    said = {
        name: _signature_change(sides["-"][0], sides["+"][0], parameters)
        for name, sides in ends.items()
        if len(sides["-"]) == 1 == len(sides["+"])
    }
    shown = []
    for line, found in zip(lines, signed, strict=True):
        if not found or not said.get(found[0]):
            shown.append(line)
        elif line[0] == "+":
            shown.append(f"~ {found[0]}: {said[found[0]]}")
    return shown


def _part_lines(before: str, after: str, whole: bool, parameters) -> list[tuple[str, str]]:
    """The changed lines of the interfaces file, each with the part it is in."""
    old, new = shapes.sections(before), shapes.sections(after)
    found = []
    for part in [*new, *(part for part in old if part not in new)]:
        lines = shapes.diff_lines("\n".join(old.get(part, ())), "\n".join(new.get(part, ())))
        if not lines and (part in old) != (part in new):
            lines = [f"{'+' if part in new else '-'} (no functions or fields)"]
        found += [(line, part) for line in (lines if whole else _signatures(lines, parameters))]
    return found


def _shape_lines(heading: str, before: str, after: str, parameters, whole: bool) -> list[Change]:
    """The changed lines of one shape file; `parameters` reads a signature of the interfaces
    file, None for any other shape."""
    if parameters:
        lines = _part_lines(before, after, whole, parameters)
    else:
        lines = [(line, None) for line in shapes.diff_lines(before, after) if line[2:].strip()]
    changes = [Change("shape-line", line, heading, part) for line, part in lines[:MAX_SHAPE_LINES]]
    if len(lines) > MAX_SHAPE_LINES:
        more = f"… and {len(lines) - MAX_SHAPE_LINES} more"
        changes.append(Change("shape-line", more, heading))
    return changes


# a line for one name that one part breaks the bones with, in one file
MISFIT = re.compile(r"misfit (\S+) (.+?): (\S+(?: by \S+)?) \((.+?)\)")
SECOND_WRITER = re.compile(r"writes (\S+) in (.+?) \((.+?)\)" + re.escape(pointers.NOT_OWNER))
COUNT = re.compile(r"([^)]*), (\d+) lines\)")


def _counted(line: str) -> tuple[str, int]:
    """A line of the pointers file without its count, and how many lines of code it says
    it stands for."""
    match = COUNT.match(line)
    return (f"{match.group(1)}){line[match.end() :]}", int(match.group(2))) if match else (line, 1)


def _counts(text: str) -> dict[str, int]:
    found: dict[str, int] = {}
    for line, count in map(_counted, text.splitlines()):
        found[line] = found.get(line, 0) + count
    return found


def _pointers(before: str, after: str, old: bones.Bones) -> list[Change]:
    """What changed in the pointers file. What does not fit may shrink freely and grows
    only with the person's yes: more of a misfit that was agreed (another name, another
    file or more lines) is said in a sentence and needs it. What a new entry of the bones
    accepts is listed as lines of the shape: the entry itself is what needs the yes."""
    was, now = _counts(before), _counts(after)
    agreed = {(e.kind, e.about) for e in old.misfit}
    misfits: dict[tuple, list[str]] = {}  # a misfit, in a file -> the names that are new there
    grown, lines = [], []
    for line in shapes.diff_lines(before, after):
        text = _counted(line[2:])[0]
        if not text.strip() or text.startswith("#"):
            continue
        misfit, writer = MISFIT.fullmatch(text), SECOND_WRITER.fullmatch(text)
        # a second writer is accepted by an entry of its own, or by one about a group
        writers = [writer[2], *(f"{h}/*" for h in old.holders(writer[2]))] if writer else []
        keys = {(bones.SECOND_WRITER, f"{writer[1]}: {part}") for part in writers}
        key = (misfit[1], misfit[2]) if misfit else None
        count, more = was.get(text, 0), now.get(text, 0)
        if more <= count or not agreed.intersection({key, *keys}):
            lines.append(Change("shape-line", line, "Pointers"))
        elif line.startswith("+") and misfit:
            said = (
                f" on {count} → {more} lines" if count else f" on {more} lines" if more > 1 else ""
            )
            misfits.setdefault((*key, misfit[4]), []).append(misfit[3] + said)
        elif line.startswith("+"):
            name, part, file = writer.groups()
            said = f"{name} is now also written by {part} ({file})."
            if count:
                said = (
                    f"{name} is written on more lines by {part} ({file}, {count} → {more} lines)."
                )
            grown.append(Change("second-writer-added", said, ACCEPTED))
    return (
        [
            Change(
                "misfit-added",
                f"more of {code} ({subject}): {', '.join(names)} in {file}",
                ACCEPTED,
            )
            for (code, subject, file), names in misfits.items()
        ]
        + grown
        + lines
    )


def before(agreed: str | None, new: bones.Bones) -> tuple[bones.Bones, set[str]]:
    """The agreed bones, from their text, with the parts their rules make of the code of
    today, so that a new member is no change of them; and the parts they name in an entry.
    Agreed bones that can no longer be read hold nothing: all of it is new."""
    old = bones.held(agreed) or bones.Bones()
    docs = {name: part.purpose for name, part in new.parts.items()}
    return bones.complete(old, docs), set(old.parts)


def describe(
    project: Project,
    manifest: Manifest,
    compared: list[shapes.ShapeState],
    agreed: str | None,
    new: bones.Bones,
    whole: bool = False,
) -> tuple[list[Change], bool]:
    """What agreeing now would change, and whether that needs the person's yes. `compared`
    is every shape file against what was agreed, `agreed` the text of the agreed bones,
    `new` the bones of the tree with the parts its rules make. A function whose signature
    changed is one line that says what changed; with `whole`, its two signatures."""
    path = project.bones_path
    working = path.read_text(encoding="utf-8") if path.is_file() else None
    old = before(agreed, new)[0]
    written = set(bones.parse(working).parts) if working is not None else set()
    changes = _parts(old, new, written) + _kept(old, new) + _uses(old, new) + _misfits(old, new)
    changes += _allowed(old, new)
    if not changes and agreed != working:
        changes.append(Change("wording", "The plan of the parts changed in wording only."))
    changes += dependency_changes(project, manifest)
    states = {state.file: state for state in compared}
    language = language_of(manifest.layout())
    for _, shape in manifest.shapes():
        state = states[shapes.path_of(shape)]
        builtin = shapes.is_interfaces(shape["produce"])
        heading = "Functions and fields" if builtin else shape["name"]
        if state.produced is None:
            continue  # its source is missing: a failing finding, and nothing to compare
        parameters = (language.parameters if language else lambda _: None) if builtin else None
        changes += _shape_lines(heading, state.agreed or "", state.produced, parameters, whole)
    if pointers.FILE in states:
        state = states[pointers.FILE]
        changes += _pointers(state.agreed or "", state.produced, old)
    lists = (None, GAINED, LOST, ACCEPTED)  # the sentences, the three lists, then the shapes
    changes.sort(key=lambda c: lists.index(c.shape) if c.shape in lists else len(lists))
    return changes, any(c.kind not in NO_YES for c in changes)


MAX_LINES = 40  # a dry run with more change lines than this prints a summary of them
# (kinds, one, several): what a summary counts, in the order it says them
SUMMED = (
    (("part-added",), "new part", "new parts"),
    (("outside-added",), "new outside service", "new outside services"),
    (("data-added",), "new stored data", "new stored data"),
    (("use-added",), "new use case", "new use cases"),
    (("misfit-added",), "new misfit", "new misfits"),
    (("warning-accepted",), "accepted warning", "accepted warnings"),
    (("second-writer-added",), "new second writer", "new second writers"),
)
CONNECTIONS = {"uses-gained", "uses-lost"}


def summary(changes: list[Change], before: weight.Weight, now: weight.Weight) -> str:
    """Many changes on one line: `24 new parts, 5 new outside services, 1 new misfit,
    112 connections, and 310 other lines`. The connections are how many more, or
    fewer, the app would have."""
    said, counted = [], 0
    for kinds, one, several in SUMMED:
        count = sum(1 for change in changes if change.kind in kinds)
        counted += count
        if count:
            said.append(f"{count:,} {one if count == 1 else several}")
    counted += sum(1 for change in changes if change.kind in CONNECTIONS)
    more = now.connections - before.connections
    if more:
        word = "connection" if abs(more) == 1 else "connections"
        said.append(f"{more:,} {word}" if more > 0 else f"{-more:,} fewer {word}")
    other = len(text(changes)) - counted
    if other:
        said.append(f"{'and ' if said else ''}{other:,} other {'line' if other == 1 else 'lines'}")
    return ", ".join(said)


def yes_line(changes: list[Change]) -> str:
    """`Needs the person's yes: this changes the use cases and the dependencies.`: what
    among these changes needs it; when none does, that none is needed."""
    kinds = {change.kind for change in changes} - NO_YES
    if not kinds and any(change.kind in TIGHTER for change in changes):
        return "No yes needed: this tightens the shape, and nothing in it is loosened."
    if not kinds:
        return "No yes needed: only functions, fields and small details change."
    said = [words for starts, words in YES if any(kind.startswith(starts) for kind in kinds)]
    listed = " and ".join(filter(None, (", ".join(said[:-1]), said[-1])))
    return f"Needs the person's yes: this changes {listed}."


def text(changes: list[Change]) -> list[str]:
    """The changes as printed: one per line, shape lines under their heading."""
    lines, heading, part = [], None, None
    for change in changes:
        if change.shape is not None and change.shape != heading:
            heading, part = change.shape, None
            lines.append(heading)
        if change.part is not None and change.part != part:
            part = change.part
            lines.append(f"  [{part}]")
        lines.append(f"  {change.text}" if change.shape is not None else change.text)
    return lines


def as_data(changes: list[Change]) -> list[dict]:
    return [
        {"kind": c.kind, "text": c.text}
        | ({"shape": c.shape} if c.shape else {})
        | ({"part": c.part} if c.part else {})
        for c in changes
    ]
