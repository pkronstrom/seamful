"""What does not fit the cutter yet, in one list: the `[[misfit]]` entries of the bones, each
with what the code shows of it. A misfit does not fail. The list may shrink freely and
grows only with the person's yes."""

import re
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from seamful import bones, pointers
from seamful.appmap import AppMap, Finding

STALE = "misfit-stale"
SMALLER = "misfit-smaller"  # an entry that names more than still does not fit
ADVICE = re.compile(r"[;:] ")  # in a finding's message, where what to do about it starts


@dataclass(frozen=True)
class Misfit:
    kind: str  # a finding's code, or `second-writer`, `twin`, `fused`
    about: str  # what it is about: the finding's subject, or what the entry names
    part: str  # what its row is listed under: a part, `entry`, kept data; "" for none
    text: str  # in plain words: `uses plugins against the cutter (3 lines)`
    parts: tuple[str, ...]  # the declared parts it is in
    why: str
    files: tuple[str, ...] = ()  # where it is marked in the code
    # of one between two parts: the names each part breaks the cutter with, as recorded
    by: tuple[tuple[str, tuple[str, ...]], ...] = ()
    # of one about a use case: (part, file) of each `seam: use` pointer where it enters
    enters: tuple[tuple[str, str], ...] = ()


def as_data(misfits: list[Misfit]) -> list[dict]:
    return [
        asdict(m)
        | {"parts": list(m.parts), "files": list(m.files), "by": dict(m.by)}
        | {"enters": [{"part": part, "file": file} for part, file in m.enters]}
        for m in misfits
    ]


def _lines(count: int) -> str:
    return f"({count} {'line' if count == 1 else 'lines'})"


def _between(entry: bones.MisfitSpec, settled: pointers.Settled, declared: bones.Bones) -> Misfit:
    """The misfit of an entry about two parts: the lines where one breaks the cutter with
    the other."""
    sites = [b for b in settled.breaks if (b.code, b.subject) == (entry.kind, entry.about)]
    source, target = bones.ends(entry.about)
    count = _lines(len({(found.file, found.line) for found in sites}))
    if entry.kind == "import-not-allowed":
        text = f"uses {target} against the cutter {count}"
    else:
        text = f"reaches into {pointers.possessive(target)} private names {count}"
    files = tuple(dict.fromkeys(found.file for found in sites))
    parts = tuple(dict.fromkeys(b.source for b in sites if b.source in declared.code))
    by = tuple(
        (part, tuple(sorted({name for b in sites if b.source == part for name in b.names})))
        for part in dict.fromkeys(b.source for b in sites)
    )
    return Misfit(entry.kind, entry.about, source, text, parts, entry.why, files, by)


def _writer(entry: bones.MisfitSpec, settled: pointers.Settled, declared: bones.Bones) -> Misfit:
    """The misfit of a `second-writer` entry, on the row of the data it is about."""
    data, part = bones.ends(entry.about, ":")
    marks = [p for p in settled.of("writes") if entry.about in (p.under, f"{p.name}: {p.part}")]
    text = f"also written by {part}" + (", outside the app" if part in declared.outside else "")
    files = tuple(dict.fromkeys(mark.file for mark in marks))
    parts = tuple(dict.fromkeys(mark.part for mark in marks if mark.part in declared.code))
    return Misfit(entry.kind, entry.about, data, text, parts, entry.why, files)


def _named(about: str) -> list[str]:
    return [name.strip() for name in about.split(",") if name.strip()]


def _parts_of(finding: Finding, declared: bones.Bones, app_map: AppMap) -> list[str]:
    """The declared parts a finding is about: its subject is a part, `part: symbol`, parts
    with commas between, or a file of a part; a use case, which is in none."""
    subject = "" if finding.code == "use-no-test" else finding.subject
    names = [subject.split(":")[0]] if ":" in subject else _named(subject)
    names += [app_map.part_of(subject) or ""]
    return [name for name in dict.fromkeys(names) if name in declared.parts]


def _computed(entry: bones.MisfitSpec, finding: Finding, parts: list[str]) -> Misfit:
    """The misfit of a finding the bones accept."""
    part = parts[0] if parts else ""
    text = finding.message.splitlines()[0]
    if entry.kind == "cycle":
        text = f"in a cycle with {', '.join(parts[1:])}"
    else:
        for start in (f"{part}: ", f"{part} ", f"part {part} ") if part else ():
            text = text.removeprefix(start)
        text = ADVICE.split(text)[0]  # what it is, without what to do about it
    return Misfit(entry.kind, entry.about, part, text, tuple(parts), entry.why)


