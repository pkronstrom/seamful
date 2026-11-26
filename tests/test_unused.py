"""What nobody uses: warnings only."""

import json

import tomlkit
from conftest import BONES, STUB, append, write

from seamful import check, manifest, started
from seamful.extract import extract

# the todo fixture's bones end with the `store` part: a line appended is one of its fields
TOOLS = """uses = ["tools"]

[parts.tools]
purpose = "Helpers"

[parts.extra]
purpose = "Nobody asked"
"""
TOOLS_CODE = '''def by_name() -> int:
    """Imported by name."""
    return 1


def by_attribute() -> int:
    """Reached as tools.by_attribute."""
    return 2


def by_a_test() -> int:
    """Only a contract test uses it."""
    return 3


def nobody() -> int:
    """Nothing uses it, itself aside."""
    return 4 if by_itself_and_a_test() else nobody()


def by_itself() -> int:
    """Only this part uses it, and no test."""
    return 5


def by_itself_and_a_test() -> int:
    """This part uses it, and a test does."""
    return by_itself()


class Unused:
    """Nothing uses it either."""

    def method(self) -> None:
        """Methods are not reported on their own."""
'''
STORE = '''from todo import tools
from todo.tools import by_name


def add_task(title: str) -> int:
    """Add a task and return its id."""
    return by_name() + tools.by_attribute()
'''


def _warns(project) -> list[tuple[str, str]]:
    found = check.run_checks(project, commands=False).findings
    return [(f.code, f.message.split(" (")[0]) for f in found if f.code.startswith("unused-")]


def test_unused_exports_parts_and_dependencies(run, todo_project):
    root = todo_project.root
    append(root, BONES, TOOLS)
    write(root, "src/todo/tools.py", TOOLS_CODE)
    write(root, "src/todo/store.py", STORE)
    write(root, "src/todo/extra.py", 'def spare() -> None:\n    """Spare."""\n')
    write(
        root,
        "tests/seams/test_tools.py",
        "from todo.tools import by_a_test, by_itself_and_a_test\n",
    )
    text = (root / "pyproject.toml").read_text()
    write(
        root,
        "pyproject.toml",
        text.replace("dependencies = []", 'dependencies = ["Py-Yaml", "rich"]'),
    )
    write(root, "src/todo/tools.py", "import rich.console\n" + TOOLS_CODE)
    assert _warns(todo_project) == [
        ("unused-export", "extra: spare is called by nothing"),
        ("unused-export", "tools: by_a_test is called by nothing but tests"),
        ("unused-export", "tools: nobody is called by nothing"),
        ("unused-export", "tools: by_itself is used only inside tools; make it private"),
        ("unused-export", "tools: Unused is called by nothing"),
        ("unused-dependency", "py-yaml is a dependency that no source file imports"),
        ("unused-part", "extra is used by no part and not by the entry point"),
    ]


def test_always_used_dependencies_are_skipped(run, todo_project):
    root = todo_project.root
    text = (root / "pyproject.toml").read_text()
    write(root, "pyproject.toml", text.replace("dependencies = []", 'dependencies = ["gunicorn"]'))
    found = manifest.load(todo_project)
    found.instances[0].layout["always_used"] = ["gunicorn"]
    manifest.save(todo_project, found)
    assert _warns(todo_project) == []


def test_a_dependency_imported_under_another_name_is_used(run, todo_project):
    # Pillow is imported as PIL: the project's environment says which package gives which name
    root = todo_project.root
    text = (root / "pyproject.toml").read_text()
    write(
        root, "pyproject.toml", text.replace("dependencies = []", 'dependencies = ["Pillow>=11"]')
    )
    write(root, ".venv/lib/python3.12/site-packages/pillow-12.0.dist-info/top_level.txt", "PIL\n")
    write(root, "src/todo/extra.py", "from PIL import Image\n")
    assert (
        "unused-dependency",
        "pillow is a dependency that no source file imports",
    ) not in _warns(todo_project)


def test_the_entry_point_counts_as_a_user(run, todo_project):
    # the todo fixture's entry point imports add_task, and its contract test does too
    assert _warns(todo_project) == []
    assert extract(todo_project.root, manifest.load(todo_project)).module("store").symbols


