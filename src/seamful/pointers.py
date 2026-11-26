"""`seam:` pointers: comments that attach code to the cutter where its place cannot say.

    def add(text):  # seam: use add-todo        where a use case enters the code
    # seam: writes todos                        this code writes that kept data

A pointer is read in any text file git tracks or would track, and in every source file of
a part, after `#`, `//`, `--` or `/*`.
It is about the line it ends, or, alone on its line, about the line below. It belongs to
the part its file is in; in a file in no part it attaches nothing and is only listed.
"""

import re
from dataclasses import dataclass, replace
from pathlib import Path

from seamful import bones, gitops
from seamful.appmap import ROOT, AppMap, Finding
from seamful.extract import LANGUAGES, Reach, language_for_file, language_named, private_reaches
from seamful.project import SEAMFUL, SHAPES

KINDS = ("use", "writes")
POINTER = re.compile(r"(?:#|//|--|/\*)\s*seam:[ \t]*(" + "|".join(KINDS) + r")\b[ \t]*(.*)")
NAMES = re.compile(r"[^\s,]*(?:\s*,\s*[^\s,]+)*")  # one name, or several with commas between
CLOSERS = ("*/", "-->")  # what ends a comment that has an end, after the pointer
FILE = f"{SHAPES}/pointers.txt"
HEADER = (
    "# Produced by seamful from the `seam:` pointers in the code, and from what the bones "
    "accept of it as not fitting. Changes only through `seamful agree`."
)
NOT_OWNER = ", not its owner"  # ends the line of a `writes` pointer outside the part that keeps it


@dataclass(frozen=True)
class Pointer:
    kind: str  # one of KINDS
    name: str  # the use case, or the kept data
    file: str  # relative to the project root, posix
    line: int  # the line it is about
    part: str | None  # the part its file is in, `entry` for the entry point; None: no part
    # in a source file, the first lines of the functions and classes around that line
    inside: tuple[int, ...] = ()
    under: str = ""  # of a second writer: the `about` of the entry for a group that accepts it
    seen: bool = False  # no comment: a statement on that line writes the table of this name

    @property
    def said(self) -> str:
        """The pointer as it is written, and where: `seam: use add at src/app/cli.py:3`."""
        return f"seam: {self.kind}{' ' if self.name else ''}{self.name} at {self.file}:{self.line}"


def _files(root: Path, app_map: AppMap) -> list[str]:
    """The text files that hold `seam:`, seamful's own apart: those git tracks or would
    track, or in a folder that is no repository every file; and every source file of a
    part, whether or not git ignores it: what the map reads, the pointers are read in."""
    what = ["-e", "seam:", "--", ".", f":(exclude){SEAMFUL.rstrip('/')}"]
    found = {
        path.relative_to(root).as_posix()
        for module in app_map.modules
        for name in LANGUAGES
        for path in language_named(name).source_files(root / module.path)
    }
    for which in ("--untracked", "--no-index"):
        result = gitops.run(root, "grep", "-l", "-I", "-z", which, *what)
        if result.returncode <= 1:  # 1: nothing found
            return sorted(found.union(path for path in result.stdout.split("\0") if path))
    return sorted(found)


def _comments(text: str, language) -> list[tuple[int, bool, str]]:
    """(line, whether it is alone on its line, the comment from its marker on) for each
    comment that may hold a pointer. In a source file, what its language reads as a
    comment, when it reads one; in any other text every line that holds one."""
    said = language.comments(text) if language else None
    if said is not None:
        return said
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        match = POINTER.search(line)
        if match:
            found.append((number, not line[: match.start()].strip(), line[match.start() :]))
    return found


def read(root: Path, app_map: AppMap) -> list[Pointer]:
    """Every pointer in the project, by file and line."""
    found = []
    for file in _files(root, app_map):
        try:
            text = (root / file).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if "seam:" not in text:
            continue
        part = app_map.part_of(file)
        # the first and last line, and the line of its `def` or `class`, of each definition
        language = language_for_file(file)
        spans = language.definitions(root / file) if language else []
        for number, alone, comment in _comments(text, language):
            match = POINTER.search(comment)
            if match is None:
                continue
            kind, rest = match.group(1), match.group(2).strip()
            for closer in CLOSERS:
                rest = rest.removesuffix(closer).strip()
            line = number + 1 if alone else number
            inside = tuple(sorted(at for start, end, at in spans if start <= line <= end))
            found += [
                Pointer(kind, name, file, line, bones.ENTRY if part == ROOT else part, inside)
                for name in map(str.strip, NAMES.match(rest).group().split(","))
            ]
    return sorted(found, key=lambda p: (p.file, p.line, p.kind, p.name))


