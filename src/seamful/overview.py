"""The overview of a project, shared by `seamful map` and `seamful view`.

Built from the working tree, or from the tree committed at a ref.
"""

import tempfile
from pathlib import Path

from seamful import (
    bones,
    check,
    gitops,
    manifest,
    misfits,
    nextstep,
    nopart,
    pointers,
    shapediff,
    shapes,
    started,
    tighten,
    weight,
)
from seamful.appmap import ROOT, AppMap
from seamful.errors import SeamfulError
from seamful.extract import language_of, tests_importing
from seamful.project import SHAPES, Project, under


def build(project: Project, at: str | None = None) -> dict:
    """The overview. With `at`, of the tree at that ref: no findings and no next step there."""
    if at is None:
        tracked = gitops.tracked(project.root)
        data, app_map, changes = _build(project, project.root.name, tracked, live=True)
    else:
        if _bones_at(project.root, at) is None:
            raise SeamfulError(f"the bones at {at} are in an older language and cannot be shown")
        with tempfile.TemporaryDirectory(prefix="seamful-at-") as tmp:
            gitops.export(project.root, at, Path(tmp))
            tracked = gitops.tracked(project.root, at)
            data, app_map, _ = _build(Project(Path(tmp)), project.root.name, tracked, live=False)
        changes = None
    if changes is None:
        changes = gitops.agreed_changes(project.root, at or "HEAD")
    held = [_bones_at(project.root, sha) for sha, _, _ in changes]
    data["agreements"] = [
        {
            "label": label,
            "commit": sha,
            "files": sum(1 for path in paths if path == bones.FILE or under(path, SHAPES)),
            "parts_touched": len(check.touched(paths, app_map)),
            # what its bones held, None when they are in an older language: the entries of
            # what did not fit, and each part with whether it had a rule
            "misfits": then and [f"{m.kind}: {m.about}" for m in then.misfit],
            "parts": then and {p.name: p.each is not None for p in then.parts.values()},
        }
        for (sha, label, paths), then in zip(changes, held, strict=True)
    ]
    data["trend"] = trend(held)
    data["ref"] = at
    return data


def _name(found: manifest.Manifest, folder: str) -> str:
    """The app's name: the first instance parameter called `package`, else the folder's name."""
    return next((i.params["package"] for i in found.instances if "package" in i.params), folder)


