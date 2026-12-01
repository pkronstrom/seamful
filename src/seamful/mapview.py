"""What `seamful map` prints, drawn from the overview: the table of parts, a part's card,
the path of a use case, and who owns what the app remembers.

Plain words for a person who is not a software engineer; the same overview always gives
the same text.
"""

import json

from seamful import bones, misfits, nopart, shapes
from seamful.appmap import ROOT, ROOT_FILES
from seamful.errors import SeamfulError
from seamful.project import under

PURPOSE_LENGTH = 60  # "what it is for", and where data lives, are cut at this in a table
SHARE = 10  # a part with this percent of the app's lines or more has its share beside them
GAP = "   "
STORES = "▤"
NOTHING = "—"
ENTRY_POINT = "the entry point"
OUTSIDE = "outside the app"  # where a service outside the app is
NAMED = 3  # a folder of code in no part, or of unread source, names this many files or fewer
LABEL = 14  # the width of a card's labels
OFFER_LENGTH = 72  # a card cuts what a part offers down to this; `--json` has it whole
IMPORTS = "imports it"  # on a card, what a test file that imports the part is the test of
RUN = "RUN, NOT IMPORTED"  # on the card of a part outside the package, where OFFERS would be


def cut(text: str | None, length: int = PURPOSE_LENGTH) -> str:
    """A purpose as a table shows it: its first sentence, at most `length`
    characters, starting in lower case unless it starts with a name: a word with another
    capital in it, such as SQLite or TodoService, or the first of a list of names, such as
    `Typer, Rich and Click`."""
    text = " ".join((text or "").split())
    end = text.find(". ")
    if end != -1:
        text = text[:end]
    text = text.rstrip(".")
    if len(text) > length:
        text = text[: length - 1].rstrip() + "…"
    first, _, rest = text.partition(" ")
    a_name = any(c.isupper() for c in first[1:]) or (first.endswith(",") and rest[:1].isupper())
    if len(text) > 1 and text[0].isupper() and not a_name:
        text = text[0].lower() + text[1:]
    return text


def _built_with(labels: list[str]) -> str:
    return ", ".join(labels) or "plain code"


def _cell(text: str, length: int) -> str:
    """A table cell, cut to `length` characters when it is longer."""
    return text if len(text) <= length else text[: length - 1].rstrip() + "…"


def _parts(data: dict) -> list[dict]:
    """The parts with code, or that are to have some: not the entry point, nor a label."""
    return [m for m in data["modules"] if m["name"] != ROOT and not m["label"]]


def _state(module: dict) -> str:
    if module.get("drift") == "undeclared":
        return "(not agreed)"
    if module.get("drift") == "missing":
        return "(no code yet)"
    if module.get("unwritten"):
        return f"({module['unwritten']} not written)"
    return ""


def _widths(rows: list[list[str]]) -> list[int]:
    return [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]


def _line(row: list[str], widths: list[int]) -> str:
    return GAP.join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()


def table(rows: list[list[str]]) -> list[str]:
    """Rows as indented lines, their columns aligned."""
    widths = _widths(rows) if rows else []
    return ["  " + _line(row, widths) for row in rows]


def _share(lines: int, parts: dict[str, dict]) -> int:
    total = sum(part.get("lines", 0) for part in parts.values())
    return (200 * lines + total) // (2 * total) if total else 0


def _marks(parts: dict[str, dict], groups: list[dict]) -> dict[str, list[str]]:
    """What a row says after its size: of a member that uses what its rule does not allow,
    how many names it takes there; of a part with code that a rule names, how many names it
    offers and how many members use it."""
    marks: dict[str, list[str]] = {}
    for group in groups:
        count = len(group["members"])
        for name, past in group["past"].items():
            marks.setdefault(name, []).append(f"✗ {past} past the rule")
        for name in group["uses"] or ():
            if parts.get(name, {}).get("path"):
                users = sum(name in parts[m].get("imports", ()) for m in group["members"])
                said = f"offers {parts[name]['exports']} names, used by {users} of {count} members"
                marks.setdefault(name, []).append(f"{said} of {group['name']}")
    return marks


HEADER = ["  part", "what it is for", "lines", "", ""]


