""".seamful/bones.toml, the bones of the app: its parts, what each may use and what it
keeps, the use cases, and what does not fit yet."""

import re
import tomllib
from dataclasses import MISSING, dataclass, field, fields, replace
from pathlib import PurePosixPath

import tomlkit

from seamful import gitops
from seamful.appmap import Finding
from seamful.errors import SeamfulError
from seamful.project import BONES, Project, part_path_problem

FILE = BONES
HEADER = """\
# The bones of this app. Changes only through `seamful agree`.
#
# [parts.orders]                  # a part; its name is where its code lives under the package
# purpose = "Order rules"         # what it is for, in a sentence
# uses = ["store", "stripe"]      # the parts its code may use
# keeps = { orders = "the SQLite file under the data folder" }   # the stored data it owns
# # also: built_with = ["SQLite"], test = "<its own test>", path = "<a folder outside the
# # package: such a part is run, not imported>"
#
# [parts.plugins]                 # a part that others belong to
# purpose = "Finds the plugins and loads one by name"
# members = ["menu"]              # parts that belong to it and live elsewhere
# each = { uses = ["api"], loaded_by = "plugins" }   # the rule for every member, which is
#                                 # each of those and everything directly under this part:
#                                 # what it may use, and the one part that loads it by name
#
# [parts.stripe]                  # a service outside the app: no code
# outside = true
# purpose = "Charges a card and reports the result"
#
# [uses.check-in]                 # one thing the app is for
# story = "I type what I'm starting and it records the time."
# steps = ["types: nyt fixing the login bug", "sees: the time"]
# stores = ["orders"]             # the kept data it changes
# # also: trigger = "<what starts it, when no person does>", test = "<path>", later = true
# # (planned, not built), through = ["<a part that serves it>"]
#
# [[misfit]]                      # what does not fit yet, and why it is lived with
# kind = "import-not-allowed"     # a finding's code as `seamful check` prints it, or twin
#                                 # (two parts do one job) or fused (one part does several)
# about = "orders -> web"         # as printed with the finding; `plugins/* -> web` is about
#                                 # the members of plugins
# why = "web still formats the total; moving it is planned"
#
# Two comments attach code to the bones: `# seam: use check-in` where a use case enters the
# code, and `# seam: writes orders` where kept data is written.
"""
# the computed findings a `[[misfit]]` entry can name. With `use-no-test`, a use case
# nothing tests yet says so, and no empty test is written for it
MISFIT_FINDINGS = (
    "cycle",
    "serves-no-use",
    "unused-dependency",
    "unused-part",
    "unused-export",
    "use-too-long",
    "stub-unfilled",
    "missing-description",
    "code-outside",
    "unreadable",
    "use-no-test",
    "write-not-kept",
    "test-reach",
    "entry-no-use",
)
# the findings that only ever warn: accepting one loosens nothing, so it needs no yes
WARNINGS = (
    "unused-dependency",
    "unused-part",
    "unused-export",
    "use-too-long",
    "missing-description",
    "serves-no-use",
    "write-not-kept",
    "test-reach",
    "entry-no-use",
)
# the findings about a use case: `about` is its name
ABOUT_A_USE = ("use-too-long", "use-no-test")
# the findings between two parts: `about` is `<from> -> <to>`, one entry for each pair
PAIRS = ("import-not-allowed", "private-reach")
# the two kinds the tool cannot compute, whose `about` names parts or paths: two of them
# doing the same job, one part doing several
DECLARED_MISFITS = ("twin", "fused")
# a part that writes stored data another part keeps: its `about` is `<data>: <part>`. For
# a part with code the finding is its `seam: writes` comment; for an outside part it is said
SECOND_WRITER = "second-writer"
IN_BONES = (*MISFIT_FINDINGS, *PAIRS, *DECLARED_MISFITS, SECOND_WRITER)


@dataclass(frozen=True)
class Each:
    """The rule of a part for every member: what each may use, and who loads them by name."""

    uses: tuple[str, ...] = ()
    loaded_by: str = ""  # the one part that may import the members by name