def _declared(
    entry: bones.MisfitSpec, declared: bones.Bones, app_map: AppMap, root: Path
) -> tuple[Misfit, list[str]]:
    """The misfit of a `twin` or `fused` entry, and the names in its `about` that are
    neither a declared part nor a file or folder of the project."""
    names = _named(entry.about)
    parts, gone = [], []
    for name in names:
        if name in declared.parts:
            parts.append(name)
        elif "/" in name and (root / name).exists():
            parts.append(app_map.part_of(name) or "")
        else:
            gone.append(name)
    parts = [part for part in dict.fromkeys(parts) if part in declared.parts]
    if entry.kind == "fused":
        text = "several jobs in one part" if len(names) == 1 else f"several jobs: {entry.about}"
    elif len(names) == 1:
        text = "the same job in two places"
    elif any("/" in name for name in names):
        text = f"the same job in {' and '.join(names)}"
    else:
        text = f"the same job as {', '.join(names[1:])}"
    part = parts[0] if parts else ""
    return Misfit(entry.kind, entry.about, part, text, tuple(parts), entry.why), gone


def settle(
    declared: bones.Bones,
    findings: list[Finding],
    settled: pointers.Settled,
    app_map: AppMap,
    root: Path,
    whole: bool = True,
) -> tuple[list[Finding], list[Misfit]]:
    """The findings that stand, and what does not fit yet. A `[[misfit]]` entry takes the
    finding it names out of the findings; one the bones cannot hold, or that gives no
    reason, takes out nothing. With `whole` the findings are everything there is to find,
    so an entry that matches none of them is stale; a `twin` or `fused` entry is stale when
    something it names is gone, and one about an outside part that writes when what it
    names is no longer declared. A `cycle` entry takes every cycle among the parts it names.
    An entry that names more than is left of it is smaller now, and a warning says so."""
    entries = {
        (entry.kind, entry.about): entry
        for entry in declared.misfit
        if entry.kind in bones.IN_BONES and entry.why
    }
    by_key: dict[tuple[str, str], Finding] = {}
    for finding in findings:
        by_key.setdefault((finding.code, finding.subject), finding)
    kept = [f for f in findings if (f.code, f.subject) not in entries]
    misfits = []
    for key, entry in entries.items():
        if entry.kind in bones.DECLARED_MISFITS:
            misfit, gone = _declared(entry, declared, app_map, root)
            misfits.append(misfit)
            problem = f"names {', '.join(gone)}, which is no part and no file"
            left = len(_named(entry.about)) - len(gone)
            if gone and left >= (2 if entry.kind == "twin" else 1):
                kept.append(_stale(entry, problem, SMALLER, "take it out of its about"))
            elif gone:
                kept.append(_stale(entry, problem))
        elif entry.kind == "cycle":
            named = _named(entry.about)
            inside = [
                f for f in findings if f.code == "cycle" and set(_named(f.subject)) <= set(named)
            ]
            kept = [f for f in kept if f not in inside]
            misfits += [_computed(entry, f, _parts_of(f, declared, app_map)) for f in inside]
            left = [name for name in named if not any(name in _named(f.subject) for f in inside)]
            if inside and left and whole:
                fix = f"take {', '.join(left)} out of its about"
                kept.append(_stale(entry, "is now smaller", SMALLER, fix))
            elif not inside and whole:
                kept.append(_stale(entry, "no longer happens"))
        elif entry.kind == bones.SECOND_WRITER and (ends := bones.ends(entry.about, ":")) is None:
            continue  # reported as bones-invalid
        elif entry.kind == bones.SECOND_WRITER and ends[1] in declared.outside:
            if ends[0] in declared.keepers:
                misfits.append(_writer(entry, settled, declared))
            else:
                kept.append(_stale(entry, "names what is no longer declared"))
        elif entry.kind in bones.PAIRS and bones.ends(entry.about) is None:
            continue  # reported as bones-invalid
        elif key in by_key and entry.kind in bones.PAIRS:
            misfits.append(_between(entry, settled, declared))
        elif key in by_key and entry.kind == bones.SECOND_WRITER:
            misfits.append(_writer(entry, settled, declared))
        elif key in by_key:
            found = by_key[key]
            misfits.append(_computed(entry, found, _parts_of(found, declared, app_map)))
        elif whole:
            kept.append(_stale(entry, "no longer happens"))
    return kept, [_entering(misfit, settled) for misfit in misfits]