TEST_REACH = "test-reach"  # a test that reaches into a part's private names: a warning only


@dataclass(frozen=True)
class Break:
    """One line that breaks the cutter: an import the bones do not allow, or a reach into
    another part's private names."""

    code: str  # "import-not-allowed" | "private-reach" | TEST_REACH
    source: str  # the part whose file it is; `entry` for the entry point; `tests` for a test
    target: str
    file: str
    line: int
    # what it breaks them with: the names an import imports, as written, the dotted start of
    # a string that names a part, or the private name reached
    names: tuple[str, ...]
    named: bool = False  # an import-not-allowed that is a load by name, not an import
    under: str = ""  # the `about` of the entry for a group that accepts it

    @property
    def subject(self) -> str:
        return self.under or f"{self.source} -> {self.target}"


def breaks(app_map: AppMap, declared: bones.Bones, reaches: list[Reach]) -> list[Break]:
    """Every line that breaks the cutter."""
    found = [
        Break(
            "import-not-allowed",
            module.name,
            site.target,
            site.file,
            site.line,
            site.names,
            site.named,
        )
        for module in app_map.modules
        if module.name != ROOT
        for site in module.sites
        # a rule names the one part that loads by name: its lines are not in the map
        if site.target not in declared.may_use(module.name)
        or (site.named and declared.loader_of(site.target))
    ]
    found += [
        Break(
            "private-reach" if reach.source else TEST_REACH,
            {ROOT: bones.ENTRY, None: "tests"}.get(reach.source, reach.source),
            reach.target,
            reach.file,
            reach.line,
            (reach.name,),
        )
        for reach in reaches
    ]
    return found


@dataclass(frozen=True)
class Settled:
    """The pointers of a project, and the lines that break the cutter."""

    pointers: list[Pointer]
    breaks: list[Break]

    @property
    def attached(self) -> list[Pointer]:
        """The pointers in a file of a part or of the entry point. One in a file in no part
        attaches nothing: it is listed with the code in no part, and that is all."""
        return [pointer for pointer in self.pointers if pointer.part is not None]

    def of(self, kind: str) -> list[Pointer]:
        return [pointer for pointer in self.attached if pointer.kind == kind]

    def entered(self) -> dict[str, set[str]]:
        """Use case -> the parts where a `seam: use` pointer says it enters the code."""
        found: dict[str, set[str]] = {}
        for pointer in self.of("use"):
            found.setdefault(pointer.name, set()).add(pointer.part)
        return found


# in the pointers file, what an entry about the members of a part accepts of one member:
# a name it breaks the cutter with, and that it writes what another part keeps
RECORDED = re.compile(r"misfit (\S+) (.+?): (\S+) by (\S+) \(")
WRITTEN = re.compile(r"writes (\S+) in (\S+) \(.*" + re.escape(NOT_OWNER) + "$")