def part_rows(
    parts: dict[str, dict], groups: list[dict], under: dict[str, list[str]] | None = None
) -> list[str]:
    """The parts as rows: the part, what it is for, and its lines, with its share of the
    app when that is a tenth or more. Those in no group come first; then each group under
    a heading (how many parts, their lines and share, how many keep its rule, and the rule
    in words), its members indented. A label is a heading only. With `under`, only the
    parts it names, each with those lines below its row, and `+` before one that is `new`."""
    marks = _marks(parts, groups)
    held = {name for group in groups for name in group["members"]}
    shown = [name for name in parts if under is None or name in under]

    def row(name: str, group: str = "") -> tuple[str, list[str]]:
        part = parts[name]
        lines = part.get("lines")
        start = ("+ " if part.get("new") else "  ") + ("  " if group else "")
        return name, [
            start + name.removeprefix(f"{group}/"),
            " ".join(t for t in (cut(part["purpose"]), _state(part)) if t),
            f"{lines:,}" if lines else "",
            f"{part['share']}%" if lines and part["share"] >= SHARE else "",
            "; ".join(marks.get(name, []) + ([OUTSIDE] if part.get("outside") else [])),
        ]

    rows = [row(name) for name in shown if name not in held and not parts[name].get("label")]
    for group in groups:
        members = [name for name in group["members"] if name in shown]
        lines = sum(parts[m].get("lines", 0) for m in group["members"])
        count = len(group["members"])
        said = [f"{group['name']}/*", f"{count} {'part' if count == 1 else 'parts'}"]
        said.append(f"{lines:,} lines")
        said.append(f"{_share(lines, parts)}% of the app")
        if group["uses"] is not None:
            said.append(f"{count - len(group['past'])} of {count} keep the rule")
        rows += [("", "  " + GAP.join(said))] if members else []
        rows += [("", f"    {_rule(group)}")] if members and _rule(group) else []
        rows += [row(name, group["name"]) for name in members]
    if under is None:
        rows.insert(0, ("", HEADER))
    widths = _widths([cells for _, cells in rows if isinstance(cells, list)] or [HEADER])
    text = []
    for name, cells in rows:
        if isinstance(cells, list):
            cells = _line([*cells[:2], cells[2].rjust(widths[2]), *cells[3:]], widths)
        text += [cells, *(f"      {line}" for line in (under or {}).get(name, []))]
    return text


def _rule(group: dict, before: str = "") -> str:
    """A group's rule in words, after `before`; nothing for a group with none."""
    if group["uses"] is None:
        return ""
    loads = f"; loaded by: {group['loaded_by']}" if group["loaded_by"] else ""
    return f"{before}each may use: {', '.join(group['uses']) or 'nothing'}{loads}"


def where_it_fits(found: list[dict], parts: dict[str, dict], groups: list[dict]) -> list[str]:
    """`Where it fits`: each part a change adds, or lets use more (`shapediff.where`), as
    its row of the Parts table under the heading of its group, then what it uses and who
    uses it, with `+` before what is new. What a rule gives a member is in the heading."""
    under = {}
    for item in found:
        rules = [
            g["uses"] for g in groups if item["part"] in g["members"] and g["uses"] is not None
        ]
        uses = [name for name in item["uses"] if not any(name in rule for rule in rules)]
        said = ["what the rule gives"] if rules else []
        said += [("+ " if name in item["new_uses"] else "") + name for name in uses]
        users = [("+ " if u in item["new_used_by"] else "") + u for u in item["used_by"]]
        under[item["part"]] = [
            f"uses: {', '.join(said) or 'nothing'}",
            f"used by: {', '.join(users) or 'nothing'}",
        ]
    rows = part_rows(parts, groups, under)  # none for a label, which is a heading only
    return ["Where it fits", *rows] if rows else []


def parts_table(data: dict) -> list[str]:
    """The Parts table, the services outside the app among the parts in no group."""
    parts = {part["name"]: part for part in data["modules"] if part["name"] != ROOT}
    parts |= {part["name"]: part | {"outside": True} for part in data["outside"]}
    return part_rows(parts, data["groups"]) if parts else ["  nothing yet"]


def ignored(data: dict) -> list[str]:
    """A line for each part that has source files git ignores."""
    return [
        f"  Git ignores {nopart.files_text(i['files'])} of "
        f"{ENTRY_POINT if i['part'] == ROOT else i['part']} ({nopart.lines_text(i['lines'])}): "
        "read here, and not in what was agreed."
        for i in data["ignored"]
    ]


