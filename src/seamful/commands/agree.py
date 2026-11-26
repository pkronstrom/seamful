"""`seamful agree <label>`: accept the current shape as one commit."""

from seamful import (
    bones,
    check,
    gitops,
    manifest,
    mapview,
    misfits,
    overview,
    shapediff,
    shapes,
    tighten,
    weight,
)
from seamful.appmap import ROOT, Finding
from seamful.cli import emit
from seamful.errors import SeamfulError
from seamful.extract import language_of, tree_of
from seamful.project import find_project


def configure(parser, name) -> None:
    parser.description = (
        "Accept the current shape. Checks it, writes the shape files, and commits every "
        "changed and new file under the project folder, and nothing outside it, as one "
        "`agree: <label>` commit."
    )
    parser.add_argument("label", nargs="?", help="what this change to the shape is, in a few words")
    parser.add_argument(
        "--dry-run", action="store_true", help="say what agreeing would change; write nothing"
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="with --dry-run: every change on its own line, however many there are, and "
        "both signatures of a function whose signature changed",
    )


def _missing(declared: bones.Bones, code: set[str]) -> list[str]:
    """The declared parts with no code, which agree creates a file for: those of the
    package, never one whose code is at a `path` outside it, nor a label for its members."""
    return [
        name
        for name, spec in declared.code.items()
        if name not in code and not spec.path and not declared.label(name)
    ]


def _findings(
    project, reading: shapes.Reading, required: list[Finding], creating: set[str]
) -> list[Finding]:
    """What agree requires (`check.required`), as the findings that stand once what does not
    fit yet is set apart. A missing module in `creating` is not a finding: agree makes it."""
    findings = [f for f in required if not (f.code == "module-missing" and f.subject in creating)]
    return misfits.settle(
        reading.declared, findings, reading.settled, reading.app_map, project.root, whole=False
    )[0]


def _touched(files: set[str], app_map, apart: list[misfits.Misfit]) -> list[dict]:
    """{part, misfits} for each part this change touches that has something that does not
    fit yet, a use case among them when a touched file holds its pointer. `files` are those
    in the working tree that differ from HEAD, or are new and not ignored."""
    listed = misfits.as_data(apart)
    changed = {app_map.part_of(path) for path in files}
    touched = [
        {
            "part": part,
            "misfits": [misfits.text_for(m, part) for m in misfits.of_part(listed, part, files)],
        }
        for part in sorted(changed - {None, ROOT})
    ]
    return [entry for entry in touched if entry["misfits"]]


def _touched_line(entry: dict) -> str:
    count = len(entry["misfits"])
    things = "1 thing that does" if count == 1 else f"{count} things that do"
    said = "; ".join(entry["misfits"][:2])
    if count > 2:
        said += f"; and {count - 2} more (seamful map {entry['part']})"
    return f"This change touches {entry['part']}, which has {things} not fit yet: {said}."


def _remove(stale: list[Finding]) -> str:
    """What the last line adds when an entry of the bones is stale."""
    stale = [finding for finding in stale if finding.code == misfits.STALE]
    if not stale:
        return ""
    return (
        f" Remove the {'stale entry' if len(stale) == 1 else f'{len(stale)} stale entries'} above."
    )


def _where(project, checked: check.Checked) -> tuple[list[dict], list[str]]:
    """Where what this change adds fits, as data and as lines: nothing before the first
    agree, when all of it is new."""
    if checked.agreed_bones is None:
        return [], []
    found, declared, app_map = (
        getattr(checked.reading, f) for f in ("found", "declared", "app_map")
    )
    old, known = shapediff.before(checked.agreed_bones, declared)
    agreed = {shape.file: shape.agreed for shape in checked.shapes}
    for _, shape in found.shapes():
        if shapes.is_interfaces(shape["produce"]):  # the parts whose code was agreed
            known |= set(shapes.sections(agreed.get(shapes.path_of(shape))))
    # a part outside the package offers nothing: it was agreed when its files were there
    then = gitops.tracked(project.root, gitops.agreed(project.root))
    known |= {
        module.name
        for module in app_map.modules
        if module.run
        and module.name in old.parts
        and any(path == module.path or path.startswith(f"{module.path}/") for path in then)
    }
    where = shapediff.where(old, declared, known)
    sizes = overview.part_sizes(project, found.layout(), declared, app_map)
    code = {module.name for module in app_map.modules}
    parts = {
        name: {"name": name, "purpose": spec.purpose, "outside": spec.outside}
        | {"new": name not in known, "label": name not in code and declared.label(name)}
        | {"drift": None if name in code or spec.outside or declared.label(name) else "missing"}
        | sizes.get(name, {})
        for name, spec in declared.parts.items()
    }
    groups = overview.groups(declared, list(declared.parts), checked.reading.settled)
    return where, mapview.where_it_fits(where, parts, groups)