def settle(root: Path, manifest, declared: bones.Bones, app_map: AppMap) -> Settled:
    """Read the pointers and find the lines that break the cutter. `manifest` is anything
    with `layout()`. An entry about the members of a part (`plugins/* -> core`) accepts of
    them what the pointers file recorded when it was agreed, and nothing more; one that is
    not agreed yet accepts what there is. An entry about the part itself comes first.
    A statement that writes a table something keeps is a `writes` pointer with no comment."""
    marks = read(root, app_map)
    said = {(p.name, p.file, p.line) for p in marks if p.kind == "writes"}
    marks += [
        Pointer("writes", table, file, line, bones.ENTRY if m.name == ROOT else m.name, seen=True)
        for m in app_map.modules
        for file, line, table in m.writes
        if table in declared.keepers and (table, file, line) not in said
    ]
    marks.sort(key=lambda p: (p.file, p.line, p.kind, p.name))
    found = breaks(app_map, declared, private_reaches(root, manifest))
    if not any(bones.WILD.search(entry.about) for entry in declared.misfit):
        return Settled(marks, found)
    agreed = (bones.held(gitops.show_agreed(root, bones.FILE)) or bones.Bones()).misfit
    lines = (gitops.show_agreed(root, FILE) or "").splitlines()
    recorded = {
        m.groups() for line in lines for m in (RECORDED.match(line), WRITTEN.match(line)) if m
    }

    def accepted(kind: str, wild: str, *records: tuple) -> bool:
        new = not any((entry.kind, entry.about) == (kind, wild) for entry in agreed)
        return declared.accepts(kind, wild) and (new or recorded.issuperset(records))

    for i, b in enumerate(found):
        for holder in () if declared.accepts(b.code, b.subject) else declared.holders(b.source):
            wild = f"{holder}/* -> {b.target}"
            if accepted(b.code, wild, *((b.code, wild, name, b.source) for name in b.names)):
                found[i] = replace(b, under=wild)
    for i, mark in enumerate(marks):
        own = declared.accepts(bones.SECOND_WRITER, f"{mark.name}: {mark.part}")
        for holder in () if own or mark.kind != "writes" else declared.holders(mark.part or ""):
            wild = f"{mark.name}: {holder}/*"
            if accepted(bones.SECOND_WRITER, wild, (mark.name, mark.part)):
                marks[i] = replace(mark, under=wild)
    return Settled(marks, found)


def second_writers(settled: Settled, declared: bones.Bones) -> list[Pointer]:
    """The `writes` pointers in a part that does not keep the data they name."""
    keepers = declared.keepers
    return [
        pointer
        for pointer in settled.of("writes")
        if pointer.name in keepers and keepers[pointer.name] != pointer.part
    ]


def possessive(name: str) -> str:
    """`store's`, `plugins'`."""
    return name + ("'" if name.endswith("s") else "'s")


def _where(sites: list) -> str:
    """`src/a.py:3, 9; src/b.py:1`."""
    by_file: dict[str, list[int]] = {}
    for site in sites:
        by_file.setdefault(site.file, []).append(site.line)
    return "; ".join(
        f"{file}:{', '.join(str(line) for line in sorted(set(lines)))}"
        for file, lines in by_file.items()
    )


def _pairs(settled: Settled, code: str) -> list[list[Break]]:
    """The lines of this code, those of one part about another together; and together
    those that an entry about the members of a part accepts."""
    pairs: dict[str, list[Break]] = {}
    for found in settled.breaks:
        if found.code == code:
            pairs.setdefault(found.subject, []).append(found)
    return list(pairs.values())


def import_findings(settled: Settled, declared: bones.Bones) -> list[Finding]:
    """A failure for each (part, part it may not use): what it does, and every line to fix
    or to accept."""
    findings = []
    for sites in _pairs(settled, "import-not-allowed"):
        source, target = sites[0].source, sites[0].target
        named = all(site.named for site in sites)
        loader = declared.loader_of(target) if named else ""
        does = f"loads {target} by name" if named else f"imports {target}"
        group = declared.group_of(source)
        whose = f"the rule of {group}" if group else f"{possessive(source)} uses"
        why = f"and {whose} does not name {target}"
        how = f"{source} {does}, {f'which only {loader} may' if loader else why}"
        findings.append(
            Finding(
                "import-not-allowed",
                "fail",
                f"{how} ({_where(sites)})",
                sites[0].file,
                sites[0].subject,
            )
        )
    return findings


def writer_findings(settled: Settled, declared: bones.Bones) -> list[Finding]:
    """A failure for each (kept data, part that writes it and does not keep it)."""
    pairs: dict[str, list[Pointer]] = {}
    for pointer in second_writers(settled, declared):
        subject = pointer.under or f"{pointer.name}: {pointer.part}"
        pairs.setdefault(subject, []).append(pointer)
    return [
        Finding(
            bones.SECOND_WRITER,
            "fail",
            f"{marks[0].part} writes {marks[0].name}, which {declared.keepers[marks[0].name]} "
            f"keeps ({_where(marks)})",
            marks[0].file,
            subject,
        )
        for subject, marks in pairs.items()
    ]