def _build(
    project: Project, folder: str, tracked: list[str], live: bool
) -> tuple[dict, AppMap, check.Changes | None]:
    """The overview of the tree at the project's root, the map of its code, and the agreed
    changes when the checks have read them; `tracked` are the paths git tracks in it. Not
    `live`: an export of a ref, with no findings, next step or shape states."""
    found = manifest.load(project)
    declared = bones.load(project)
    layout = found.layout()
    error = None
    try:
        reading = shapes.read(project, found, declared)
    except SeamfulError as problem:
        # a tree that cannot be read as parts, such as two parts of one name: the overview
        # falls back to the bones alone
        error = str(problem)
        reading = shapes.Reading(found, declared, AppMap(()), pointers.Settled([], []), [])
    app_map, settled, declared = reading.app_map, reading.settled, reading.declared
    read = error is None
    checked = check.checks(project, reading, commands=False) if live and read else None
    findings = checked.findings if checked else []
    compared = {s.file: s for s in checked.shapes} if checked else {}
    # with no checks, the entries as the bones have them, and what the code shows of each
    apart = (
        checked.misfits if checked else misfits.written(declared, settled, app_map, project.root)
    )
    agreed_bones = checked.agreed_bones if checked else bones.agreed_text(project)

    def needs_yes() -> bool:
        return shapediff.describe(project, found, checked.shapes, agreed_bones, declared)[1]

    # the entry point, the declared parts in the order of the bones, then parts only in code
    names = [m.name for m in app_map.modules if m.name == ROOT]
    names += list(declared.code)
    names += sorted({m.name for m in app_map.modules} - set(names))
    starters = started.started(project.root, layout, app_map)
    sizes = part_sizes(project, layout, declared, app_map)
    tested = tests_importing(project.root, found) if read else {}
    imports = {bones.ENTRY if m.name == ROOT else m.name: m.imports for m in app_map.modules}
    serves = bones.serving(declared, imports, settled.entered())
    modules, undeclared_imports = [], []
    for module_name in names:
        code = app_map.module(module_name)
        spec = declared.parts.get(module_name)
        symbols = code.symbols if code else ()
        drift = None
        if read and code is not None and spec is None and module_name != ROOT:
            drift = "undeclared"
        elif read and code is None and not declared.label(module_name):
            drift = "missing"
        if module_name != ROOT and code:
            undeclared_imports += [
                {"from": module_name, "to": target}
                for target in code.imports
                if target not in declared.may_use(module_name)
            ]
        modules.append(
            {
                **_declared(project, declared, module_name, serves),
                "path": code.path if code else None,
                "entry_files": list(code.files) if code else [],
                "run": declared.run(module_name),
                "declared": spec is not None or module_name == ROOT,
                # a part that only shows its members together: it has no code of its own
                "label": code is None and declared.label(module_name),
                "exports": len(symbols),
                "functions": code.functions if code else 0,
                **sizes.get(module_name, NO_SIZE),
                "unwritten": len(code.unwritten) if code else 0,
                "started_by": starters.get(module_name, []),
                "tested_by": tested.get(module_name, []),
                "drift": drift,
                "imports": list(code.imports) if code else [],
                "symbols": [
                    {
                        "name": s.name,
                        "kind": s.kind,
                        "signature": s.signature,
                        "doc": s.doc,
                        "stub": s.stub,
                    }
                    for s in sorted(symbols, key=lambda s: s.name)
                ],
            }
        )

    root = app_map.module(ROOT)

    shape_rows = []
    shape_files = [shapes.path_of(shape) for _, shape in found.shapes()]
    if pointers.FILE in compared or (not live and (project.root / pointers.FILE).is_file()):
        shape_files.append(pointers.FILE)
    for path in shape_files:
        state = compared.get(path)
        at_ref = "current" if (project.root / path).is_file() else "not agreed yet"
        row = {"state": (state.state if state else None) if live else at_ref}
        shape_rows.append({"file": path, **row, "changes": state.changes() if state else []})

    uses = []
    for use in declared.uses.values():
        test = bones.use_test_path(layout, use)
        uses.append(
            {
                "name": use.name,
                "story": use.story,
                "trigger": use.trigger,
                "steps": list(use.steps),
                "stores": list(use.stores),
                "through": list(use.through),
                "later": use.later,
                "served_by": sorted(serves[use.name]),
                "enters": sorted(settled.entered().get(use.name, ())),
                "test": test,
                "test_exists": (project.root / test).is_file() if test else None,
            }
        )

    writers: dict[str, list[str]] = {}
    for pointer in pointers.second_writers(settled, declared):
        writers.setdefault(pointer.name, []).append(pointer.part)
    for entry in declared.misfit:
        named = bones.ends(entry.about, ":") if entry.kind == bones.SECOND_WRITER else None
        if named and named[1] in declared.outside:
            writers.setdefault(named[0], []).append(named[1])
    stale = [f for f in findings if f.code in (misfits.STALE, misfits.SMALLER)]
    said = dict.fromkeys(tighten.HEADINGS, [])
    if checked and bones.described(declared):
        said = tighten.blocks(declared, app_map.modules, checked.shapes)
        said["tighten"] = [{"text": [f.message], "parts": []} for f in stale] + said["tighten"]
    data = {
        **said,
        "project": _name(found, folder),
        "recipes": [instance.id for instance in found.instances],
        # what describes a name in the app's language, as the findings say it: `docstring`
        "described_by": getattr(language_of(found.layout()), "described_by", "description"),
        "modules": modules,
        "groups": groups(declared, [m["name"] for m in modules], settled),
        "outside": [_declared(project, declared, name, serves) for name in declared.outside],
        "entry_uses": list(root.imports) if root else [],
        "uses": uses,
        "data": [
            {
                "name": name,
                "owner": part,
                "stored_in": declared.parts[part].keeps[name],
                # the other parts that write it: their code says `seam: writes`, or a
                # misfit says it of an outside part
                "also_written_by": sorted(set(writers.get(name, []))),
            }
            for name, part in declared.keepers.items()
        ],
        "shapes": shape_rows,
        "ignored": _ignored(project, layout, declared, app_map) if live and read else [],
        "read_around": [
            {"file": r.file, "line": r.line, "part": r.part} for r in app_map.read_around
        ],
        "outside_code": nopart.groups(project.root, layout, declared, tracked) if read else [],
        "unread_source": nopart.unread(project.root, tracked, layout),
        "outside_pointers": [
            {"kind": p.kind, "name": p.name, "file": p.file, "line": p.line}
            for p in settled.pointers
            if p.part is None
        ],
        "undeclared_imports": undeclared_imports,
        "findings": check.as_data(findings),
        "misfits": misfits.as_data(apart),
        "fits": misfits.fitting(weight.counted(declared, app_map), apart),
        "agreed": _agreed_names(agreed_bones, declared) if live else None,
        "described": bones.described(declared),
        "next": nextstep.next_step(project, findings, len(apart), needs_yes) if checked else None,
        "weight": weight.weigh(project.root, found, declared, app_map).as_data() if read else None,
        "error": error,
    }
    return data, app_map, checked.changes if checked else None


def _holds(declared: bones.Bones, group: str, name: str) -> bool:
    """Whether a part is shown under another: as its member, or as a part directly in its
    folder."""
    return group in declared.holders(name) or name.rpartition("/")[0] == group