@dataclass(frozen=True)
class PartSpec:
    name: str  # where its code lives under the package: `cli`, `plugins/obsidian`
    purpose: str
    uses: tuple[str, ...] = ()  # the parts its code may use; for an outside part, those it calls
    keeps: dict[str, str] = field(default_factory=dict)  # stored data it owns -> where, in words
    outside: bool = False  # a service outside the app: no code
    # a file or folder from the project root, outside the package, that holds its code: such
    # a part is run, not imported; None: its code is where its name says
    path: str | None = None
    built_with: tuple[str, ...] = ()
    test: str | None = None  # its own test, when it names one
    members: tuple[str, ...] = ()  # parts that belong to this one and live elsewhere
    each: Each | None = None  # the rule for every member


@dataclass(frozen=True)
class UseSpec:
    name: str
    story: str
    steps: tuple[str, ...] = ()  # what the person does and sees
    trigger: str = ""  # what starts it, in words, when no person does
    stores: tuple[str, ...] = ()  # the kept data it changes
    test: str | None = None  # None: the default place under the layout's use_tests
    # planned and not built yet: it needs no test, what it names need not be declared, and
    # what only it reaches serves no use case
    later: bool = False
    # the parts of a planned use case; of a built one, parts that serve it besides those
    # the imports reach from where it enters the code
    through: tuple[str, ...] = ()


@dataclass(frozen=True)
class MisfitSpec:
    """What does not fit yet: a finding the app lives with, which then does not fail, or a
    `twin` or `fused` that only a person can see."""

    kind: str  # one of IN_BONES
    about: str  # the finding's subject, as printed with it; for twin and fused, the names
    why: str


@dataclass(frozen=True)
class Bones:
    parts: dict[str, PartSpec] = field(default_factory=dict)
    uses: dict[str, UseSpec] = field(default_factory=dict)
    misfit: tuple[MisfitSpec, ...] = ()

    @property
    def code(self) -> dict[str, PartSpec]:
        """The parts that have code."""
        return {name: part for name, part in self.parts.items() if not part.outside}

    @property
    def outside(self) -> dict[str, PartSpec]:
        """The services outside the app."""
        return {name: part for name, part in self.parts.items() if part.outside}

    @property
    def keepers(self) -> dict[str, str]:
        """Stored data -> the part that keeps it."""
        found: dict[str, str] = {}
        for part in self.parts.values():
            for name in part.keeps:
                found.setdefault(name, part.name)
        return found

    def holders(self, name: str) -> list[str]:
        """The parts this one is a member of: those that name it in `members`, and the
        part it lives directly under when that one has an `each` rule."""
        return [
            part.name
            for part in self.parts.values()
            if name in part.members or (part.each and name.rpartition("/")[0] == part.name)
        ]

    def run(self, name: str) -> bool:
        """Whether a part's code is outside the package, run and not imported: it has a
        `path`, or it is directly under a part that has one and a rule."""
        spec, holder = self.parts.get(name), self.parts.get(name.rpartition("/")[0])
        return bool(
            (spec and spec.path is not None) or (holder and holder.each and holder.path is not None)
        )

    def runs(self, name: str) -> list[str]:
        """What an outside part calls or runs: what its `uses` names, and the members of
        each part outside the package that it names."""
        said = self.parts[name].uses
        return [*said, *(m for m in self.parts if self.run(m) and self.group_of(m) in said)]

    def label(self, name: str) -> bool:
        """Whether a part may be only a label for its members: it names some and has no
        rule, so it needs no code of its own."""
        spec = self.parts.get(name)
        return bool(spec and spec.members and not spec.each)

    def group_of(self, name: str) -> str | None:
        """The part whose `each` rule holds for this one."""
        return next((h for h in self.holders(name) if self.parts[h].each), None)

    def loader_of(self, name: str) -> str:
        """The one part that may load this part by name: the `loaded_by` of its own rule
        or of the rule that holds for it; "" when no rule says."""
        spec = self.parts.get(name)
        group = name if spec and spec.each else self.group_of(name)
        return self.parts[group].each.loaded_by if group else ""

    def needs(self, name: str) -> list[str]:
        """What a part's code is said to use: what its `uses` names, and what the rule that
        holds for it gives every member."""
        spec, group = self.parts.get(name), self.group_of(name)
        rule = self.parts[group].each.uses if group else ()
        return list(dict.fromkeys((*(spec.uses if spec else ()), *rule)))

    def may_use(self, name: str) -> set[str]:
        """What a part's code may use: what it needs, and, for a part with a rule, its
        members."""
        spec = self.parts.get(name)
        ruled = spec is not None and spec.each is not None
        return {*self.needs(name), *(m for m in self.parts if ruled and name in self.holders(m))}

    def users(self, name: str) -> list[str]:
        """The parts that are said to use this one, and the outside parts that run the part
        outside the package it is a member of."""
        group = self.group_of(name) if self.run(name) else None
        return [
            part
            for part, spec in self.parts.items()
            if name in self.needs(part) or (group and spec.outside and group in spec.uses)
        ]

    def accepts(self, kind: str, about: str) -> bool:
        """Whether a `[[misfit]]` entry with a reason accepts this finding."""
        return any(e.why and (e.kind, e.about) == (kind, about) for e in self.misfit)


