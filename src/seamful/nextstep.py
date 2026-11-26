"""The next step, from the facts: the manifest, the bones and the findings."""

from seamful import bones, gitops, manifest
from seamful.appmap import Finding
from seamful.check import DRIFT
from seamful.project import Project


def next_step(project: Project, findings: list[Finding], misfits: int, needs_yes) -> dict:
    """{"step": what to do next, "tier": "planning" | "building"}; the first match wins.
    `misfits` is how many things do not fit yet; `needs_yes()` says whether agreeing the
    tree as it is needs the person's yes."""
    fails = sorted({f.code for f in findings if f.severity == "fail"})
    stubs = sum(1 for f in findings if f.code == "stub-unfilled")
    if not manifest.load(project).instances:
        return _step(
            "Interview the person and write PRODUCT.md, then pick recipes and run `seamful add`.",
            "planning",
        )
    declared = bones.load(project)
    if declared.parts and not bones.described(declared):
        return _step(
            f"The parts in {bones.FILE} are a draft from the code: give each its purpose and "
            'check its uses, then run `seamful agree "<label>"`. For an app that already '
            "existed, follow the skill's adopting chapter.",
            "planning",
        )
    if not declared.parts:
        if any(f.code == "undeclared-module" for f in findings):
            return _step(
                f"Describe the parts in {bones.FILE} as they are, then run "
                '`seamful agree "<label>"`. For an app that already existed, follow the '
                "skill's adopting chapter.",
                "planning",
            )
        return _step(
            f"Describe the parts in {bones.FILE}, write the stubs and the use-case tests, "
            'then run `seamful agree "<label>"`.',
            "planning",
        )
    if DRIFT.intersection(fails) and gitops.agreed(project.root) is None:
        return _step(
            "Nothing is agreed yet. Run `seamful agree --dry-run`, fix what it says stops "
            'the agreement, show the person the shape, then run `seamful agree "<label>"`.',
            "planning",
        )
    if DRIFT.intersection(fails) and needs_yes():
        return _step(
            "The shape differs from what was agreed, and the change needs the person's yes. "
            "Fix the code, or show the person `seamful agree --dry-run`, get their yes, then "
            'run `seamful agree "<label>"`.',
            "planning",
        )
    if DRIFT.intersection(fails):
        return _step(
            "The shape differs from what was agreed. Fix the code, or run "
            '`seamful agree "<label>"` if the change is intended.',
            "planning",
        )
    if fails:
        return _step(f"Fix the failing checks: {', '.join(fails)}.", "building")
    if stubs:
        which = "function that is" if stubs == 1 else "functions that are"
        return _step(
            f"Fill the {stubs} {which} not written yet; run `seamful check` as you go.",
            "building",
        )
    return _step(
        f"{_fit(misfits)} Run `seamful check --strict` for lint and tests, "
        "ask the person to try it, then take the next task from the tracker.",
        "planning",
    )


def _fit(misfits: int) -> str:
    if not misfits:
        return "Nothing outstanding in the shape."
    things = "1 thing does" if misfits == 1 else f"{misfits} things do"
    return (
        f"{things} not fit yet: the list shrinks as features pass through, or by a round "
        "of its own."
    )


def _step(step: str, tier: str) -> dict:
    return {"step": step, "tier": tier}
