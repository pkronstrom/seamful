"""`seamful map [name]`: the parts and the next step; a part close up; the path of a use
case; who owns what the app remembers."""

import statistics
from pathlib import Path

from seamful import bones, check, drafts, manifest, mapview, misfits, overview, pointers, weight
from seamful.appmap import ROOT, Finding
from seamful.cli import emit
from seamful.errors import SeamfulError
from seamful.extract import extract
from seamful.project import find_project
from seamful.tighten import HEADINGS, blocks_text


def configure(parser, name) -> None:
    parser.add_argument("name", nargs="?", help="a part, or a file in one, for the part's card")
    parser.add_argument(
        "--use",
        nargs="?",
        const="",
        metavar="NAME",
        help="follow a use case through the parts; without a name, every use case",
    )
    parser.add_argument(
        "--draft",
        action="store_true",
        help="with --use NAME: draft its block for the bones by following calls from its "
        "`seam: use` pointer",
    )
    parser.add_argument(
        "--entries",
        action="store_true",
        help="the functions where something outside starts the app",
    )
    parser.add_argument(
        "--data", action="store_true", help="who owns what the app remembers, and where it is"
    )
    parser.add_argument(
        "--imports",
        action="store_true",
        help="who imports whom today, by part: what uses is written from",
    )


# of a part, what `map --json` leaves to its card
ON_THE_CARD = ("part_of", "files", "tested_by", "symbols")
# of the overview, what `map` prints
PRINTED = ("project", "recipes", "outside", "uses", "ignored", "read_around", "outside_code")
PRINTED += ("unread_source",)
PRINTED += ("outside_pointers", "findings", "misfits", "fits", "groups", "agreements", "trend")
PRINTED += (*HEADINGS, "next", "weight")


def _map_data(data: dict) -> dict:
    """The part of the overview that `map` prints."""
    modules = [{k: v for k, v in m.items() if k not in ON_THE_CARD} for m in data["modules"]]
    shapes = [{"file": s["file"], "state": s["state"]} for s in data["shapes"]]
    return {key: data[key] for key in PRINTED} | {"modules": modules, "shapes": shapes}


SPREAD = 10  # how many agreed changes back the parts each touched are summed up


def _overview_text(data: dict) -> str:
    lines = ["Parts", *mapview.parts_table(data), *mapview.ignored(data)]
    lines += mapview.read_around(data)
    lines += [] if data["described"] else mapview.who_imports_whom(data)
    lines += mapview.outside_code(data)
    lines.append("Shapes")
    lines += mapview.table([[s["file"], s["state"]] for s in data["shapes"]]) or ["  (none)"]
    lines.append("Findings (lint, format and tests not run; seamful check runs them)")
    fails = [f for f in data["findings"] if f["severity"] == "fail"]
    warns = [f for f in data["findings"] if f["severity"] == "warn"]
    pending = [f for f in data["findings"] if f["severity"] == "pending"]
    lines.append(f"  {len(fails)} fail, {len(warns)} warn, {len(pending)} pending")
    lines += [f"  - {line}" for line in _listed(fails, described=data["described"])]
    lines += _fit(data) + blocks_text(data)
    touched = [a["parts_touched"] for a in data["agreements"]][-SPREAD:]
    if len(touched) > 1:
        lines.append(
            f"Parts touched by the last {len(touched)} agreed changes: "
            f"{statistics.median(touched):g} at the median, {max(touched)} at the most"
        )
    worth = worth_a_look(data)
    if worth:
        lines.append("Worth a look")
        lines += [f"  - {item}" for item in worth]
    lines.append(f"Next ({data['next']['tier']})")
    lines.append(f"  {data['next']['step']}")
    now = weight.Weight(**data["weight"])
    in_code = any(m["path"] for m in data["modules"] if m["name"] != ROOT)
    lines.append(weight.now_line(now, none_agreed=in_code and now.parts == 0))
    return "\n".join(lines)


def _fit(data: dict) -> list[str]:
    """How many things do not fit the cutter yet, against the first agree, and how many
    parts fit, or with none how many things fail; the misfits; then the parts and
    connections that moved since the first agree. Nothing before any part is described."""
    if not data["described"]:
        return []
    fits, trend, count = data["fits"], data["trend"] or {}, len(data["misfits"])
    parts = "part fits" if fits["of"] == 1 else "parts fit"
    first = trend["misfits"][0] if trend else None
    if count:
        at = "" if first is None else f" ({first} at the first agree)"
        fit = f"{fits['parts']} of {fits['of']} {parts} the cutter."
        lines = [f"Does not fit yet: {count}{at}. {fit}", *misfits.rows(data["misfits"])]
    elif failing := sum(f["severity"] == "fail" for f in data["findings"]):
        verb = "thing fails" if failing == 1 else "things fail"
        lines = [f"{failing} {verb}; nothing is accepted as not fitting."]
    else:
        word = "misfit" if first == 1 else "misfits"
        at = f" ({first} {word} at the first agree)" if first else ""
        lines = [f"Everything fits the cutter: {fits['of']} {parts.split()[0]}{at}."]
    moved = [
        f"{key} {was} → {now}"
        for key, (was, now) in trend.items()
        if key != "misfits" and was != now
    ]
    if moved:
        lines.append(f"Since the first agree: {', '.join(moved)}")
    return lines


def _listed(findings: list[dict], where: bool = True, described: bool = True) -> list[str]:
    """Findings of the overview as `check` lists them, each on one line; without `where`,
    without the file each is in."""
    found = [Finding(**{**f, "path": f["path"] if where else None}) for f in findings]
    return check.listed(found, whole=False, described=described)


# the warnings that are one line when there are several: code -> how that line counts them
COUNTED = {
    "test-reach": "tests reach into the private names of {} parts",
    "missing-description": "{} with no {described_by}",
}