ENTRY = "entry"  # how the entry point is named where a part's name would stand
MAX_USE_STEPS = 8


def _error(message: str) -> SeamfulError:
    return SeamfulError(f"{FILE}: {message}")


def _entries(data: dict, section: str) -> dict[str, dict]:
    entries = data.get(section, {})
    if not isinstance(entries, dict):
        raise _error(f"{section} must be a table")
    for name, value in entries.items():
        if not isinstance(value, dict):
            raise _error(f"{section}.{name} must be a table")
    return entries


def _text(entry: dict, key: str, where: str, default: str | None = "") -> str | None:
    value = entry.get(key, default)
    if value is not default and not isinstance(value, str):
        raise _error(f"{where}.{key} must be a string")
    return value


def _names(entry: dict, key: str, where: str) -> tuple[str, ...]:
    value = entry.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise _error(f"{where}.{key} must be a list of strings")
    return tuple(value)


def _flag(entry: dict, key: str, where: str) -> bool:
    value = entry.get(key, False)
    if not isinstance(value, bool):
        raise _error(f"{where}.{key} must be true or false")
    return value


def _table(entry: dict, key: str, where: str) -> dict[str, str]:
    value = entry.get(key, {})
    if not isinstance(value, dict) or not all(isinstance(v, str) for v in value.values()):
        raise _error(f'{where}.{key} must be a table of strings: {{ name = "where it lives" }}')
    return dict(value)


def _each(entry: dict, key: str, where: str) -> Each | None:
    value = entry.get(key)
    if value is None:
        return None
    where = f"{where}.{key}"
    if not isinstance(value, dict) or not value or set(value) - {"uses", "loaded_by"}:
        raise _error(f"{where} must be a table with uses, loaded_by or both")
    return Each(_names(value, "uses", where), _text(value, "loaded_by", where))


# each section of the file, and what one of its entries is read as: the fields of that are
# the keys it may have
SECTIONS = {"parts": PartSpec, "uses": UseSpec}
# how a field of each type is read
_READ = {tuple[str, ...]: _names, bool: _flag, dict[str, str]: _table, Each | None: _each}


def _spec(spec: type, section: str, name: str, entry: dict):
    """One entry of a section, each field read as its type says: a list of strings, true
    or false, a table of strings, or a string, which is "" when it is left out and the
    field has no default."""
    where = f"{section}.{name}"
    values = []
    for key in fields(spec)[1:]:
        if key.type in _READ:
            values.append(_READ[key.type](entry, key.name, where))
        else:
            values.append(
                _text(entry, key.name, where, "" if key.default is MISSING else key.default)
            )
    return spec(name, *values)


def parse(text: str) -> Bones:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise _error(str(error)) from None
    for section in data:
        if section not in SECTIONS and section != MISFIT:
            raise _error(f"unknown section [{section}]; expected parts, uses or {MISFIT}")
    for section, spec in SECTIONS.items():
        allowed = {key.name for key in fields(spec)[1:]}
        for name, entry in _entries(data, section).items():
            for key in entry:
                if key not in allowed:
                    raise _error(f"{section}.{name}: unknown field `{key}`")
    found = {
        section: {
            name: _spec(spec, section, name, entry) for name, entry in data.get(section, {}).items()
        }
        for section, spec in SECTIONS.items()
    }
    return Bones(found["parts"], found["uses"], _misfits(data))