def unmarked_findings(app_map: AppMap, settled: Settled) -> list[Finding]:
    """A warning for each file of a part that plainly writes a file or a database and holds
    no `seam: writes` pointer: nothing says what it writes, or which part keeps that. A
    statement that writes a table something keeps says it by itself."""
    marked = {pointer.file for pointer in settled.of("writes") if not pointer.seen}
    kept = {(p.file, p.line, p.name) for p in settled.of("writes")}
    by_file: dict[tuple[str, str], list[int]] = {}
    for module in app_map.modules:
        for file, line, table in module.writes:
            if module.name != ROOT and file not in marked and (file, line, table) not in kept:
                by_file.setdefault((module.name, file), []).append(line)
    return [
        Finding(
            "write-not-kept",
            "warn",
            f"{part} writes a file or a database that no part keeps "
            f"({file}:{', '.join(map(str, dict.fromkeys(lines)))})",
            file,
            file,
        )
        for (part, file), lines in by_file.items()
    ]


MAX_NAMES = 5  # of the private names one part reaches for in another, those that are said


def reach_findings(settled: Settled) -> list[Finding]:
    """A warning for each (part, part whose private names it reaches into): how often, which
    names, where first. The entry point comes first, then the parts by name. Then one for
    each part the tests reach into, which is about that part: its tests need more than it
    offers."""
    found = []
    for code in ("private-reach", TEST_REACH):
        pairs = _pairs(settled, code)
        for sites in sorted(pairs, key=lambda p: (p[0].source != bones.ENTRY, p[0].subject)):
            source, target = sites[0].source, sites[0].target
            sites = sorted(sites, key=lambda r: (r.file, r.line, r.names))
            names = sorted({name for site in sites for name in site.names})
            listed = ", ".join(names[:MAX_NAMES] + (["…"] if len(names) > MAX_NAMES else []))
            who = "the entry point reaches" if source == bones.ENTRY else f"{source} reaches"
            if code == TEST_REACH:
                files = len({site.file for site in sites})
                who = "1 test file reaches" if files == 1 else f"{files} test files reach"
            times = f"{len(sites)} time{'' if len(sites) == 1 else 's'}"
            first = sites[0]
            found.append(
                Finding(
                    code,
                    "warn",
                    f"{who} into {possessive(target)} private names {times}: {listed} "
                    f"(first at {first.file}:{first.line})",
                    first.file,
                    target if code == TEST_REACH else sites[0].subject,
                )
            )
    return found


def unknown_findings(settled: Settled, declared: bones.Bones) -> list[Finding]:
    """A failure for each pointer in a part that names nothing declared."""
    findings = []
    for pointer in settled.attached:
        if pointer.kind == "use" and pointer.name not in declared.uses:
            problem = "names no use case"
        elif pointer.kind == "writes" and pointer.name not in declared.keepers:
            problem = "names nothing a part keeps"
        else:
            continue
        subject = f"{pointer.file}: {pointer.kind} {pointer.name}".rstrip()
        findings.append(
            Finding("pointer-unknown", "fail", f"{pointer.said} {problem}", pointer.file, subject)
        )
    return findings


def shape_text(settled: Settled, declared: bones.Bones) -> str:
    """The pointers as the shape file records them: those in a part, sorted, without line
    numbers. The same pointer on several lines is one line, which says how many. Then what
    the bones accept between two parts: a line for each name a part breaks them with
    (`Break.names`) in each file, so that more of it is more lines; under an entry about
    the members of a part, each line says which member (`RECORDED`)."""
    others = {id(pointer) for pointer in second_writers(settled, declared)}
    counts: dict[tuple[str, str], int] = {}  # (up to the file, after it) -> lines of code
    for pointer in settled.attached:
        key = (
            f"{pointer.kind} {pointer.name} in {pointer.part} ({pointer.file}",
            NOT_OWNER if id(pointer) in others else "",
        )
        counts[key] = counts.get(key, 0) + 1
    for found in settled.breaks:
        if declared.accepts(found.code, found.subject):
            for name in found.names:
                name += f" by {found.source}" if found.under else ""
                key = (f"misfit {found.code} {found.subject}: {name} ({found.file}", "")
                counts[key] = counts.get(key, 0) + 1
    lines = [
        f"{before}{f', {count} lines' if count > 1 else ''}){after}"
        for (before, after), count in counts.items()
    ]
    return "\n".join([HEADER, "", *sorted(lines), ""])
