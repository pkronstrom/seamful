"""The weight of the app and of a change; agreements that touched many parts."""

import json

from conftest import BONES, append, write

from seamful import bones, check, gitops, manifest, overview, weight
from seamful.extract import extract
from seamful.weight import Weight

PYPROJECT = """[project]
name = "todo"
dependencies = ["Typer>=0.12", "rich_text[extra]; python_version>'3'"]
"""


def test_dependencies():
    files = {"pyproject.toml": PYPROJECT}
    layout = {"dependencies": "pyproject.toml:project.dependencies"}
    assert weight.dependencies(files.get, layout) == ["rich-text", "typer"]
    assert weight.dependencies(files.get, {}) == []
    assert weight.dependencies({}.get, layout) == []


def test_lines():
    before = Weight(5, 7, 0, 34, 5, 1680, 3)
    after = Weight(6, 9, 1, 41, 5, 2100, 4)
    assert weight.change_line(before, after) == (
        "This change:  +1 part  +2 connections  +1 outside service  +7 functions  "
        "+420 lines  +1 use case"
    )
    assert weight.now_line(after) == (
        "The app now:  6 parts  9 connections  1 outside service  41 functions  "
        "5 dependencies  2,100 lines  4 use cases"
    )
    assert weight.change_line(after, before).startswith("This change:  -1 part  -2 connections")
    assert weight.change_line(after, after) == "This change:  the same weight"
    assert "outside" not in weight.now_line(before)


def test_weigh_a_tree(run, todo_project):
    root = todo_project.root
    append(root, BONES, '\n[uses.add]\nstory = "Add."\n')
    found = manifest.load(todo_project)
    got = weight.weigh(root, found, bones.load(todo_project), extract(root, found))
    assert (got.parts, got.connections, got.outside, got.uses) == (1, 0, 0, 1)
    assert got.functions == 2  # main and add_task
    assert got.lines == sum(
        1
        for path in (root / "src/todo").rglob("*.py")
        for line in path.read_text().splitlines()
        if line.strip()
    )
    assert got.dependencies == 0


def test_a_new_dependency_needs_a_yes(run, todo_project):
    root = todo_project.root
    run("agree", "store")
    text = (root / "pyproject.toml").read_text()
    write(root, "pyproject.toml", text.replace("dependencies = []", 'dependencies = ["httpx"]'))
    data = json.loads(run("agree", "--dry-run", "--json")[1])
    assert data["changes"] == [{"kind": "dependency-added", "text": "New dependency: httpx."}]
    assert data["needs_yes"] is True
    assert data["weight"]["now"]["dependencies"] == data["weight"]["before"]["dependencies"] + 1
    out = run("agree", "--dry-run")[1]
    assert "This change:  +1 dependency\nThe app now:  1 part" in out
    run("agree", "httpx")
    write(root, "pyproject.toml", text)
    data = json.loads(run("agree", "--dry-run", "--json")[1])
    assert [c["text"] for c in data["changes"]] == ["Dependency removed: httpx."]
    assert data["needs_yes"] is False


MORE = """uses = ["report"]

[parts.report]
purpose = "Reports"
uses = ["mail"]

[parts.mail]
purpose = "Mail"
"""


def test_parts_touched_and_worth_a_look(run, todo_project):
    root = todo_project.root
    run("agree", "store")
    append(root, BONES, MORE)
    write(root, "src/todo/report.py", "from todo.mail import send\n")
    write(root, "src/todo/mail.py", 'def send() -> None:\n    """Send."""\n')
    write(
        root,
        "src/todo/store.py",
        (root / "src/todo/store.py").read_text() + "\nimport todo.report\n",
    )
    run("agree", "report and mail")
    touched = [a["parts_touched"] for a in overview.build(todo_project)["agreements"]]
    # store, which may now use report, and the two new parts
    assert touched == [1, 3]
    out = run("map")[1]
    assert "The last agreed change touched 3 parts, more than any before it." in out
    assert out.index("Worth a look") < out.index("Next (")
    spread = "Parts touched by the last 2 agreed changes: 2 at the median, 3 at the most"
    assert out.index("Shapes") < out.index(spread) < out.index("Worth a look")
    assert out.splitlines()[-1].startswith("The app now:  3 parts  2 connections")
    assert json.loads(run("map", "--json")[1])["weight"]["parts"] == 3


def test_the_parts_an_agreed_change_touched(run, todo_project):
    root = todo_project.root
    cli, store = "src/todo/cli.py", "src/todo/store.py"
    write(root, cli, '"""The commands."""\n')
    append(root, BONES, '\n[parts.cli]\npurpose = "The commands"\n')
    app_map = extract(root, manifest.load(todo_project))
    assert gitops.agreed_changes(root) == []
    assert check.touched([cli, store, "README.md", "src/todo/__main__.py"], app_map) == {
        "cli",
        "store",
    }

    run("agree", "store")
    append(root, "src/todo/store.py", '\n\ndef more() -> None:\n    """More."""\n')
    run("agree", "more of it")
    sha = gitops.git(root, "rev-parse", "--short", "HEAD")
    assert gitops.agreed_changes(root)[1] == (
        sha,
        "more of it",
        [".seamful/shapes/interfaces.txt", store],
    )
