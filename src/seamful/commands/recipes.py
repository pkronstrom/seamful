from seamful.cli import emit
from seamful.errors import SeamfulError
from seamful.project import find_project
from seamful.recipes import all_recipes


def configure(parser, name) -> None:
    parser.add_argument(
        "query",
        nargs="?",
        help="filter on name, role and what it provides; a recipe's name prints its guide",
    )


def run(args) -> int:
    try:
        project = find_project()
    except SeamfulError:
        project = None  # outside a project: the bank and $SEAMFUL_RECIPES_PATH
    query = (args.query or "").lower()
    listed = [
        r
        for r in all_recipes(project)
        if query in r.role.lower() or any(query in kind.lower() for kind in r.kinds())
    ]
    rows = [
        {"name": r.name, "role": r.role, "source": r.source, "kinds": list(r.kinds())}
        for r in listed
    ]
    named = next((r for r in listed if r.name.lower() == query), None)
    if named:
        return _guide(args, named)
    text = "\n".join(
        f"{row['name']:<16} {row['role']:<14} {row['source']:<6} {', '.join(row['kinds'])}"
        for row in rows
    )
    emit(args, {"recipes": rows}, text or "no recipes match")
    return 0


def _guide(args, recipe) -> int:
    """One recipe: its row, its params (a default, or what a required one is), its guide."""
    params = [
        {"name": k, "default": v or None, "about": recipe.about.get(k)}
        for k, v in recipe.params.items()
    ]
    lines = [f"{recipe.name}   {recipe.role}   {recipe.source}   {', '.join(recipe.kinds())}"]
    lines += [
        f"  --param {p['name']}=<value>: {p['about']}"
        if p["about"]
        else f"  --param {p['name']}: {p['default']} by default"
        for p in params
    ]
    lines += ["", recipe.guide.rstrip()] if recipe.guide else ["It has no guide."]
    data = {"name": recipe.name, "role": recipe.role, "source": recipe.source}
    emit(args, data | {"params": params, "guide": recipe.guide}, "\n".join(lines))
    return 0
