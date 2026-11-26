"""The checks: the code against the agreed bones and shapes, and the recipes' own checks."""

import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

from seamful import bones, gitops, manifest, misfits, nopart, pointers, shapes, unused
from seamful.appmap import ROOT, AppMap, Finding, structure_findings
from seamful.extract import language_of
from seamful.manifest import Manifest
from seamful.project import Project

DRIFT = {
    "bones-changed",
    "shape-changed",
    "undeclared-module",
    "module-missing",
    "import-not-allowed",
}


def failed(findings: list[Finding]) -> bool:
    return any(f.severity == "fail" for f in findings)


TAIL = 15  # of a test run, the lines shown: its end says what failed
HEAD = 12  # of a lint or format run, the lines shown before its summary
ERRORS = re.compile(r"Found (\d+) error")  # how a linter's summary line counts what it found
PASSED = re.compile(r"(\d+) passed")  # how a test run's last line counts what passed
FAILED = re.compile(r"(\d+) failed")  # and what failed


def _went(name: str, oks: list[bool | None], counts: list[str]) -> str:
    """How a recipe command went, with the count it printed: `lint failed (58)`."""
    result = "not run" if None in oks else "passed" if all(oks) else "failed"
    return f"{name} {result}" + (f" ({sum(map(int, counts))})" if counts else "")


def _run(root: Path, command: list[str], summary: bool = False) -> tuple[bool | None, str]:
    """Whether the command passed (None: it could not be run), and what it printed: the end
    of it, or with `summary` its first lines and its summary: the last line that counts the
    errors found, else its last line. The summary is read from what the tool printed as its
    result; what it printed beside that, such as a runner's notes about installing, only
    when there is no result."""
    try:
        result = subprocess.run(command, cwd=root, capture_output=True, text=True, check=False)
    except (FileNotFoundError, PermissionError):
        return None, f"cannot run `{command[0]}`: not found"
    lines = (result.stdout + result.stderr).strip().splitlines()
    if summary and result.stdout.strip():
        lines = result.stdout.strip().splitlines()
    if not summary:
        shown = lines[-TAIL:]
    else:
        counted = [i for i, line in enumerate(lines) if ERRORS.search(line)]
        lines = lines[: counted[-1] + 1] if counted else lines
        shown = [*lines[:HEAD], "…", lines[-1]] if len(lines) > HEAD + 1 else lines
    return result.returncode == 0, "\n".join(shown)


def _bones_changed(project: Project, agreed: str | None) -> list[Finding]:
    """`agreed` is the bones as last agreed, None when they are not."""
    path = project.bones_path
    working = path.read_bytes().decode("utf-8") if path.is_file() else None
    if agreed is None:
        message = "not agreed yet" if working is not None else None
    elif working is None:
        message = "deleted; it was agreed"
    elif working != agreed:
        message = "differs from the agreed bones:" + shapes.changed_lines(agreed, working)
    else:
        message = None
    return (
        []
        if message is None
        else [Finding("bones-changed", "fail", message, bones.FILE, bones.FILE)]
    )


def _test_findings(declared: bones.Bones, layout: dict | None, root: Path) -> list[Finding]:
    """A finding for each part that names a test, and each use case, whose test is missing
    or has no test in it."""
    wanted = [
        ("seam-no-test", entry.name, entry.name, entry.test)
        for entry in bones.with_own_test(declared)
    ] + [
        ("use-no-test", use.name, f"use case {use.name}", bones.use_test_path(layout, use))
        for use in declared.uses.values()
        if not use.later
    ]
    findings = []
    language = language_of(layout)

    def holds(path: str) -> bool:
        text = (root / path).read_text(encoding="utf-8")
        return language.holds_test(text) if language else False

    for code, subject, name, path in wanted:
        exists = path is not None and (root / path).is_file()
        if path is None:
            message = f"{name}: no place for its test"
        elif exists and holds(path):
            continue
        elif code == "use-no-test":
            message = f"{name} has no test"
        else:
            marker = language.test_marker if language else "a test"
            said = f"holds no {marker}" if exists else "does not exist"
            message = f"{name} names the test {path}, which {said}"
        findings.append(Finding(code, "fail", message, path, subject))
    return findings


