"""What one run can say beyond the checks, from what it has read: what the bones allow
and the code does not need, which sets of sibling parts could have a rule, what is seen of
them that no rule holds, and what a seam between a set and the rest would have to offer."""

from collections import Counter
from dataclasses import replace

from seamful import bones, pointers, shapediff
from seamful.appmap import ROOT, Module

# a set of sibling parts is looked at from this many on, and a seam is missing when its
# members take names from this many other parts
MIN_PARTS = 4
SHARE = (4, 5)  # of a set, the share that must keep a rule, or offer a name, to be said
SEAM_PARTS = 6  # of the parts a set takes names from, those listed: the most used
HEADINGS = {
    "tighten": "Can be tightened, no yes needed",
    "rules": "Could be a rule",
    "seen": "Seen, not something the bones can hold",
    "missing_seams": "Missing seam",
}


def _enough(count: int) -> int:
    return -(-SHARE[0] * count // SHARE[1])


def _fewer(states: list) -> list[dict]:
    """An entry between two parts, or about the members of a part, that happens for fewer
    members or names than the pointers file recorded when it was agreed."""
    state = next((s for s in states if s.file == pointers.FILE), None)
    found = []
    for text in (state.agreed, state.produced) if state else ("", ""):
        found.append({})
        for match in filter(None, map(shapediff.MISFIT.match, (text or "").splitlines())):
            name, _, member = match[3].partition(" by ")
            found[-1].setdefault((match[1], match[2]), set()).add((member, name))
    items = []
    for (kind, about), before in found[0].items():
        left = found[1].get((kind, about), set()) & before
        which = 0 if {member for member, _ in before - left} - {m for m, _ in left} else 1
        was, gone = {r[which] for r in before}, {r[which] for r in before - left}
        gone -= {r[which] for r in left}
        if left and gone:  # with nothing left the entry is stale, and that is said
            still = f"{len(was - gone)} of {len(was)} {('members', 'names')[which]} still"
            does = "does" if len(was - gone) == 1 else "do"
            said = f"{about} no longer happens for {', '.join(sorted(gone))}: {still} {does}"
            parts = sorted({m for m, _ in before if m}) or [about.partition(" ")[0]]
            items.append({"text": [said], "parts": parts})
    return items


def can_tighten(declared: bones.Bones, code: dict[str, Module], states: list) -> list[dict]:
    """What could be taken out of the bones today without changing what the code may do,
    each as {text, parts}. `code` is every part that has code, and the entry point;
    `states` every shape file against what was agreed. A use of an outside part cannot be
    checked. A use no import needs stands when the entry point imports both parts: it may
    hand one to the other. A test is not the part's code: what only it imports is not needed.
    A part with stubs left is still being written: its uses are the plan, not slack."""
    wired = set(code[ROOT].imports) if ROOT in code else set()
    found = []
    for name, spec in declared.parts.items():
        if name not in code or code[name].unwritten:
            continue
        group = declared.group_of(name)
        given = [u for u in spec.uses if group and u in declared.parts[group].each.uses]
        idle = [
            used
            for used in spec.uses
            if used in code and used not in code[name].imports and not {name, used} <= wired
        ]
        said = {u: f"{name} may use {u} and does not: take it out of its uses" for u in idle}
        by_rule = f"by the rule of {group}: take it out of its uses"
        said |= {u: f"{name} may use {u} {by_rule}" for u in given}
        bare = replace(spec, uses=()) == bones.PartSpec(name, code[name].doc)
        if group and bare and 0 < len(spec.uses) == len(said):
            said = {"": f"{name} keeps the rule of {group}: its entry adds nothing, remove it"}
        members = [m for m in code if declared.group_of(m) == name]
        found += [{"text": [text], "parts": [name]} for text in said.values()]
        found += [
            {
                "text": [f"the rule of {name} lets members use {used} and none does"],
                "parts": [name, *members],
            }
            for used in (spec.each.uses if spec.each and members else ())
            if used in code and not any(used in code[m].imports for m in members)
        ]
    return found + _fewer(states)


def _under(name: str, lines: list[str]) -> list[str]:
    """Lines about a set of parts: its name before the first, the others in line with it."""
    start = f"{name}/*   "
    return [start + lines[0], *(" " * len(start) + line for line in lines[1:])]


def _rule(holder: str, members: list[str], declared: bones.Bones, code: dict, loaders) -> dict:
    """The tightest rule enough of a set keep: the fewest parts that hold what the bones
    allow them and their code uses. None when it would take no allowed use out of the bones."""
    needs = {m: set(code[m].imports) & set(declared.needs(m)) for m in members}
    kept = list(members)
    while len(kept) > _enough(len(members)):
        without = {m: len(set().union(*(needs[k] for k in kept if k != m))) for m in kept}
        drop = min(kept, key=without.get)
        if without[drop] == len(set().union(*(needs[k] for k in kept))):
            break
        kept.remove(drop)
    uses = set().union(*(needs[k] for k in kept))
    more = {m: sorted(needs[m] - uses) for m in members if needs[m] - uses}
    removes = sum(len(uses & set(declared.parts[m].uses)) for m in members) - len(uses)
    if removes <= 0:
        return None
    keep = f"{len(members) - len(more)} of {len(members)} keep it"
    lines = [f"may use only: {', '.join(sorted(uses)) or 'nothing'}   {keep}"]
    lines += [f"not: {m} (also uses {', '.join(extra)})" for m, extra in more.items()]
    lines.append(f"would remove: {removes} allowed use{'' if removes == 1 else 's'}")
    near = {m: sorted(set(code[m].imports).intersection(members)) for m in members}
    if len(members) - sum(map(bool, near.values())) >= _enough(len(members)):
        lone = len(members) - sum(map(bool, near.values()))
        lines.append(f"use no sibling: {lone} of {len(members)}")
        lines += [f"not: {m} (uses {', '.join(used)})" for m, used in near.items() if used]
    loader = loaders[0] if len(loaders) == 1 else None
    lines += [f"loaded by name only by: {loader}"] if loader else []
    found = {"set": f"{holder}/*", "uses": sorted(uses), "not": more, "removes": removes}
    return found | {"loaded_by": loader, "text": _under(holder, lines)}


def _seen(holder: str, members: list[str], code: dict, loaders: list[str]) -> dict | None:
    """What the members of a set have in common that no rule holds: the names enough of
    them offer, and the parts that are their only users."""
    offers = {m: {s.name for s in code[m].symbols if "." not in s.name} for m in members}
    counts = Counter(name for names in offers.values() for name in names)
    shared = sorted(n for n, count in counts.items() if count >= _enough(len(members)))
    lack = [m for m in members if not offers[m].issuperset(shared)]
    users = [n for n, m in code.items() if n not in members and set(m.imports) & set(members)]
    users = list(dict.fromkeys(bones.ENTRY if n == ROOT else n for n in (*users, *loaders)))
    lines = []
    if shared:
        said = f"{len(members) - len(lack)} of {len(members)} offer: {', '.join(shared)}"
        lines.append(said + (f"   (not: {', '.join(lack)})" if lack else ""))
    lines += [f"are used only by: {', '.join(users)}"] if users else []
    found = {"set": f"{holder}/*", "offer": shared, "used_by": users}
    return found | {"text": _under(holder, lines)} if lines else None


def _seam(holder: str, members: list[str], declared: bones.Bones, code: dict) -> dict | None:
    """What one part between a set and the rest would have to offer: the names the members
    take from each other part, the most used first. None when they take from few parts."""
    taken: dict[str, dict[str, set[str]]] = {}  # part -> name -> the members that take it
    for member in members:
        for site in code[member].sites:
            for name in () if site.named or site.target in members else site.names:
                taken.setdefault(site.target, {}).setdefault(name, set()).add(member)
    if len(taken) < MIN_PARTS:
        return None
    by = {part: len(set().union(*names.values())) for part, names in taken.items()}
    rows = sorted(taken, key=lambda part: (-by[part], -len(taken[part]), part))
    count = sum(len(names) for names in taken.values())
    lines = [f"the {len(members)} members take {count} names from {len(taken)} parts"]
    width = max(len(part) for part in rows[:SEAM_PARTS])
    for part in rows[:SEAM_PARTS]:
        names = sorted(taken[part], key=lambda name: (-len(taken[part][name]), name))
        lines.append(f"{part.ljust(width)}   taken by {by[part]}: {', '.join(names)}")
    if len(rows) > SEAM_PARTS:
        lines.append(f"and {len(rows) - SEAM_PARTS} more parts")
    rule = declared.parts[holder].each if holder in declared.parts else None
    for part in (u for u in (rule.uses if rule else ()) if u in code):
        offered = {s.name for s in code[part].symbols if "." not in s.name}
        these = offered.intersection(n for other in taken if other != part for n in taken[other])
        if these:
            lines.append(f"{part} offers {len(offered)} names today, {len(these)} of these")
    targets = [{"part": p, "names": sorted(taken[p]), "members": by[p]} for p in rows]
    return {"set": f"{holder}/*", "names": count, "targets": targets, "text": _under(holder, lines)}


def blocks(declared: bones.Bones, modules, states: list) -> dict:
    """{tighten, rules, seen, seams}: each a list of what there is to say, with its lines
    as `text`. A set is the parts directly under one part or folder, with the members that
    part names; the package itself is none, since no part could hold its rule."""
    code = {module.name: module for module in modules}
    sets: dict[str, list[str]] = {}
    for name in code:
        if "/" in name:
            sets.setdefault(name.rpartition("/")[0], []).append(name)
    for name, spec in declared.parts.items():
        sets.setdefault(name, []).extend(m for m in spec.members if m in code)
    found = {key: [] for key in HEADINGS} | {"tighten": can_tighten(declared, code, states)}
    for holder, members in sets.items():
        members = list(dict.fromkeys(members))
        if len(members) < MIN_PARTS:
            continue
        ruled = holder in declared.parts and declared.parts[holder].each
        loaders = [
            name
            for name, module in code.items()
            if (name == holder and module.loads)
            or name == declared.loader_of(members[0])
            or any(s.named and s.target in (holder, *members) for s in module.sites)
        ]
        found["rules"] += [] if ruled else [_rule(holder, members, declared, code, loaders)]
        found["seen"].append(_seen(holder, members, code, loaders))
        found["missing_seams"].append(_seam(holder, members, declared, code))
    return {key: [item for item in items if item] for key, items in found.items()}


def blocks_text(found: dict) -> list[str]:
    """The blocks as lines, each under its heading and only when it has something to say."""
    lines = []
    for key, heading in HEADINGS.items():
        said = [f"  {line}" for item in found.get(key) or () for line in item["text"]]
        lines += [heading, *said] if said else []
    return lines