MISFIT = "misfit"
_MISFIT_KEYS = ("kind", "about", "why")


def _misfits(data: dict) -> tuple[MisfitSpec, ...]:
    entries = data.get(MISFIT, [])
    if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
        raise _error(f"{MISFIT} must be a list of tables: write each as [[{MISFIT}]]")
    found = []
    for number, entry in enumerate(entries, 1):
        where = f"{MISFIT} entry {number}"
        for key in entry:
            if key not in _MISFIT_KEYS:
                raise _error(f"{where}: unknown field `{key}`")
        found.append(MisfitSpec(*(_text(entry, key, where).strip() for key in _MISFIT_KEYS)))
    return tuple(found)


WILD = re.compile(r"(\S+)/\*")  # in an `about`, the members of a part: `plugins/*`


def ends(about: str, between: str = "->") -> tuple[str, str] | None:
    """The two names of an `about` written `<from> -> <to>`, or with `between` ":" written
    `<data>: <part>`; None when it is not two names."""
    names = [name.strip() for name in about.split(between)]
    return (names[0], names[1]) if len(names) == 2 and all(names) else None


def _misfit_problems(bones: Bones) -> list[str]:
    problems, seen = [], set()
    for number, entry in enumerate(bones.misfit, 1):
        if not entry.kind or not entry.about:
            problems.append(f"{MISFIT} entry {number} needs a kind and an about")
            continue
        where = f"misfit {entry.kind} ({entry.about})"
        if entry.kind not in IN_BONES:
            problems.append(f"{where}: {entry.kind} cannot be accepted in the bones")
        elif entry.kind in PAIRS and ends(entry.about) is None:
            problems.append(f"{where}: its about is `<from> -> <to>`, one entry for each pair")
        elif entry.kind == SECOND_WRITER and ends(entry.about, ":") is None:
            problems.append(f"{where}: its about is `<data>: <part>`")
        for group in WILD.findall(entry.about) if entry.kind in (*PAIRS, SECOND_WRITER) else ():
            if group not in bones.parts:
                problems.append(f"{where}: {group} is not a declared part")
        if not entry.why:
            problems.append(f"{where} has no why")
        if (entry.kind, entry.about) in seen:
            problems.append(f"{where} is listed twice")
        seen.add((entry.kind, entry.about))
    return problems


def load(project: Project) -> Bones:
    if not project.bones_path.is_file():
        return Bones()
    return parse(project.bones_path.read_text(encoding="utf-8"))


def held(text: str | None) -> Bones | None:
    """The bones a text holds: none for no text, and None when it cannot be read, as bones
    in an older language cannot."""
    try:
        return parse(text or "")
    except SeamfulError:
        return None


def complete(declared: Bones, docs: dict[str, str]) -> Bones:
    """The bones with every part a rule makes one. `docs` is, for each part in the code,
    the first line of its docstring: a part there that a rule holds for needs no entry, and
    one without a purpose takes that line as its purpose."""
    parts = dict(declared.parts)
    for name, doc in docs.items():
        if declared.group_of(name):
            spec = parts.get(name) or PartSpec(name, "")
            parts[name] = replace(spec, purpose=spec.purpose or doc)
    return replace(declared, parts=parts)


def described(bones: Bones) -> bool:
    """Whether any part is described: with none declared, or only drafted ones whose
    purposes are still empty, the bones are a list of what the code has and no shape yet."""
    return any(part.purpose.strip() for part in bones.parts.values())


def agreed_text(project: Project) -> str | None:
    """The bones as last agreed; None when they are not agreed yet."""
    return gitops.show_agreed(project.root, FILE)