def test_warnings_never_fail(run, todo_project):
    root = todo_project.root
    append(root, BONES, '\n[parts.extra]\npurpose = "Nobody asked"\n')
    write(root, "src/todo/extra.py", 'def spare() -> None:\n    """Spare."""\n')
    write(
        root,
        "src/todo/store.py",
        (root / "src/todo/store.py").read_text().replace("raise NotImplementedError", "return 1"),
    )
    assert run("agree", "extra")[0] == 0
    code, out, _ = run("check", "--strict", "--json")
    assert code == 0
    assert {f["severity"] for f in json.loads(out)["findings"]} == {"warn"}


# ---------- any test counts as a user ----------

USED_FROM_TESTS = """
[parts.ingest]
purpose = "Reads what comes in"

[parts.nodes]
purpose = "The steps of a pipeline"
"""
INGEST = 'def canonical_symbol(text: str) -> str:\n    """The one spelling."""\n    return text\n'
BASE = 'class BabbleNode:\n    """A step."""\n'
INGEST_TEST = """from todo import ingest


def test_canonical_symbol():
    assert ingest.canonical_symbol("x") == "x"
"""


def _unused_exports(project) -> list[str]:
    return [message for code, message in _warns(project) if code == "unused-export"]


def test_a_test_anywhere_under_the_tests_folder_counts_as_a_user(todo_project):
    root = todo_project.root
    append(root, BONES, USED_FROM_TESTS)
    write(root, "src/todo/ingest.py", INGEST)
    write(root, "src/todo/nodes/__init__.py", "from todo.nodes.base import BabbleNode\n")
    write(root, "src/todo/nodes/base.py", BASE)
    # a folder's __init__.py offering a name is not a use of it
    assert _unused_exports(todo_project) == [
        "ingest: canonical_symbol is called by nothing",
        "nodes: BabbleNode is called by nothing",
    ]
    write(root, "tests/test_ingest.py", INGEST_TEST)
    # a submodule path inside the part, from a test in a folder of its own
    write(root, "tests/unit/test_nodes.py", "from todo.nodes.base import BabbleNode\n")
    assert _unused_exports(todo_project) == [
        "ingest: canonical_symbol is called by nothing but tests",
        "nodes: BabbleNode is called by nothing but tests",
    ]
    write(root, "src/todo/nodes/run.py", "from .base import BabbleNode\n\n_ALL = [BabbleNode]\n")
    assert _unused_exports(todo_project) == [
        "ingest: canonical_symbol is called by nothing but tests"
    ]
    (root / "tests/unit/test_nodes.py").unlink()
    assert _unused_exports(todo_project) == [
        "ingest: canonical_symbol is called by nothing but tests",
        "nodes: BabbleNode is used only inside nodes; make it private",
    ]


def test_without_a_tests_folder_only_contract_and_use_case_tests_count(tmp_path):
    from seamful.extract import export_uses, extract

    class Layout:
        def __init__(self, **layout):
            self.found = {"language": "python", "module_root": "src/todo", **layout}

        def layout(self):
            return self.found

    write(tmp_path, "src/todo/ingest.py", INGEST)
    write(tmp_path, "tests/test_ingest.py", INGEST_TEST)
    write(tmp_path, "tests/seams/test_other.py", "import todo.ingest\n\nassert todo.ingest.other\n")
    seams = Layout(use_tests="tests/seams")
    key = ("ingest", "canonical_symbol")
    assert export_uses(tmp_path, seams, extract(tmp_path, seams))[key].tests is False
    everywhere = Layout(use_tests="tests/seams", tests="tests")
    use = export_uses(tmp_path, everywhere, extract(tmp_path, everywhere))[key]
    assert (use.parts, use.own, use.tests) == (False, False, True)


# ---------- started from outside ----------

CLI = '''def main() -> int:
    """Run the commands."""
    return 0


def helper() -> None:
    """Nothing starts it."""
'''


def _script(root, name: str, target: str) -> None:
    doc = tomlkit.parse((root / "pyproject.toml").read_text())
    doc["project"]["scripts"][name] = target
    write(root, "pyproject.toml", tomlkit.dumps(doc))


def test_a_part_started_by_a_command_is_not_unused(run, todo_project):
    root = todo_project.root
    append(root, BONES, '\n[parts.cli]\npurpose = "The commands"\n')
    write(root, "src/todo/cli.py", CLI)
    assert _warns(todo_project) == [
        ("unused-export", "cli: main is called by nothing"),
        ("unused-export", "cli: helper is called by nothing"),
        ("unused-part", "cli is used by no part and not by the entry point"),
    ]
    _script(root, "pantry", "todo.cli:main")
    _script(root, "larder", "todo.cli:main")
    # what starts it is outside the code, and so is whoever uses what it offers
    assert _warns(todo_project) == []
    modules = {m["name"]: m for m in json.loads(run("map", "--json")[1])["modules"]}
    assert modules["cli"]["started_by"] == ["the larder command", "the pantry command"]
    assert modules["store"]["started_by"] == []
    code, out, _ = run("map", "cli", "--json")
    assert code == 0
    assert json.loads(out)["started_by"] == ["the larder command", "the pantry command"]
    assert "  USED BY       the larder command, the pantry command\n" in run("map", "cli")[1]
    assert "the entry point, the todo command" not in run("map", "store")[1]