def _entering(misfit: Misfit, settled: pointers.Settled) -> Misfit:
    """A misfit about a use case, with where that use case enters the code."""
    if misfit.kind not in bones.ABOUT_A_USE:
        return misfit
    found = {(p.part, p.file) for p in settled.of("use") if p.name == misfit.about}
    return replace(misfit, enters=tuple(sorted(found)))


def written(
    declared: bones.Bones, settled: pointers.Settled, app_map: AppMap, root: Path
) -> list[Misfit]:
    """Every `[[misfit]]` entry as the bones have it, for a tree nothing is checked in:
    what the code shows of one between two parts, of a second writer, a `twin` or a
    `fused`; of any other, the parts its `about` names."""
    found = []
    for entry in declared.misfit:
        if entry.kind in bones.PAIRS and bones.ends(entry.about):
            found.append(_between(entry, settled, declared))
        elif entry.kind == bones.SECOND_WRITER and bones.ends(entry.about, ":"):
            found.append(_writer(entry, settled, declared))
        elif entry.kind in bones.DECLARED_MISFITS:
            found.append(_declared(entry, declared, app_map, root)[0])
        else:
            parts = tuple(name for name in _named(entry.about) if name in declared.parts)
            text = f"{entry.kind} ({entry.about})"
            found.append(Misfit(entry.kind, entry.about, "", text, parts, entry.why))
    return [_entering(misfit, settled) for misfit in found]


def _stale(
    entry: bones.MisfitSpec, problem: str, code: str = STALE, fix: str = "remove the entry"
) -> Finding:
    return Finding(
        code,
        "warn",
        f"misfit {entry.kind} ({entry.about}) {problem}; {fix}",
        bones.FILE,
        f"{entry.kind}: {entry.about}",
    )


def fitting(counted: list[str], misfits: list[Misfit]) -> dict:
    """{parts, of}: how many of the parts that are counted fit the cutter, those no
    misfit is in, and of how many."""
    apart = {part for misfit in misfits for part in misfit.parts}
    return {"parts": sum(1 for name in counted if name not in apart), "of": len(counted)}


def of_part(misfits: list[dict], part: str, files: set[str] | None = None) -> list[dict]:
    """The misfits, as data, that this part is in, and those about a use case that enters
    the code in it; with `files`, only where one of them holds its pointer."""
    return [
        misfit
        for misfit in misfits
        if part in misfit["parts"]
        or any(
            at["part"] == part and (files is None or at["file"] in files) for at in misfit["enters"]
        )
    ]


def text_for(misfit: dict, part: str) -> str:
    """A misfit in the words of one of the parts it is in: a cycle names the others, a
    second writer says what it also writes."""
    others = [name for name in misfit["parts"] if name != part]
    if misfit["kind"] == "cycle":
        return f"in a cycle with {', '.join(others)}"
    if misfit["kind"] == "second-writer":
        return f"also writes {misfit['part']}"
    names = _named(misfit["about"])
    if misfit["kind"] == "twin" and part in names and len(names) > 1:
        return f"the same job as {', '.join(name for name in names if name != part)}"
    return misfit["text"]


def rows(misfits: list[dict]) -> list[str]:
    """The misfits as the rows of `Does not fit yet`: what each is listed under, what it
    is, and where it is marked."""
    if not misfits:
        return []
    # the entries about the members of one part stand together, where the first of them is
    wild = [found[1] if (found := bones.WILD.search(m["about"])) else None for m in misfits]
    first = [wild.index(group) if group else i for i, group in enumerate(wild)]
    misfits = [m for _, m in sorted(zip(first, misfits, strict=True), key=lambda pair: pair[0])]
    cells = [
        ["the entry point" if m["part"] == bones.ENTRY else m["part"] or "—", m["text"]]
        + [", ".join(m["files"])]
        for m in misfits
    ]
    under = max(len(row[0]) for row in cells)
    # where it is marked stands in a column of its own, beside the rows that have one
    what = max((len(row[1]) for row in cells if row[2]), default=0)
    return [
        "  " + "   ".join([row[0].ljust(under), row[1].ljust(what), row[2]]).rstrip()
        for row in cells
    ]