def required(
    project: Project,
    found: Manifest,
    declared: bones.Bones,
    app_map: AppMap,
    settled: pointers.Settled,
) -> list[Finding]:
    """What `agree` asks of a shape before it records it: sound bones, code that matches
    them, uses only what they allow and writes only what its part keeps, unless the bones
    accept that as a misfit, pointers that name what is declared, a source for every shape,
    the test of every use case and every test a part names."""
    layout = found.layout()
    imports = {bones.ENTRY if m.name == ROOT else m.name: m.imports for m in app_map.modules}
    return (
        bones.findings(declared, layout, imports, settled.entered())
        + structure_findings(app_map, declared, layout)
        + pointers.import_findings(settled, declared)
        + pointers.writer_findings(settled, declared)
        + pointers.unknown_findings(settled, declared)
        + shapes.source_findings(project, found)
        + _test_findings(declared, layout, project.root)
    )


Changes = list[tuple[str, str, list[str]]]  # `gitops.agreed_changes`


def touched(paths: list[str], app_map: AppMap) -> set[str]:
    """The parts that hold these files, as the code is laid out now."""
    return {app_map.part_of(path) for path in paths} - {None, ROOT}


@dataclass(frozen=True)
class Checked:
    findings: list[Finding]  # what stands: everything found that is no misfit
    misfits: list[misfits.Misfit]  # what does not fit yet
    ran: list[str]  # what was looked at, in order: `structure`, `lint failed (58)`, `tests passed`
    described: bool  # some part has a purpose: the bones are more than a list of the code
    shapes: list[shapes.ShapeState]  # every shape file against what was agreed
    reading: shapes.Reading  # what was read of the tree to find them
    required: list[Finding]  # what `required` found, before any is set apart as a misfit
    agreed_bones: str | None  # the text of the bones as last agreed
    changes: Changes  # every agreed change up to HEAD, oldest first


def run_checks(project: Project, strict: bool = False, commands: bool = True) -> Checked:
    """The checks of the tree as it is, read here."""
    found = manifest.load(project)
    reading = shapes.read(project, found, bones.load(project))
    return checks(project, reading, strict, commands)


def checks(
    project: Project, reading: shapes.Reading, strict: bool = False, commands: bool = True
) -> Checked:
    """The checks, with what does not fit yet taken out of the findings. With
    `commands=False`, the recipes' lint, format check and tests are not run. A failing
    format check is a warning; a failing test is pending only while a stub is unfilled."""
    root = project.root
    found, declared, app_map = reading.found, reading.declared, reading.app_map
    settled = reading.settled
    findings = [
        Finding(
            "file-missing",
            "fail",
            f"{i.id} created {f['path']}, which is gone",
            f["path"],
            f["path"],
        )
        for i in found.instances
        for f in i.files
        if not (root / f["path"]).exists()
    ]
    needed = required(project, found, declared, app_map, settled)
    findings += needed
    agreed = bones.agreed_text(project)
    findings += _bones_changed(project, agreed)
    tracked = gitops.tracked(root)
    marks = settled.of("use")
    findings += unused.findings(root, found, declared, app_map, marks, tracked, reading.entries)
    findings += pointers.reach_findings(settled)
    findings += pointers.unmarked_findings(app_map, settled)
    changes = gitops.agreed_changes(root)
    lone = sum(entry["no_use"] for entry in reading.entries)
    if lone and marks:  # before any use case is marked in the code, there is nothing to miss
        some = "1 command or route has" if lone == 1 else f"{lone} commands or routes have"
        message = f"{some} no use case; seamful map --entries lists {'it' if lone == 1 else 'them'}"
        findings.append(Finding("entry-no-use", "warn", message, subject="entries"))
    layout = found.layout()
    findings += nopart.findings(nopart.groups(root, layout, declared, tracked), layout)
    compared = shapes.compare(project, reading)
    findings += shapes.changed_findings(compared)
    ran = ["structure"] + (["shapes"] if found.shapes() or settled.attached else [])
    for name, severity in (("lint", "fail"), ("format", "warn")) if commands else ():
        oks, counts = [], []
        for owner, command in found.commands(name):
            ok, output = _run(root, command, summary=True)
            oks.append(ok)
            counts += [] if ok else ERRORS.findall(output)[-1:]
            if not ok:
                subject = f"{owner} {name}"
                findings.append(
                    Finding("check-failed", severity, f"{subject}: {output}", subject=subject)
                )
        ran += [_went(name, oks, counts)] if oks else []
    stubs = [(module, symbol) for module in app_map.modules for symbol in module.unwritten]
    oks, passed, failures = [], [], []
    for owner, command in found.commands("test") if commands else []:
        ok, output = _run(root, command)
        oks.append(ok)
        last = output.splitlines()[-1] if output else ""
        passed += PASSED.findall(last) if ok else []
        failures += FAILED.findall(last) if ok is False else []
        subject = f"{owner} tests"
        if ok is None:
            findings.append(
                Finding("check-failed", "fail", f"{subject}: {output}", subject=subject)
            )
        elif not ok:
            # a test may fail while what it tests is not written yet, and only then
            severity = "pending" if stubs and not strict else "fail"
            findings.append(
                Finding("test-failed", severity, f"{subject}: {output}", subject=subject)
            )
    findings += [
        Finding(
            "stub-unfilled",
            "fail" if strict else "pending",
            f"{module.name}: {symbol.name} is not filled in",
            symbol.file,
            f"{module.name}: {symbol.name}",
        )
        for module, symbol in stubs
    ]
    ran += [_went("tests", oks, passed if all(oks) else failures)] if oks else []
    standing, apart = misfits.settle(declared, findings, settled, app_map, root)
    described = bones.described(declared)
    return Checked(standing, apart, ran, described, compared, reading, needed, agreed, changes)