def read_around(data: dict) -> list[str]:
    """A line for each file read around a parse error inside a body: what is inside the
    broken expression may be missed."""
    return [
        f"  Read around a parse error: {r['file']} line {r['line']} "
        f"({ENTRY_POINT if r['part'] == ROOT else r['part']})."
        for r in data["read_around"]
    ]


def who_imports_whom(data: dict) -> list[str]:
    """`Who imports whom`: a line for each part that imports another or names it in a
    string, the parts in the order of the bones and then by name; nothing when none does."""
    rows = [(m["name"], m["imports"]) for m in _parts(data) if m["imports"]]
    if not rows:
        return []
    width = max(len(name) for name, _ in rows)
    return ["Who imports whom"] + [
        f"  {name.ljust(width)}{GAP}→ {', '.join(imports)}" for name, imports in rows
    ]


def imports_view(data: dict) -> tuple[dict, str]:
    """Who imports whom today, by part: what `uses` is written from."""
    shown = {"imports": {m["name"]: m["imports"] for m in _parts(data)}}
    return shown, "\n".join(who_imports_whom(data) or ["No part imports another."])


def outside_code(data: dict) -> list[str]:
    """`Code in no part`: a row for each top-level folder that holds some, and a line for
    each `seam:` pointer in a file in no part; nothing when there is neither. Then `Other
    source the tool does not read`, by folder. A folder with `NAMED` files or fewer names
    them."""
    lines = _folders("Code in no part", data["outside_code"])
    stray = [
        f"  seam: {p['kind']} {p['name']} at {p['file']}:{p['line']} is in a file in no part"
        for p in data["outside_pointers"]
    ]
    lines = (lines or (["Code in no part"] if stray else [])) + stray
    return lines + _folders("Other source the tool does not read", data["unread_source"])


def _folders(title: str, groups: list[dict]) -> list[str]:
    if not groups:
        return []
    rows = [
        [
            g["folder"],
            nopart.files_text(g["files"]),
            nopart.lines_text(g["lines"]),
            ", ".join(g["paths"]) if g["files"] <= NAMED else "",
        ]
        for g in groups
    ]
    name = max(len(row[0]) for row in rows)
    counts = [_count_width([row[i] for row in rows]) for i in (1, 2)]
    return [title] + [
        "  "
        + GAP.join(
            [row[0].ljust(name), _count(row[1], counts[0]), _count(row[2], counts[1]), row[3]]
        ).rstrip()
        for row in rows
    ]


def _count_width(cells: list[str]) -> tuple[int, int]:
    """The widest number and the widest word of cells such as `1,200 lines`."""
    pairs = [cell.split(" ", 1) for cell in cells]
    return max(len(number) for number, _ in pairs), max(len(word) for _, word in pairs)


def _count(cell: str, widths: tuple[int, int]) -> str:
    """`13 files` with its number right-aligned and its word left-aligned in a column."""
    number, word = cell.split(" ", 1)
    return f"{number.rjust(widths[0])} {word.ljust(widths[1])}"


# ---------- names as people read them ----------


def _outside(data: dict, name: str) -> dict | None:
    return next((o for o in data["outside"] if o["name"] == name), None)


def _named(data: dict, name: str) -> str:
    """A part's name as people read it: the entry point in words, an outside one marked."""
    if name == bones.ENTRY:
        return ENTRY_POINT
    return f"{name} (outside)" if _outside(data, name) else name


def _built(data: dict) -> list[dict]:
    """The use cases that are the shape: all but those planned for later."""
    return [use for use in data["uses"] if not use.get("later")]


# ---------- a part's card ----------


def _card_lines(heading: str, purpose: str, facts: list[tuple[str, list[str]]]) -> str:
    lines = [heading, purpose, ""]
    for label, values in facts:
        if label == RUN:
            lines.append(f"  {RUN}")
            continue
        if not any(values):
            continue
        lines.append(f"  {label.ljust(LABEL)}{values[0]}".rstrip())
        lines += [f"  {' ' * LABEL}{value}".rstrip() for value in values[1:]]
    return "\n".join(lines)


def _offers(module: dict) -> list[dict]:
    return [
        {
            "line": shapes.interface_line(symbol["kind"], symbol["name"], symbol["signature"]),
            "description": symbol["doc"],
            "stub": symbol["stub"],
        }
        for symbol in module["symbols"]
    ]