def groups(declared: bones.Bones, names: list[str], settled: pointers.Settled) -> list[dict]:
    """{name, uses, loaded_by, members, past} for each part that others are shown under.
    `uses` and `loaded_by` are its rule, None without one; `past` is, for each member that
    uses what neither the rule nor its entry allows, how many names it takes there."""
    taken: dict[str, set] = {}
    for found in settled.breaks:
        if found.code == bones.PAIRS[0]:
            taken.setdefault(found.source, set()).update((found.target, n) for n in found.names)
    found = []
    for group, spec in declared.parts.items():
        members = [name for name in names if name != group and _holds(declared, group, name)]
        rule = spec.each
        ruled = [m for m in members if rule and declared.group_of(m) == group]
        found.append(
            {
                "name": group,
                "uses": list(rule.uses) if rule else None,
                "loaded_by": rule.loaded_by if rule else None,
                "members": members,
                "past": {m: len(taken[m]) for m in ruled if m in taken},
            }
        )
    return [group for group in found if group["members"]]


def _declared(project: Project, declared: bones.Bones, name: str, serves: dict) -> dict:
    """What the bones say of a part, with code or outside the app; of the entry point and
    of a part only the code has, nothing."""
    spec = declared.parts.get(name)
    test = spec.test if spec else None
    return {
        "name": name,
        "purpose": spec.purpose if spec else None,
        "built_with": list(spec.built_with) if spec else [],
        "keeps": list(spec.keeps) if spec else [],
        "uses": declared.needs(name),
        "used_by": declared.users(name),
        # the use cases it serves: those that are built, since one for later is the plan
        "part_of": [
            u for u, parts in serves.items() if name in parts and not declared.uses[u].later
        ],
        "test": test,
        "test_exists": (project.root / test).is_file() if test else None,
    }


def _ignored(project: Project, layout, declared: bones.Bones, app_map: AppMap) -> list[dict]:
    """{part, files, lines} for each part that has source files git ignores."""
    found: dict[str, list[int]] = {}
    for path, lines in weight.ignored(project.root, layout, declared, app_map).items():
        found.setdefault(app_map.part_of(path) or ROOT, []).append(lines)
    return [{"part": p, "files": len(n), "lines": sum(n)} for p, n in sorted(found.items())]


def _agreed_names(text: str | None, now: bones.Bones) -> dict | None:
    """{parts, data, uses}: the names the agreed bones hold, from their text, with the
    parts of today that their rules hold for; None when nothing is agreed, or what was
    agreed can no longer be read."""
    agreed = bones.held(text) if text is not None else None
    if agreed is None:
        return None
    agreed = bones.complete(agreed, dict.fromkeys(now.parts, ""))
    return {"parts": list(agreed.parts), "data": list(agreed.keepers), "uses": list(agreed.uses)}


NO_SIZE = {"lines": 0, "share": 0, "files": 0, "largest_file": None}


def part_sizes(
    project: Project, layout: dict | None, declared: bones.Bones, app_map: AppMap
) -> dict[str, dict]:
    """Module name -> {lines, share, files, largest_file}. Lines as the app's weight counts
    them; the share is the whole-number percent of all parts' lines, None for the entry point,
    which has the files directly in the module root that are no part."""
    if not layout or not app_map.modules:
        return {}
    counted = weight.part_lines(project.root, layout, declared, app_map)
    files: dict[str, dict[str, int]] = {m.name: {} for m in app_map.modules}
    for path, lines in counted.items():
        folder = path.rpartition("/")[0]
        owner = app_map.part_of(path)
        if owner is None and ROOT in files and folder == layout["module_root"].rstrip("/"):
            owner = ROOT
        if owner is not None:
            files[owner][path] = lines
    total = sum(sum(own.values()) for name, own in files.items() if name != ROOT)
    sizes = {}
    for name, own in files.items():
        lines = sum(own.values())
        largest = max(own.items(), key=lambda item: (item[1], item[0]), default=None)
        sizes[name] = {
            "lines": lines,
            "share": None if name == ROOT else (200 * lines + total) // (2 * total) if total else 0,
            "files": len(own),
            "largest_file": {"path": largest[0], "lines": largest[1]} if largest else None,
        }
    return sizes


def trend(held: list[bones.Bones | None]) -> dict | None:
    """{misfits, parts, connections}, each as [at the first agree, at the last]: from the
    bones those two commits hold. None before the second agree, and when the bones of
    either cannot be read."""
    ends = [held[0], held[-1]] if len(held) > 1 else [None]
    if None in ends:
        return None
    return {
        "misfits": [len(declared.misfit) for declared in ends],
        "parts": [len(declared.code) for declared in ends],
        "connections": [weight.connections(declared) for declared in ends],
    }


def _bones_at(root: Path, ref: str) -> bones.Bones | None:
    """The bones a commit holds: empty when it has none, None when they cannot be read."""
    return bones.held(gitops.show(root, ref, bones.FILE))