# before any part is described, a finding of these comes for every part and every import:
# they are counted on one line. What they have in common -> (code, one, several)
COUNTED = {
    "undeclared-module": (
        "undeclared-module",
        "{} part in the code is not declared yet",
        "{} parts in the code are not declared yet",
    ),
    "import-not-allowed": (
        "import-not-allowed",
        "{} import between parts is not allowed yet",
        "{} imports between parts are not allowed yet",
    ),
    bones.NO_PURPOSE: (
        "bones-invalid",
        "{} part has no purpose yet",
        "{} parts have no purpose yet",
    ),
}


def _counted_with(finding: Finding) -> str | None:
    """The key of `COUNTED` this finding is counted under; None when it is said by itself."""
    if finding.code in COUNTED:
        return finding.code
    if finding.code == "bones-invalid":
        return bones.NO_PURPOSE if finding.subject.endswith(bones.NO_PURPOSE) else None
    return None


def _line(finding: Finding, whole: bool) -> str:
    """A finding as one entry of a list: its code, where, and what; the whole message or its
    first line, without the colon that led to the rest. Where it is comes first unless the
    message names the file itself. Its subject is added when the message does not spell it
    out and a `[[misfit]]` entry could name it."""
    message = finding.message if whole else finding.message.splitlines()[0].rstrip(":")
    where = f"{finding.path}: " if finding.path and finding.path not in message else ""
    named = finding.code not in bones.IN_BONES or finding.subject in message
    about = "" if named else f" [{finding.subject}]"
    return f"{finding.code}: {where}{message}{about}"


def listed(findings: list[Finding], whole: bool = True, described: bool = True) -> list[str]:
    """The findings as lines, in the order given. When no part is `described` yet, those of
    `COUNTED` are one line for each kind, with the count, where the first of them stood."""
    lines, counted = [], set()
    for finding in findings:
        kind = None if described else _counted_with(finding)
        if kind is None:
            lines.append(_line(finding, whole))
        elif kind not in counted:
            counted.add(kind)
            count = sum(1 for other in findings if _counted_with(other) == kind)
            code, one, several = COUNTED[kind]
            lines.append(f"{code}: {(several if count > 1 else one).format(count)}")
    return lines


def _misfit_lines(found: list[misfits.Misfit]) -> list[str]:
    """`does not fit yet (N)` and under it each misfit with its reason; nothing for none."""
    if not found:
        return []
    lines = [f"does not fit yet ({len(found)})"]
    for misfit in found:
        who = "the entry point" if misfit.part == bones.ENTRY else misfit.part
        what = f"{who}: {misfit.text}" if who else f"{misfit.kind}: {misfit.text}"
        lines.append(f"  {what}" + (f" — {misfit.why}" if misfit.why else ""))
    return lines


def report(
    findings: list[Finding],
    apart: list[misfits.Misfit] | tuple = (),
    described: bool = True,
    severities: tuple[str, ...] = ("fail", "warn", "pending"),
) -> str:
    """The findings of these severities under a heading each, then what does not fit yet."""
    lines = [] if findings else ["No findings."]
    for severity in severities:
        group = [f for f in findings if f.severity == severity]
        if group:
            lines.append(f"{severity} ({len(group)})")
            lines += [f"  {line}" for line in listed(group, described=described)]
    return "\n".join(lines + _misfit_lines(list(apart)))


def as_data(findings: list[Finding]) -> list[dict]:
    return [asdict(finding) for finding in findings]