def _offers_text(offers: list[dict]) -> list[str]:
    if not offers:
        return ["nothing yet"]
    shown = [_cell(o["line"], OFFER_LENGTH) for o in offers]
    width = max(len(line) for line in shown)
    lines = []
    for offer, line in zip(offers, shown, strict=True):
        about = " ".join(
            t for t in (offer["description"], "(not written yet)" if offer["stub"] else "") if t
        )
        lines.append(f"{line.ljust(width)}    {about}".rstrip())
    return lines


def _keeps_text(entry: dict) -> str:
    said = [entry["stored_in"]] if entry["stored_in"] else []
    if entry["also_written_by"]:
        said.append(f"also written by {', '.join(entry['also_written_by'])}")
    return f"{entry['name']}: {'; '.join(said)}".rstrip(": ")


def card(data: dict, name: str) -> tuple[dict, str]:
    """The card of one part, with code or outside the app: what it is, as data and as text."""
    module = next((m for m in data["modules"] + data["outside"] if m["name"] == name), None)
    if module is None or name == ROOT:
        raise SeamfulError(f"no part named '{name}'")
    groups = {group["name"]: group for group in data["groups"]}
    held = [group for group in groups.values() if name in group["members"]]
    belongs = [
        ("MEMBER OF", [f"{g['name']}{_rule(g, ': ')}" for g in held]),
        ("MEMBERS", [", ".join(groups[name]["members"])] if name in groups else []),
        ("THEIR RULE", [_rule(groups[name])] if name in groups else []),
    ]
    outside = "path" not in module
    users = [user for user in module["used_by"] if not _outside(data, user)]
    users += [ENTRY_POINT] if name in data["entry_uses"] else []
    users += [_named(data, user) for user in module["used_by"] if _outside(data, user)]
    users += module.get("started_by", [])
    keeps = [d for d in data["data"] if d["owner"] == name]
    tests = _tests(data, module)
    listed = {test["path"] for test in tests}
    tests += [
        {"path": path, "of": IMPORTS, "exists": True}
        for path in module.get("tested_by", [])
        if path not in listed
    ]
    shown = {
        "name": name,
        "outside": outside,
        "purpose": module["purpose"],
        "built_with": module["built_with"],
        "needs": module["uses"],
        "keeps": keeps,
        "used_by": module["used_by"],
        "part_of": module["part_of"],
        "test": module["test"],
        "test_exists": module["test_exists"],
        "tests": tests,
        "does_not_fit": misfits.of_part(data["misfits"], name),
        "label": bool(module.get("label")),
        "member_of": [group["name"] for group in held],
        "members": groups[name]["members"] if name in groups else [],
    }
    facts = [("BUILT WITH", [_built_with(module["built_with"])])]
    if module.get("label"):
        facts = [("A LABEL", ["it has no code of its own, and shows its members together"])]
    elif outside:
        run = {m["name"] for m in data["modules"] if m["run"]}
        calls = [", ".join(used for used in module["uses"] if used not in run)]
        runs = [", ".join(used for used in module["uses"] if used in run)]
        facts += [("WHERE", [OUTSIDE]), ("CALLS", calls), ("RUNS", runs)]
    else:
        offers = _offers(module)
        code = ("path", "run", "lines", "share", "largest_file", "drift", "started_by")
        shown |= {key: module[key] for key in code}
        shown |= {"offers": offers, "entry_point_uses_it": name in data["entry_uses"]}
        where = module["path"] or "no code yet"
        if module["run"] and not module["path"]:
            where = "nothing at its path yet"
        facts += [
            ("WHERE", [where]),
            ("SIZE", [_size(module)] if module["path"] else []),
            (RUN, [""]) if module["run"] else ("OFFERS", _offers_text(offers)),
            ("NEEDS", [", ".join(_named(data, used) for used in module["uses"])]),
        ]
    facts += [
        *belongs,
        ("KEEPS", [_keeps_text(entry) for entry in keeps]),
        ("USED BY", [", ".join(users)] if users else []),
        ("PART OF", [", ".join(module["part_of"])]),
        ("DOES NOT FIT", [_misfit_text(m, name) for m in shown["does_not_fit"]]),
        ("TESTS", _tests_text(tests)),
    ]
    return shown, _card_lines(name, module["purpose"] or "(not agreed)", facts)