def _dry_run(args, project) -> int:
    checked = check.run_checks(project, strict=True, commands=False)
    reading = checked.reading
    found, declared, app_map = reading.found, reading.declared, reading.app_map
    creating = set()
    if found.layout() is not None:
        creating = set(_missing(declared, {m.name for m in app_map.modules}))
    stale = [f for f in checked.findings if f.code in (misfits.STALE, misfits.SMALLER)]
    findings = _findings(project, reading, checked.required, creating)
    findings = [f for f in findings if f not in stale] + stale
    apart = checked.misfits
    files = set()  # the files this change touches: none before the first agree
    if gitops.agreed(project.root) is not None:
        files = set(gitops.changed_since(project.root, "HEAD"))
    changed = {app_map.part_of(path) for path in files}
    touched = _touched(files, app_map, apart)
    loose = tighten.can_tighten(declared, {m.name: m for m in app_map.modules}, checked.shapes)
    loose = [item for item in loose if changed.intersection(item["parts"])]
    changes, needs_yes = shapediff.describe(
        project, found, checked.shapes, checked.agreed_bones, declared, args.all or args.json
    )
    before = weight.agreed(project, weight.ignored(project.root, found.layout(), declared, app_map))
    now = weight.weigh(project.root, found, declared, app_map)
    failing = check.failed(findings)
    # what stops the agreement comes first; warnings are for `map` and `check` to print
    lines = [check.report(findings, severities=("fail",)), ""] if failing else []
    where, fits = _where(project, checked)
    lines += fits
    if len(shapediff.text(changes)) > shapediff.MAX_LINES and not args.all:
        lines.append(shapediff.summary(changes, before, now))
        lines.append("`seamful agree --dry-run --all` shows every line.")
    else:
        lines += shapediff.text(changes)
    lines += [_touched_line(entry) for entry in touched] + tighten.blocks_text({"tighten": loose})
    if changes:
        commit = gitops.agreed(project.root)
        since = commit is not None and gitops.git(project.root, "rev-parse", "HEAD") != commit
        lines += [weight.change_line(before, now, since), weight.now_line(now)]
    lines += check.listed(stale)
    if failing:
        count = sum(1 for finding in findings if finding.severity == "fail")
        fixed = "the failure above is" if count == 1 else f"the {count} failures above are"
        lines.append(f"Cannot be agreed until {fixed} fixed.")
    elif not changes:
        lines.append("Nothing would change in the shape." + _remove(stale))
    else:
        lines.append(shapediff.yes_line(changes))
    data = {
        "changes": shapediff.as_data(changes),
        "needs_yes": needs_yes,
        "weight": {"before": before.as_data(), "now": now.as_data()},
        "findings": check.as_data(findings),
        "misfits": misfits.as_data(apart),
        "touches": touched,
        "where": where,
        "tighten": loose,
    }
    emit(args, data, "\n".join(lines))
    return 1 if failing else 0


def run(args) -> int:
    project = find_project()
    if args.dry_run:
        return _dry_run(args, project)
    if args.all:
        raise SeamfulError("--all goes with --dry-run")
    label = (args.label or "").strip()
    if not label:
        raise SeamfulError("agree needs a label: what this change to the shape is")
    root = project.root
    found = manifest.load(project)
    layout = found.layout()
    declared = bones.load(project)
    reading = shapes.read(project, found, declared)

    language = language_of(layout)
    if language is not None:
        missing = _missing(declared, {m.name for m in reading.app_map.modules})
        for name in missing:
            made = language.new_part(tree_of(root, found), name, declared.parts[name].purpose)
            for relative, text in made.items():
                path = root / layout["module_root"] / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                if text or not path.exists():
                    path.write_text(text, encoding="utf-8")
        if missing:  # the tree has changed: read it again
            reading = shapes.read(project, found, declared)

    required = check.required(project, found, reading.declared, reading.app_map, reading.settled)
    findings = _findings(project, reading, required, set())
    if check.failed(findings):
        emit(
            args,
            {"label": label, "commit": None, "findings": check.as_data(findings)},
            check.report(findings) + "\nNot agreed.",
        )
        return 1

    produced = shapes.produce(project, reading)
    bones_path = project.bones_path
    working = bones_path.read_text(encoding="utf-8") if bones_path.is_file() else None
    if (
        working == bones.agreed_text(project)
        and all(text == gitops.show_agreed(root, relative) for relative, text in produced.items())
        and not shapediff.dependency_changes(project, found)
    ):
        raise SeamfulError(
            "nothing to agree: the shape is unchanged; commit ordinary work with git"
        )
    for relative, text in produced.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    sha = gitops.commit_all(root, f"agree: {label}")
    emit(
        args,
        {"label": label, "commit": sha, "findings": check.as_data(findings)},
        f"Agreed: {label} ({sha})",
    )
    return 0