def _path_problems(bones: Bones, module_root: str | None) -> list[str]:
    """Parts whose code is outside the package: each path can be one, no part with code
    may use such a part, and no two of them share files."""
    problems = []
    run = [part for part in bones.parts.values() if part.path is not None]
    for part in run:
        problem = part_path_problem(part.path, module_root)
        if problem:
            problems.append(f"part {part.name}: {problem}")
        if part.outside:
            problems.append(f"part {part.name} is outside the app; it cannot have a path")
    problems += [
        f"part {user}: uses names {name}, which is run, not imported"
        for name in bones.parts
        if bones.run(name)
        for user in bones.users(name)
        if user not in bones.outside
    ]
    for i, first in enumerate(run):
        for second in run[i + 1 :]:
            a, b = PurePosixPath(first.path).parts, PurePosixPath(second.path).parts
            shorter = min(len(a), len(b))
            if a[:shorter] == b[:shorter]:
                problems.append(
                    f"parts {first.name} and {second.name} have paths that overlap: "
                    f"{first.path}, {second.path}"
                )
    return problems


# what a problem with a part that is declared and not described yet is about, after its name
NO_PURPOSE = ": purpose"


class _About(str):
    """A problem with the bones that is about one thing: its words, and what it is about.
    Any other problem is about the bones file."""

    subject: str

    def __new__(cls, words: str, subject: str):
        problem = super().__new__(cls, words)
        problem.subject = subject
        return problem


def findings(
    bones: Bones,
    layout: dict | None = None,
    imports: dict[str, tuple[str, ...]] | None = None,
    entered: dict[str, set[str]] | None = None,
) -> list[Finding]:
    """What is wrong in the bones themselves. `layout` is the language recipe's, which says
    where the package is; `imports` is what each part imports in the code today, the entry
    point as `entry`; `entered` is, for each use case, the parts where a `seam: use`
    pointer says it enters the code."""
    problems, kept, bare = [], {}, []
    for part in bones.parts.values():
        where = f"part {part.name}"
        if not part.purpose and bones.group_of(part.name):
            bare.append(part.name)  # a member says what it is for in its docstring
        elif not part.purpose:
            problems.append(_About(f"{where} has no purpose", part.name + NO_PURPOSE))
        each = part.each or Each()
        named = (
            ("uses", part.uses),
            ("members", part.members),
            ("each", (*each.uses, each.loaded_by)),
        )
        problems += [
            f"{where}: {key} names {used}, which is not a declared part"
            for key, names in named
            for used in names
            if used and used not in bones.parts
        ]
        if part.each and part.outside:
            problems.append(f"{where} is outside the app; it cannot have an each rule")
        elif part.path is not None and each.loaded_by:
            problems.append(
                f"{where}: its members are run, not imported; its rule cannot have loaded_by"
            )
        if len([h for h in bones.holders(part.name) if bones.parts[h].each]) > 1:
            problems.append(f"{where} is a member of more than one part that has an each rule")
        for name in part.keeps:
            if name in kept:
                problems.append(f"data {name} is kept by both {kept[name]} and {part.name}")
            kept.setdefault(name, part.name)
    problems += _path_problems(bones, (layout or {}).get("module_root"))
    for use in bones.uses.values():
        where = f"use case {use.name}"
        problems += [] if use.story.strip() else [f"{where} has no story"]
        for names, known, what in (
            (use.stores, kept, "stores {}, which no part keeps"),
            (use.through, bones.parts, "through names {}, which is not a declared part"),
        ):
            problems += [
                f"{where}: {what.format(name)}"
                for name in names
                if name not in known and not use.later
            ]
    problems += _misfit_problems(bones)
    found = [
        Finding("bones-invalid", "fail", str(problem), FILE, getattr(problem, "subject", FILE))
        for problem in problems
    ]
    found += [
        Finding(
            "missing-description",
            "warn",
            f"{name}: no {_described_by(layout)} says what it is for",
            subject=name,
        )
        for name in bare
    ]
    return found + _use_warnings(bones, imports or {}, entered or {})


def inside(name: str, holder: str) -> bool:
    """Whether the part `name` lives inside the folder of the part `holder`."""
    return name.startswith(holder + "/")