def _misfit_text(misfit: dict, part: str) -> str:
    """A misfit on a part's card: what it is, in the part's words, and why it is lived
    with."""
    return misfits.text_for(misfit, part) + (f" — {misfit['why']}" if misfit["why"] else "")


def part_at(data: dict, path: str) -> str:
    """The name of the part that holds the file or folder at `path` (posix, from the project
    root)."""
    entry = next((m for m in data["modules"] if m["name"] == ROOT and m["path"]), None)
    homes = [m for m in _parts(data) if m["path"]]
    inside = [m for m in homes if under(path, m["path"]) or path in m["entry_files"]]
    if inside:
        return max(inside, key=lambda m: len(m["path"]))["name"]
    at_root = entry and path.rpartition("/")[0] == entry["path"] and path.endswith(ROOT_FILES)
    if entry and (at_root or path == entry["path"] or path in entry["entry_files"]):
        raise SeamfulError(f"{path} is the entry point, which is no part")
    raise SeamfulError(f"{path} is in no part")


def _tests(data: dict, module: dict) -> list[dict]:
    """The tests to run before changing a part: its own, when it names one, and that of
    each use case it serves."""
    own = module["test"]
    tests = [{"path": own, "of": None, "exists": bool(module["test_exists"])}] if own else []
    for use in _built(data):
        if use["name"] in module["part_of"] and use["test"]:
            tests.append({"path": use["test"], "of": use["name"], "exists": use["test_exists"]})
    return tests


def _tests_text(tests: list[dict]) -> list[str]:
    """Each test file once, with what it is the test of: `tests/test_cli.py (add, list)`,
    `tests/test_store.py (imports it)`."""
    of: dict[str, list[str]] = {}
    for test in tests:
        of.setdefault(test["path"], []).append(test["of"] or "its own")
    missing = {test["path"] for test in tests if not test["exists"]}
    return [
        f"{path} ({', '.join(names)}{', missing' if path in missing else ''})"
        for path, names in of.items()
    ]


def _size(module: dict) -> str:
    """`1,808 lines, 54% of the app`, and the largest file of a part with several."""
    lines = module["lines"]
    text = f"{lines:,} {'line' if lines == 1 else 'lines'}, {module['share']}% of the app"
    largest = module["largest_file"]
    if module["files"] > 1 and largest:
        text += f"; largest file {largest['path']} ({largest['lines']:,})"
    return text


# ---------- use cases ----------


def _hops(data: dict, use: dict, path) -> list[dict]:
    """The hops of the path the tool can follow from the code (a `drafts.Draft`, None when
    the use case has no pointer), each with the data its target keeps that the use case
    stores."""
    return [
        {
            "from": source,
            "to": target,
            "stores": [
                d["name"]
                for d in data["data"]
                if d["owner"] == target and d["name"] in use["stores"]
            ],
        }
        for source, target in (path.hops if path else ())
    ]


def _path(hops: list[dict], through: list[str] = ()) -> str:
    """The hops joined with arrows: `entry → web → orders, orders → store`; of a use case
    with no path in the code, the parts it names."""
    if not hops:
        return f"through {', '.join(through)}" if through else "(no path yet)"
    path = last = hops[0]["from"]
    for hop in hops:
        path += (f", {hop['from']}" if hop["from"] != last else "") + f" → {hop['to']}"
        last = hop["to"]
    return path


def _not_agreed(data: dict, use: dict, hops: list[dict]) -> dict[str, list[str]]:
    """The parts and data a use case needs that the agreed bones do not hold yet, nothing
    while nothing is agreed; and of one planned for later, also what is not declared yet."""
    agreed = data["agreed"]
    ends = [end for hop in hops for end in (hop["from"], hop["to"])] + use["through"]
    ends = [end for end in dict.fromkeys(ends) if end != bones.ENTRY]
    known = {entry["name"] for entry in data["modules"] + data["outside"]}
    stored = {entry["name"] for entry in data["data"]}
    found: dict[str, list[str]] = {"parts": [], "data": []}
    if agreed is not None:
        found["parts"] = [n for n in ends if n in known and n not in agreed["parts"]]
        found["data"] = [n for n in use["stores"] if n in stored and n not in agreed["data"]]
    if use.get("later"):
        found["parts"] += [n for n in ends if n not in known]
        found["data"] += [n for n in use["stores"] if n not in stored]
    return found


