from seamful import bones, scaffold
from seamful.cli import emit
from seamful.errors import SeamfulError
from seamful.project import find_project


def configure(parser, name) -> None:
    parser.add_argument("recipes", nargs="+", help="the recipes to add, as one set")
    parser.add_argument(
        "--param", action="append", default=[], metavar="NAME=VALUE", help="a recipe parameter"
    )
    parser.add_argument(
        "--adopt",
        action="store_true",
        help="the code already exists: for each recipe write its manifest entry and a "
        "snapshot of it under .seamful/recipes/snapshots/, and none of its scaffold; when "
        "the bones declare no part yet, draft the parts found in the code into them",
    )
    parser.add_argument("--dry-run", action="store_true", help="print the plan; write nothing")


def _params(pairs: list[str]) -> dict[str, str]:
    params = {}
    for pair in pairs:
        name, sep, value = pair.partition("=")
        if not sep or not name:
            raise SeamfulError(f"--param takes name=value, got '{pair}'")
        params[name] = value
    return params


def run(args) -> int:
    project = find_project()
    params = _params(args.param)
    if args.dry_run:
        planned = scaffold.plan(project, args.recipes, params, args.adopt)
        data = {
            "plan": [
                {"instance": op.instance, "op": op.op, "target": op.target}
                for _, _, ops in planned
                for op in ops
            ]
        }
        lines = []
        for recipe, _, ops in planned:
            lines.append(f"{recipe.name}@project")
            lines += [f"  {op.op:<9} {op.target}" for op in ops]
        emit(args, data, "\n".join(lines))
        return 0
    added, drafted, committed = scaffold.apply(project, args.recipes, params, args.adopt)
    ids = [instance.id for instance in added]
    lines = ["Added " + ", ".join(ids)]
    if drafted:
        lines.append(
            f"Drafted {len(drafted)} part{'s' if len(drafted) > 1 else ''} in {bones.FILE}: "
            f"{', '.join(drafted)}. Each needs a purpose before anything can be agreed."
        )
    lines += [f"Committed: {subject}" for subject in committed]
    emit(args, {"added": ids, "drafted": drafted, "committed": committed}, "\n".join(lines))
    return 0