def serving(
    bones: Bones, imports: dict[str, tuple[str, ...]], entered: dict[str, set[str]]
) -> dict[str, set[str]]:
    """Use case -> the parts that serve it: those named in its `through` and those where
    it enters the code, and from each of them what can be reached through the imports that
    exist. A part reaches the parts it loads by name, as a rule says, an outside part it may
    use, and an outside part what it calls or runs; an
    outside part that calls a part that serves it serves it too, and so does a part that
    holds one."""
    found = {}
    for use in bones.uses.values():
        reached = {*use.through, *entered.get(use.name, ())}
        following = list(reached)
        while following:
            name = following.pop()
            spec = bones.parts.get(name)
            if spec is None or not spec.outside:
                said = [used for used in (spec.uses if spec else ()) if used in bones.outside]
            else:
                said = bones.runs(name)
            loads = [part for part in bones.parts if bones.loader_of(part) == name]
            new = [u for u in (*imports.get(name, ()), *said, *loads) if u not in reached]
            reached.update(new)
            following += new
        callers = {name for name, part in bones.outside.items() if reached.intersection(part.uses)}
        holders = {name for name in bones.parts if any(inside(part, name) for part in reached)}
        found[use.name] = (reached | callers | holders) - {ENTRY}
    return found


def _use_warnings(
    bones: Bones, imports: dict[str, tuple[str, ...]], entered: dict[str, set[str]]
) -> list[Finding]:
    """The warnings about the use cases, those for later apart: they are the plan, and
    what only they reach serves none. The entry point is no part: what only it imports
    serves none."""
    findings = []
    built = [use for use in bones.uses.values() if not use.later]
    for use in built:
        if not use.steps and not use.trigger.strip():
            findings.append(
                Finding(
                    "use-half-described",
                    "warn",
                    f"use case {use.name} has neither steps nor a trigger",
                    FILE,
                    use.name,
                )
            )
        if len(use.steps) > MAX_USE_STEPS:
            findings.append(
                Finding(
                    "use-too-long",
                    "warn",
                    f"use case {use.name} has {len(use.steps)} steps; "
                    f"more than {MAX_USE_STEPS} is a sign it is several",
                    FILE,
                    use.name,
                )
            )
    if not built:
        return findings
    serves = serving(bones, imports, entered)
    reached = {name for use in built for name in serves[use.name]}
    stored = {name for use in built for name in use.stores}
    findings += [
        Finding(
            "serves-no-use",
            "warn",
            f"part {name} serves no use case: none enters the code in it or reaches it "
            "through the imports, and none names it in through",
            FILE,
            name,
        )
        for name in bones.parts
        if name not in reached and not (bones.label(name) and name not in imports)
    ]
    findings += [
        Finding(
            "serves-no-use", "warn", f"data {name} is stored by no use case", FILE, f"data {name}"
        )
        for name in bones.keepers
        if name not in stored
    ]
    return findings


def use_test_path(layout: dict | None, use: UseSpec) -> str | None:
    """Where a use case's test lives: its `test`, else where the layout's language puts it
    under `use_tests` (`<use_tests>/test_<name, - as _>.py` in Python); None when neither
    says."""
    from seamful.extract import language_of  # the extractor reads the bones

    if use.test:
        return use.test
    language = language_of(layout)
    if not language or not layout.get("use_tests"):
        return None
    return language.use_test(layout["use_tests"], use.name)


def _described_by(layout: dict | None) -> str:
    """What describes a name in the layout's language: a docstring in Python."""
    from seamful.extract import language_of  # the extractor reads the bones

    language = language_of(layout)
    return language.described_by if language else "description"


def with_own_test(bones: Bones) -> list[PartSpec]:
    """The parts that name a test of their own."""
    return [part for part in bones.parts.values() if part.test]


def draft(project: Project, suggest: dict) -> bool:
    """Add each suggested part not declared yet, as a recipe suggests them or as the code
    has them; True if the file changed.

    An existing entry is never changed, and comments and order survive.
    """
    path = project.bones_path
    before = path.read_text(encoding="utf-8") if path.is_file() else None
    try:
        doc = tomlkit.parse(before if before is not None else HEADER)
    except tomlkit.exceptions.ParseError as error:
        raise _error(str(error)) from None
    for name, suggested in suggest.get("parts", {}).items():
        if "parts" not in doc:
            doc.add(tomlkit.nl())
            doc["parts"] = tomlkit.table(is_super_table=True)
        if name in doc["parts"]:
            continue
        entry = tomlkit.table()
        for key, value in suggested.items():
            entry[key] = value
        doc["parts"][name] = entry
    after = tomlkit.dumps(doc)
    if after == before:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(after.encode())
    return True