def use_view(
    data: dict, name: str | None, paths: dict, sharing: dict | None = None
) -> tuple[dict, str]:
    """One use case followed through the parts, and the other use cases its function
    carries; without a name, every use case in brief:
    its path and how many hops that is, and for one that is not agreed yet what it needs
    that is not agreed either. Those planned for later come last, marked, and are counted
    apart. `paths` is, for each use case with a `seam: use` pointer, the path the tool can
    follow from there; `sharing`, the use cases whose pointer is where one of its own is."""
    if not name:
        uses = []
        for use in sorted(data["uses"], key=lambda use: bool(use.get("later"))):
            hops = _hops(data, use, paths.get(use["name"]))
            uses.append({**use, "hops": hops, "not_agreed": _not_agreed(data, use, hops)})
        if not uses:
            return {"uses": []}, "No use cases yet."
        width = max(len(use["name"]) for use in uses)
        under = f"{' ' * width}   "
        lines = []
        for use in uses:
            count = len(use["hops"])
            hops = f" ({count} {'hop' if count == 1 else 'hops'})" if count else ""
            mark = "later: " if use.get("later") else ""
            lines.append(f"{use['name'].ljust(width)}   {mark}{use['story']}")
            lines.append(f"{under}{_path(use['hops'], use['through'])}{hops}")
            missing = [
                f"{key} {', '.join(use['not_agreed'][key])}"
                for key in ("parts", "data")
                if use["not_agreed"][key]
            ]
            if missing:
                lines.append(f"{under}not agreed yet: {'; '.join(missing)}")
        later = sum(1 for use in uses if use.get("later"))
        if later:
            built = len(uses) - later
            lines.append(f"{built} use {'case' if built == 1 else 'cases'}, {later} later")
        return {"uses": uses}, "\n".join(lines)
    use = next((u for u in data["uses"] if u["name"] == name), None)
    if use is None:
        raise SeamfulError(f"no use case named '{name}'")
    hops = _hops(data, use, paths.get(name))
    starts = use["trigger"].strip()
    label = len("starts when") + 2 if starts else 10
    lines = [name.replace("-", " ").upper() + (", later" if use.get("later") else ""), use["story"]]
    if starts:
        lines += ["", f"  {'starts when'.ljust(label)}{starts}"]
    if use["steps"]:
        lines.append("")
        lines += [
            f"  {('you' if i == 0 else '').ljust(label)}{step}"
            for i, step in enumerate(use["steps"])
        ]
    rows = [(f"{_named(data, h['from'])} → {_named(data, h['to'])}", h["stores"]) for h in hops]
    width = max((len(row) for row, _ in rows), default=0)
    lines += [""] if rows or use["through"] or use["stores"] else []
    for i, (row, stores) in enumerate(rows):
        row = f"{row.ljust(width)}   {STORES} {', '.join(stores)}" if stores else row
        lines.append(f"  {('inside' if i == 0 else '').ljust(label)}{row}")
    if use["through"]:
        lines.append(f"  {'through'.ljust(label)}{', '.join(use['through'])}")
    shown = {store for _, stores in rows for store in stores}
    apart = [store for store in use["stores"] if store not in shown]
    if apart:
        lines.append(f"  {'stores'.ljust(label)}{STORES} {', '.join(apart)}")
    shares = (sharing or {}).get(name, [])
    if shares:
        lines.append(
            f"  {'shares'.ljust(label)}the function where it enters with {', '.join(shares)}"
        )
    return {**use, "hops": hops, "shares": shares}, "\n".join(lines)


def entries_view(entries: list[dict]) -> tuple[dict, str]:
    """Where something outside starts the app: for each function its part, where it is,
    how it is started, and the `seam: use` pointers it carries, or a dash when it has no use
    case (`no_use`)."""
    if not entries:
        return {"entries": []}, "Nothing outside starts the app, as far as the code says."
    rows = [
        [
            ENTRY_POINT if e["part"] == bones.ENTRY else e["part"],
            e["name"],
            f"{e['file']}:{e['line']}",
            e["how"],
            f"seam: use {', '.join(e['uses'])}" if e["uses"] else NOTHING if e["no_use"] else "",
        ]
        for e in entries
    ]
    return {"entries": entries}, "\n".join(["Where something outside starts the app", *table(rows)])


