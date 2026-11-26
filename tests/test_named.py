"""A part loaded by name (`import_module(f"app.plugins.{n}")`) is used by the part that loads
it; a part's name in any other string is nothing."""

from pathlib import Path

from seamful import pointers
from seamful.appmap import ROOT, AppMap, Module, Site, structure_findings
from seamful.bones import Bones, PartSpec
from seamful.extract.python import export_uses, extract_python

CORE = '''"""Loads what it is told to. Not a use: todo.docs.something"""
import importlib

BACKENDS = {"sqlite": "todo.backends.sqlite:SqliteBackend"}
SETTINGS = "todo.toml"


def load(name: str):
    """Load a plugin, by name.

    todo.docs is only named here, in a docstring."""
    "todo.docs"
    importlib.import_module(f"todo.plugins.{name}")
    importlib.import_module("todo.commands." + name)
    importlib.import_module(name + "todo.late")
    return f"{name}todo.late.x"
'''
FILES = {
    "src/todo/__init__.py": "",
    "src/todo/core.py": CORE,
    "src/todo/backends/__init__.py": "",
    "src/todo/backends/sqlite.py": "class SqliteBackend:\n    'A backend.'\n",
    "src/todo/plugins/__init__.py": "def register():\n    'Register.'\n",
    "src/todo/commands/__init__.py": "def run():\n    'Run.'\n",
    "src/todo/docs.py": "def page():\n    'A page.'\n",
    "src/todo/late.py": "def x():\n    'Late.'\n",
    "src/todo/toml.py": "from todo import core\n\n\ndef read():\n    'Read.'\n    core.load('x')\n",
    "tests/test_core.py": "def test():\n    assert 'todo.late.x'\n",
}


def _tree(root: Path) -> None:
    for relative, text in FILES.items():
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text(text)


def _named(module) -> tuple[str, ...]:
    """The parts a module names in a string, by name."""
    return tuple(sorted({site.target for site in module.sites if site.named}))


def test_an_import_call_given_the_dotted_path_of_a_part_loads_it(tmp_path):
    _tree(tmp_path)
    found = extract_python(tmp_path, "src/todo")
    core = found.module("core")
    # a part's name in a table, a file name or a text loads nothing
    assert core.imports == ("commands", "plugins")
    assert _named(core) == ("commands", "plugins")
    assert found.module("toml").imports == ("core",) and _named(found.module("toml")) == ()


def test_a_load_by_name_is_of_the_deepest_part_the_path_is_in(tmp_path):
    _tree(tmp_path)
    (tmp_path / "src/todo/plugins/ai.py").write_text("def go():\n    'Go.'\n")
    (tmp_path / "src/todo/late.py").write_text("AI = __import__('todo.plugins.ai')\n")
    # with no nested part declared, the file is the part's own
    found = extract_python(tmp_path, "src/todo")
    assert found.module("plugins/ai") is None and found.module("late").imports == ("plugins",)
    found = extract_python(tmp_path, "src/todo", ["plugins/ai"])
    assert found.module("plugins/ai").path == "src/todo/plugins/ai.py"
    assert found.module("late").imports == ("plugins/ai",)
    assert _named(found.module("late")) == ("plugins/ai",)
    # a string that names the part around it names that part, and not what is nested in it
    assert _named(found.module("core")) == ("commands", "plugins")
    # one that goes deeper than any part is in the deepest part there is
    (tmp_path / "src/todo/late.py").write_text("AI = __import__('todo.plugins.ai.go.deeper')\n")
    found = extract_python(tmp_path, "src/todo", ["plugins/ai"])
    assert _named(found.module("late")) == ("plugins/ai",)


def test_a_part_loaded_by_name_has_exports_in_use_and_can_be_in_a_cycle(tmp_path):
    _tree(tmp_path)
    run = "from todo import core\n\n\ndef run():\n    'Run.'\n    core.load('x')\n"
    (tmp_path / "src/todo/commands/__init__.py").write_text(run)
    found = extract_python(tmp_path, "src/todo")
    uses = export_uses(tmp_path, "src/todo", ["tests"], found)
    assert uses[("plugins", "register")].parts and uses[("commands", "run")].parts
    assert not uses[("docs", "page")].parts
    # a test that names a part in a string uses nothing of it
    assert not uses[("late", "x")].parts and not uses[("late", "x")].tests
    declared = Bones({m.name: PartSpec(m.name, "x") for m in found.modules if m.name != ROOT})
    said = {f.code: f.message for f in structure_findings(found, declared)}
    assert said["cycle"] == "import cycle: commands, core"
    # the part a rule names as loading the members of a group uses nothing by doing so
    found = extract_python(tmp_path, "src/todo", loader_of={"plugins": "core"}.get)
    assert found.module("core").imports == ("commands",)


def test_the_message_says_loaded_by_name():
    parts = (
        Module(
            "core",
            "src/todo/core.py",
            (),
            ("plugins", "store"),
            sites=(
                Site("plugins", "src/todo/core.py", 4, named=True),
                Site("store", "src/todo/core.py", 1),
                Site("store", "src/todo/core.py", 9),
            ),
        ),
        Module("plugins", "src/todo/plugins", (), ()),
        Module("store", "src/todo/store.py", (), ()),
    )
    declared = Bones({name: PartSpec(name, "x") for name in ("core", "plugins", "store")})
    standing = pointers.breaks(AppMap(parts), declared, [])
    found = pointers.import_findings(pointers.Settled([], standing), declared)
    assert [(f.code, f.message, f.subject) for f in found] == [
        (
            "import-not-allowed",
            "core loads plugins by name, and core's uses does not name plugins "
            "(src/todo/core.py:4)",
            "core -> plugins",
        ),
        (
            "import-not-allowed",
            "core imports store, and core's uses does not name store (src/todo/core.py:1, 9)",
            "core -> store",
        ),
    ]


def test_a_part_that_may_use_what_it_names_breaks_nothing():
    core = Module(
        "core",
        "src/todo/core.py",
        (),
        ("plugins",),
        sites=(Site("plugins", "src/todo/core.py", 4, named=True, names=("todo.plugins.",)),),
    )
    parts = (core, Module("plugins", "src/todo/plugins", (), ()))
    declared = Bones(
        {"core": PartSpec("core", "x", ("plugins",)), "plugins": PartSpec("plugins", "x")}
    )
    assert pointers.breaks(AppMap(parts), declared, []) == []
    # what the other may use says nothing about this one
    turned = Bones({"core": PartSpec("core", "x"), "plugins": PartSpec("plugins", "x", ("core",))})
    found = pointers.breaks(AppMap(parts), turned, [])
    assert [(b.code, b.subject, b.names, b.named) for b in found] == [
        ("import-not-allowed", "core -> plugins", ("todo.plugins.",), True)
    ]
