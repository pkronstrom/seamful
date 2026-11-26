"""A part inside another part's folder: its name is where it lives, and it has its own entry."""

import json

import pytest
from conftest import BONES, FIX, write

NESTED = """
[parts.plugins]
purpose = "Finds the plugins"

[parts."plugins/sync"]
purpose = "Keeps a copy elsewhere"
uses = ["store"]

[parts."plugins/graph"]
purpose = "Draws the tasks"

[parts.store]
purpose = "Keeps the tasks"
"""


@pytest.fixture
def nested(project, run, monkeypatch):
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", str(FIX))
    assert run("add", "pylang", "--param", "package=todo")[0] == 0
    root = project.root
    write(root, BONES, NESTED)
    write(root, "src/todo/store.py", 'def save() -> None:\n    """Save."""\n')
    write(
        root,
        "src/todo/plugins/__init__.py",
        'def find() -> list:\n    """Find."""\n    return []\n',
    )
    write(root, "src/todo/plugins/loose.py", "from todo.plugins import sync\n")
    write(
        root,
        "src/todo/plugins/sync/__init__.py",
        'from todo.store import save\n\n\ndef push() -> None:\n    """Push."""\n    save()\n',
    )
    write(root, "src/todo/plugins/graph.py", 'def draw() -> None:\n    """Draw."""\n')
    return project


def _findings(run) -> list[str]:
    data = json.loads(run("check", "--json")[1])
    return [f"{f['code']}: {f['subject']}" for f in data["findings"] if f["severity"] == "fail"]


def test_a_nested_part_is_a_part_and_its_parent_keeps_the_rest(nested, run):
    data = json.loads(run("map", "--json")[1])
    parts = {m["name"]: m for m in data["modules"]}
    assert parts["plugins/sync"]["path"] == "src/todo/plugins/sync"
    assert parts["plugins/graph"]["path"] == "src/todo/plugins/graph.py"
    assert parts["plugins"]["path"] == "src/todo/plugins"
    # the parent's own code is its __init__.py and its loose files
    assert parts["plugins"]["lines"] == 4
    assert parts["plugins"]["imports"] == ["plugins/sync"]
    assert parts["plugins/sync"]["imports"] == ["store"]
    card = run("map", "src/todo/plugins/sync/__init__.py")[1]
    assert card.splitlines()[0] == "plugins/sync"


def test_a_nested_part_may_use_only_what_its_own_entry_lists(nested, run):
    # plugins imports plugins/sync and does not list it; sync lists store
    assert _findings(run)[:1] == ["import-not-allowed: plugins -> plugins/sync"]
    text = (nested.root / BONES).read_text()
    write(
        nested.root, BONES, text.replace('"Finds the plugins"', '"Finds"\nuses = ["plugins/sync"]')
    )
    assert not [f for f in _findings(run) if f.startswith("import-not-allowed")]
    write(nested.root, "src/todo/plugins/graph.py", "from todo.plugins.sync import push\n")
    assert _findings(run)[:1] == ["import-not-allowed: plugins/graph -> plugins/sync"]


def test_without_an_entry_a_folder_inside_a_part_belongs_to_that_part(nested, run):
    text = (nested.root / BONES).read_text()
    start = text.index('[parts."plugins/sync"]')
    write(nested.root, BONES, text[:start] + text[text.index('[parts."plugins/graph"]') :])
    data = json.loads(run("map", "--json")[1])
    parts = {m["name"]: m for m in data["modules"]}
    assert "plugins/sync" not in parts
    assert parts["plugins"]["imports"] == ["store"]


def test_agree_makes_the_file_of_a_nested_part_that_has_none(nested, run):
    text = (
        (nested.root / BONES)
        .read_text()
        .replace('"Finds the plugins"', '"F"\nuses = ["plugins/sync"]')
    )
    write(nested.root, BONES, text + '\n[parts."plugins/mail"]\npurpose = "Sends mail"\n')
    assert run("agree", "nested parts")[0] == 0
    assert (nested.root / "src/todo/plugins/mail.py").read_text() == '"""Sends mail"""\n'