WORDS = ("story", "steps", "trigger")  # the fields of a use case that only a person writes


def draft_view(use: dict, draft, through: list[str]) -> tuple[dict, str]:
    """The drafted block of a use case to paste: its words as the bones have them, or `…`
    where they go, what it stores as the bones and the draft say, and `through` when there
    is something to name there: the parts the bones name already, and the keeper of
    anything it stores that the imports do not reach. Then the path the draft followed,
    how what it stores differs from the bones, and what the draft could not follow. `use`
    is its name, and its fields in the bones when they hold it."""
    declared = "story" in use
    stores = list(dict.fromkeys(draft.stores))
    said = use.get("stores", [])
    added = [name for name in stores if name not in said]
    missing = [name for name in said if name not in stores]
    first = draft.entries[0]
    more = f" and {len(draft.entries) - 1} more" if len(draft.entries) > 1 else ""
    hops = [{"from": source, "to": target} for source, target in draft.hops]
    words = {"story": "…"} | ({} if use.get("trigger") else {"steps": ["…"]})
    words |= {key: use[key] for key in WORDS if use.get(key)}
    both = list(dict.fromkeys([*said, *stores]))  # what the bones say is kept: a draft misses
    said_so = {**words, "stores": both} | ({"through": through} if through else {})
    block = [f"[uses.{use['name']}]"]
    block += [f"{key} = {json.dumps(value, ensure_ascii=False)}" for key, value in said_so.items()]
    lines = [
        f"{use['name'].replace('-', ' ').upper()}, drafted from {first['name']} "
        f"({first['file']}:{first['line']}){more}",
        *(f"  {line}" for line in block),
        "",
        f"The path it follows: {_path(hops)}",
    ]
    if not declared:
        lines.append(f"Not in the bones yet: paste this into {bones.FILE} and write the words.")
    elif added or missing:
        width = max(len(name) for name in added + missing)
        lines.append("Differs from what the bones say it stores")
        lines += [
            f"  + {name.ljust(width)}   the draft finds it, the bones do not say it"
            for name in added
        ]
        lines += [
            f"  - {name.ljust(width)}   the bones say it, the draft does not find it"
            for name in missing
        ]
    else:
        lines.append("It stores what the bones say.")
    count = draft.not_followed
    calls = (
        "1 call through an object or a name built at run time was"
        if count == 1
        else f"{count} calls through objects or names built at run time were"
    )
    lines.append(f"A draft: {calls} not followed.")
    shown = {
        "use": use["name"],
        "declared": declared,
        "entries": draft.entries,
        "hops": hops,
        "block": block,
        "stores": stores,
        "through": through,
        "differs": {"added": added, "missing": missing},
        "not_followed": count,
    }
    return shown, "\n".join(lines)


# ---------- what the app remembers ----------


def data_view(data: dict) -> tuple[dict, str]:
    """Who owns what the app remembers and where it is; a long where is cut, and whole on
    the owner's card."""
    entries = sorted(data["data"], key=lambda d: d["name"])
    changed_by = {
        entry["name"]: [use["name"] for use in _built(data) if entry["name"] in use["stores"]]
        for entry in entries
    }
    shown = {"data": entries, "changed_by": changed_by}
    lines = ["What the app remembers"]
    if not entries:
        return shown, "\n".join([*lines, "  nothing yet"])
    header = ["what", "owned by", "where"]
    rows = [[e["name"], _named(data, e["owner"]), e["stored_in"] or NOTHING] for e in entries]
    rows = [[*row[:2], _cell(row[2], PURPOSE_LENGTH)] for row in rows]
    widths = _widths([header, *rows])
    under = " " * (2 + widths[0] + len(GAP))
    lines.append("  " + _line(header, widths))
    for entry, row in zip(entries, rows, strict=True):
        lines.append("  " + _line(row, widths))
        if entry["also_written_by"]:
            lines.append(f"{under}also written by: {', '.join(entry['also_written_by'])}")
    changes = [f"{', '.join(uses) or 'nothing yet'} → {name}" for name, uses in changed_by.items()]
    lines += ["", f"  changed by  {';  '.join(changes)}"]
    return shown, "\n".join(lines)