def worth_a_look(data: dict) -> list[str]:
    """Every warning but a misfit that is stale or smaller, which is said with what can be
    tightened; those of `COUNTED` on one line for each kind when there are several, and an
    agreed change that touched more parts than any before it."""
    moved = (misfits.STALE, misfits.SMALLER)
    warns = [f for f in data["findings"] if f["severity"] == "warn" and f["code"] not in moved]
    several = {code: [f for f in warns if f["code"] == code] for code in COUNTED}
    several = {code: found for code, found in several.items() if len(found) > 1}
    items = _listed([f for f in warns if f["code"] not in several], where=False)
    for code, found in several.items():
        parts = ", ".join(dict.fromkeys(f["subject"].split(":")[0] for f in found))
        said = COUNTED[code].format(len(found), described_by=data.get("described_by", ""))
        items.append(f"{code}: {said}, in {parts}; `seamful check` lists each")
    touched = [a["parts_touched"] for a in data["agreements"]]
    if len(touched) > 1 and touched[-1] > max(touched[:-1]):
        items.append(
            f"The last agreed change touched {touched[-1]} parts, more than any before it."
        )
    return items


def _part_named(project, data: dict, name: str) -> str:
    """The part or outside service to show for what was typed: its name, or the path of a
    file or folder in a part, from where the command runs or from the project root: the
    first of the two that is in a part. When neither is, what is said is about the one that
    exists."""
    known = {m["name"] for m in data["modules"]} | {o["name"] for o in data["outside"]}
    here = Path.cwd() / name
    if name in known or not ("/" in name or here.exists()):
        return name
    problems = [(True, SeamfulError(f"{name} is outside the project"))]
    for start in (here, project.root / name):
        try:
            path = start.resolve().relative_to(project.root.resolve()).as_posix()
            return mapview.part_at(data, path)
        except ValueError:
            continue
        except SeamfulError as problem:
            problems.insert(-1, (not start.exists(), problem))
    raise min(problems, key=lambda found: found[0])[1]


def _from_code(project, args) -> tuple[dict, str]:
    """What the tool follows from the code: the entries; the block of one use case, which
    needs its `seam: use` pointer and need not be in the bones yet; or the path of each
    use case that has a pointer, for showing."""
    found = manifest.load(project)
    app_map = extract(project.root, found)
    declared = bones.complete(bones.load(project), {m.name: m.doc for m in app_map.modules})
    marks = [mark for mark in pointers.read(project.root, app_map) if mark.part is not None]
    if args.entries:
        return mapview.entries_view(drafts.entries(project.root, found, marks))
    follow = drafts.follower(project.root, found)
    if follow is None and args.draft:
        raise SeamfulError(f"--draft: {drafts.not_followed(found)}")
    if not args.draft:
        entered = {mark.name for mark in marks if mark.kind == "use"} if follow else set()
        paths = {name: drafts.draft(follow, marks, name) for name in sorted(entered)}
        shown, text = mapview.use_view(_overview(project), args.use, paths, _sharing(marks))
        if follow is None:
            shown["followed"] = False
            text += f"\nThe path shown is what the bones say: {drafts.not_followed(found)}."
        return shown, text
    drafted = drafts.draft(follow, marks, args.use)
    use = declared.uses.get(args.use) or bones.UseSpec(args.use, "")
    # what serves it as far as the imports say, were it to store what the draft finds
    imports = {bones.ENTRY if m.name == ROOT else m.name: m.imports for m in app_map.modules}
    entered = {
        use.name: {mark.part for mark in marks if (mark.kind, mark.name) == ("use", use.name)}
    }
    reached = bones.serving(bones.Bones(declared.parts, {use.name: use}), imports, entered)
    keepers = [declared.keepers.get(name) for name in (*use.stores, *drafted.stores)]
    through = [*use.through, *(k for k in keepers if k and k not in reached[use.name])]
    said = {"name": use.name}
    if use.name in declared.uses:
        said |= {"story": use.story, "steps": list(use.steps), "trigger": use.trigger}
        said["stores"] = list(use.stores)
    return mapview.draft_view(said, drafted, list(dict.fromkeys(through)))


def _sharing(marks: list) -> dict[str, list[str]]:
    """Use case -> the others whose `seam: use` pointer is on a function, or a line outside
    one, where one of its own is."""

    def at(mark) -> tuple:
        return (mark.file, mark.inside[-1] if mark.inside else mark.line)

    uses = [mark for mark in marks if mark.kind == "use"]
    found: dict[str, set[str]] = {}
    for mark in uses:
        found.setdefault(mark.name, set()).update(
            other.name for other in uses if at(other) == at(mark) and other.name != mark.name
        )
    return {name: sorted(others) for name, others in found.items() if others}


def _overview(project) -> dict:
    data = overview.build(project)
    if data["error"]:
        raise SeamfulError(data["error"])
    return data


def run(args) -> int:
    project = find_project()
    chosen = [args.name is not None, args.use is not None, args.data, args.imports, args.entries]
    if sum(chosen) > 1:
        raise SeamfulError(
            "map shows one thing at a time: a name, --use, --data, --imports or --entries"
        )
    if args.draft and not args.use:
        raise SeamfulError("--draft goes with --use <name>")
    if args.entries or args.use is not None:
        emit(args, *_from_code(project, args))
        return 0
    data = _overview(project)
    if args.data:
        shown, text = mapview.data_view(data)
    elif args.imports:
        shown, text = mapview.imports_view(data)
    elif args.name is not None:
        shown, text = mapview.card(data, _part_named(project, data, args.name))
    else:
        shown, text = _map_data(data), _overview_text(data)
    emit(args, shown, text)
    return 0