def test_what_a_command_names(tmp_path):
    files = {
        "src/todo/cli/__init__.py": "",
        "src/todo/cli/app.py": "",
        "src/todo/shop/__init__.py": "",
        "src/todo/shop/web.py": "",
        "src/todo/shop/till.py": "",
        "src/todo/__main__.py": "",
    }
    for relative, text in files.items():
        write(tmp_path, relative, text)
    layout = {
        "language": "python",
        "module_root": "src/todo",
        "entry_points": "pyproject.toml:project.scripts",
    }

    class Found:
        def layout(self):
            return layout

    def found() -> dict:
        return started.started(tmp_path, layout, extract(tmp_path, Found()))

    assert found() == {}  # no file
    write(tmp_path, "pyproject.toml", '[project]\nname = "todo"\n')
    assert found() == {}  # no key
    scripts = {
        "todo": "todo.__main__:main",
        "sub": "todo.cli.app:run",
        "serve": "todo.shop.web:app.run [web]",
        "sell": "todo.shop.till:main",
        "other": "elsewhere.cli:main",
    }
    lines = "".join(f'{name} = "{target}"\n' for name, target in scripts.items())
    write(tmp_path, "pyproject.toml", "[project.scripts]\n" + lines)
    # the entry point is no part, and a command of another package starts none
    assert found() == {
        "cli": ["the sub command"],
        "shop": ["the sell command", "the serve command"],
    }
    assert started.commands(lambda path: (tmp_path / path).read_text(), layout) == {
        "other": "elsewhere.cli:main",
        "sell": "todo.shop.till:main",
        "serve": "todo.shop.web:app.run [web]",
        "sub": "todo.cli.app:run",
        "todo": "todo.__main__:main",
    }
    # a part inside another is the one a command in it starts, not the part that holds it
    write(tmp_path, BONES, '[parts.shop]\npurpose = "x"\n\n[parts."shop/web"]\npurpose = "y"\n')
    assert found() == {
        "cli": ["the sub command"],
        "shop": ["the sell command"],
        "shop/web": ["the serve command"],
    }
    layout = {"language": "python", "module_root": "src/todo"}
    assert found() == {}
    assert started.started(tmp_path, None, extract(tmp_path, Found())) == {}


SIGNATURES = '''from dataclasses import dataclass


@dataclass
class Task:
    """One task."""

    title: str


@dataclass
class Page:
    """Some tasks."""

    tasks: list


class Filter:
    """What to show."""


class Inner:
    """Made and used in here only."""


def first(only: Filter | None = None) -> Task:
    """The first task."""
    Inner()
    return Task("x")


class Book:
    """All of them."""

    def pages(self) -> list[Page]:
        """Every page."""
        return [Page([])]
'''


def test_a_class_in_an_exported_signature_is_in_use(run, todo_project):
    root = todo_project.root
    append(root, BONES, 'uses = ["tasks"]\n\n[parts.tasks]\npurpose = "The tasks"\n')
    write(root, "src/todo/tasks.py", SIGNATURES)
    write(
        root,
        "src/todo/store.py",
        "from todo.tasks import Book, first\n\n_KEPT = (Book, first)\n" + STUB,
    )
    # Task, Page and Filter are met by whoever calls first() and Book.pages()
    assert _unused_exports(todo_project) == [
        "tasks: Inner is used only inside tasks; make it private"
    ]


def test_a_part_an_outside_service_calls_is_not_unused(run, todo_project):
    root = todo_project.root
    append(root, BONES, '\n[parts.hooks]\npurpose = "What the bot calls"\n')
    write(root, "src/todo/hooks.py", 'def ping() -> None:\n    """Ping."""\n')
    assert ("unused-part", "hooks is used by no part and not by the entry point") in _warns(
        todo_project
    )
    append(root, BONES, '\n[parts.bot]\noutside = true\npurpose = "Calls in"\nuses = ["hooks"]\n')
    assert "unused-part" not in [code for code, _ in _warns(todo_project)]
