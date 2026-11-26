from pathlib import Path

from seamful.appmap import ROOT, AppMap, Unreadable
from seamful.extract import extract
from seamful.extract.python import Use, export_uses, extract_python, private_reaches


def tree(root: Path, files: dict[str, str | bytes]) -> None:
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content)


STORE = '''
def add_task(title: str, done: bool = False) -> int:
    """Add a task and return its id.

    more"""
    raise NotImplementedError

def _hidden(): ...

class Store:
    def get(self, id: int) -> str:
        """Return a title."""
        return ""
    def _x(self): ...
'''


def test_modules_and_root(tmp_path):
    tree(
        tmp_path,
        {
            "src/todo/__init__.py": "",
            "src/todo/__main__.py": "def main():\n    'Run.'\n",
            "src/todo/store.py": "",
            "src/todo/render/__init__.py": "",
            "src/todo/_private.py": "",
        },
    )
    m = extract_python(tmp_path, "src/todo")
    assert [x.name for x in m.modules] == [ROOT, "render", "store"]
    assert m.module(ROOT).path == "src/todo"
    assert [s.name for s in m.module(ROOT).symbols] == ["main"]
    assert m.module("render").path == "src/todo/render"
    assert m.module("store").path == "src/todo/store.py"


def test_symbol_fields(tmp_path):
    tree(tmp_path, {"src/todo/store.py": STORE})
    s = {x.name: x for x in extract_python(tmp_path, "src/todo").module("store").symbols}
    assert set(s) == {"add_task", "Store", "Store.get"}
    assert s["add_task"].signature == "(title: str, done: bool = False) -> int"
    assert s["add_task"].doc == "Add a task and return its id." and s["add_task"].stub
    assert s["add_task"].kind == "function" and s["add_task"].line == 2
    assert s["Store.get"].signature == "(id: int) -> str" and not s["Store.get"].stub
    assert s["Store.get"].kind == "method"
    assert s["Store"].kind == "class" and s["Store"].signature == "" and not s["Store"].stub
    assert s["add_task"].file == "src/todo/store.py"


def test_annotated_class_fields(tmp_path):
    tree(
        tmp_path,
        {
            "src/todo/store.py": (
                "class Task:\n"
                "    'A task.'\n"
                "    title: str\n"
                "    done: bool = False\n"
                "    tags: list[str] = []\n"
                "    _private: int\n"
                "    plain = 1\n"
                "class _Hidden:\n"
                "    x: int\n"
            )
        },
    )
    symbols = extract_python(tmp_path, "src/todo").module("store").symbols
    fields = {s.name: s for s in symbols if s.kind == "field"}
    assert set(fields) == {"Task.title", "Task.done", "Task.tags"}
    assert fields["Task.title"].signature == ": str"
    assert fields["Task.done"].signature == ": bool"
    assert fields["Task.tags"].signature == ": list[str]"
    assert fields["Task.title"].doc == "" and not fields["Task.title"].stub
    assert fields["Task.title"].line == 3


def test_stub_forms(tmp_path):
    tree(
        tmp_path,
        {
            "src/todo/a.py": (
                "def bare():\n    raise NotImplementedError\n"
                "def called():\n    raise NotImplementedError()\n"
                "def message():\n    'Doc.'\n    raise NotImplementedError('later')\n"
                "def more():\n    x = 1\n    raise NotImplementedError\n"
                "def other():\n    raise ValueError\n"
                "def documented():\n    'Doc.'\n    raise NotImplementedError\n"
            )
        },
    )
    s = {x.name: x.stub for x in extract_python(tmp_path, "src/todo").module("a").symbols}
    # a message makes it deliberate: "this backend does not support X" is not unwritten code
    assert s == {"bare": True, "called": True, "message": False, "more": False, "other": False} | {
        "documented": True
    }


def test_a_package_exports_what_its_init_offers(tmp_path):
    tree(
        tmp_path,
        {
            "src/todo/render/__init__.py": (
                "from .table import table\n"
                "from todo.render.screen import Screen as Main\n"
                "from todo.store import add\n"
                "def show():\n    'Show.'\n"
            ),
            "src/todo/render/table.py": "def table():\n    'Table.'\ndef helper():\n    'Help.'\n",
            "src/todo/render/screen.py": (
                "class Screen:\n    'A screen.'\n    title: str\n"
                "    def draw(self) -> None:\n        'Draw.'\n        raise NotImplementedError\n"
            ),
            "src/todo/render/_util.py": "def util():\n    'Util.'\n",
            "src/todo/store.py": "def add():\n    'Add.'\n",
        },
    )
    syms = extract_python(tmp_path, "src/todo").module("render").symbols
    assert [(s.name, s.file) for s in syms] == [
        ("show", "src/todo/render/__init__.py"),
        ("Main", "src/todo/render/screen.py"),
        ("Main.title", "src/todo/render/screen.py"),
        ("Main.draw", "src/todo/render/screen.py"),
        ("table", "src/todo/render/table.py"),
    ]
    assert [s.stub for s in syms if s.name == "Main.draw"] == [True]


def test_what_init_does_not_offer_stays_inside(tmp_path):
    tree(
        tmp_path,
        {
            "src/todo/ui/__init__.py": "from .app import run\n",
            "src/todo/ui/app.py": "def run():\n    'Run.'\n",
            "src/todo/ui/screen.py": (
                "class Screen:\n    'A screen.'\n"
                "    def compose(self):\n        'Compose.'\n        raise NotImplementedError\n"
                "    def on_key(self):\n        raise NotImplementedError\n"
                "    def _hidden(self):\n        raise NotImplementedError\n"
            ),
        },
    )
    ui = extract_python(tmp_path, "src/todo").module("ui")
    assert [s.name for s in ui.symbols] == ["run"]
    assert [s.name for s in ui.unwritten] == ["Screen.compose", "Screen.on_key"]
    assert ui.functions == 3


def test_all_narrows_a_files_exports(tmp_path):
    tree(
        tmp_path,
        {
            "src/todo/a.py": (
                "__all__ = ['keep', 'Kept', 'missing', 'os']\n"
                "import os\n"
                "def keep():\n    'Keep.'\n"
                "def drop():\n    'Drop.'\n"
                "class Kept:\n    'Kept.'\n"
            ),
            "src/todo/b.py": "__all__: tuple[str, ...] = ('one',)\ndef one():\n    'One.'\n"
            "def two():\n    'Two.'\n",
            "src/todo/c.py": "__all__ = names()\ndef three():\n    'Three.'\n",
        },
    )
    m = extract_python(tmp_path, "src/todo")
    assert [s.name for s in m.module("a").symbols] == ["keep", "Kept"]
    assert [s.name for s in m.module("b").symbols] == ["one"]
    assert [s.name for s in m.module("c").symbols] == ["three"]
    assert m.module("a").functions == 2


def test_all_in_a_package_init(tmp_path):
    tree(
        tmp_path,
        {
            "src/todo/p/__init__.py": (
                "from .inner import a, b\nfrom todo.q import c\n__all__ = ['a', 'c', 'gone']\n"
            ),
            "src/todo/p/inner.py": "from .deeper import a\ndef b():\n    'B.'\n",
            "src/todo/p/deeper.py": "def a():\n    'A.'\n",
            "src/todo/q.py": "def c():\n    'C.'\n",
        },
    )
    syms = extract_python(tmp_path, "src/todo").module("p").symbols
    assert [(s.name, s.file) for s in syms] == [("a", "src/todo/p/deeper.py")]


def test_reformatting_changes_nothing(tmp_path):
    tree(tmp_path, {"src/todo/a.py": "def f(x:int,y:'str'=\"a\")->dict[str,int]:\n    'F.'\n"})
    first = extract_python(tmp_path, "src/todo").module("a").symbols[0].signature
    tree(
        tmp_path,
        {
            "src/todo/a.py": (
                "def f(\n    x: int,\n    y: 'str' = 'a',\n) -> dict[str, int]:\n    'F.'\n"
            )
        },
    )
    assert extract_python(tmp_path, "src/todo").module("a").symbols[0].signature == first


def test_imports_resolved_to_modules(tmp_path):
    tree(
        tmp_path,
        {
            "src/todo/a.py": (
                "from todo.b import x\nfrom . import c\nimport os\nfrom todo import a\n"
            ),
            "src/todo/b.py": "",
            "src/todo/c.py": "",
        },
    )
    assert extract_python(tmp_path, "src/todo").module("a").imports == ("b", "c")


def test_imports_from_inside_a_sub_package(tmp_path):
    tree(
        tmp_path,
        {
            "src/todo/render/__init__.py": "from .table import t\n",
            "src/todo/render/table.py": "from ..store import s\nimport todo.c.deep\n",
            "src/todo/store.py": "",
            "src/todo/c/__init__.py": "",
        },
    )
    assert extract_python(tmp_path, "src/todo").module("render").imports == ("c", "store")


def test_a_file_that_is_not_python_is_skipped_and_named(tmp_path):
    tree(
        tmp_path,
        {
            "src/todo/bad.py": "def x(:\n",
            "src/todo/bank/__init__.py": "def ok():\n    'Ok.'\n",
            "src/todo/bank/templates/t.py": "import sys\n\nfrom {package} import x\n",
            "src/todo/bank/binary.py": b"\xff\xfe\x00",
        },
    )
    found = extract_python(tmp_path, "src/todo")
    assert found.unreadable == (
        Unreadable("src/todo/bad.py", 1, "bad"),
        Unreadable("src/todo/bank/binary.py", None, "bank"),
        Unreadable("src/todo/bank/templates/t.py", 3, "bank"),
    )
    assert found.module("bad").symbols == () and found.module("bad").functions == 0
    assert [s.name for s in found.module("bank").symbols] == ["ok"]
    assert private_reaches(tmp_path, "src/todo") == []
    assert export_uses(tmp_path, "src/todo", [], found) == {
        ("bank", "ok"): Use(False, False, False)
    }


def test_deterministic(tmp_path):
    tree(
        tmp_path,
        {
            "src/todo/__main__.py": "from todo import store\ndef main():\n    'Run.'\n",
            "src/todo/store.py": STORE,
            "src/todo/cli.py": "from todo.store import add_task\n",
        },
    )
    first, second = extract_python(tmp_path, "src/todo"), extract_python(tmp_path, "src/todo")
    assert first == second
    assert str(tmp_path) not in repr(first)


def test_missing_package_root_is_empty_map(tmp_path):
    assert extract_python(tmp_path, "src/none").modules == ()


class FakeManifest:
    def __init__(self, layout: dict | None):
        self._layout = layout

    def layout(self):
        return self._layout


def test_extract_reads_the_layout(tmp_path):
    tree(tmp_path, {"src/todo/store.py": STORE})
    layout = {"language": "python", "module_root": "src/todo"}
    assert [m.name for m in extract(tmp_path, FakeManifest(layout)).modules] == ["store"]


def test_extract_without_layout_is_empty(tmp_path):
    tree(tmp_path, {"src/todo/store.py": STORE})
    assert extract(tmp_path, FakeManifest(None)) == AppMap(())


def test_signature_shapes(tmp_path):
    tree(
        tmp_path,
        {
            "src/todo/a.py": (
                "def f(a, /, b=1, *args: int, c: str = 'x', d, **kw) -> None: ...\n"
                "async def g(): ...\n"
                "class C:\n"
                "    def m(self, /, x): ...\n"
                "    @staticmethod\n"
                "    def s(x): ...\n"
                "    @classmethod\n"
                "    def k(cls, y=2): ...\n"
            )
        },
    )
    s = {x.name: x.signature for x in extract_python(tmp_path, "src/todo").module("a").symbols}
    assert s["f"] == "(a, /, b=1, *args: int, c: str = 'x', d, **kw) -> None"
    assert s["g"] == "async ()"
    assert s["C.m"] == "(x)" and s["C.s"] == "(x)" and s["C.k"] == "(y=2)"


# ---------- a part inside another part's folder ----------

NESTED = {
    "src/todo/__init__.py": "",
    "src/todo/plugins/__init__.py": "def load():\n    'Load.'\n",
    "src/todo/plugins/loose.py": "def tidy():\n    'Tidy.'\n",
    "src/todo/plugins/sync/__init__.py": "from .run import go\n",
    "src/todo/plugins/sync/run.py": (
        "from .. import loose\nfrom . import steps\n\n\ndef go():\n    'Go.'\n"
    ),
    "src/todo/plugins/sync/steps.py": "def step():\n    'Step.'\n",
    "src/todo/plugins/mail.py": "from todo.plugins.sync import go\n\n\ndef send():\n    'Send.'\n",
    "src/todo/store.py": "",
}


def _files(tmp_path, nested) -> dict[str, list[str]]:
    from seamful.extract.python import part_trees

    found: dict[str, list[str]] = {}
    for part, file, _, _ in part_trees(tmp_path, "src/todo", nested):
        found.setdefault(part, []).append(file.removeprefix("src/todo/"))
    return found


def test_without_nested_names_a_folder_is_one_part(tmp_path):
    tree(tmp_path, NESTED)
    found = extract_python(tmp_path, "src/todo")
    assert [m.name for m in found.modules] == [ROOT, "plugins", "store"]
    assert found.module("plugins").functions == 5 and found.module("plugins").imports == ()
    assert len(_files(tmp_path, [])["plugins"]) == 6


def test_a_nested_folder_is_a_part_of_its_own(tmp_path):
    tree(tmp_path, NESTED)
    found = extract_python(tmp_path, "src/todo", ["plugins/sync"])
    assert [m.name for m in found.modules] == [ROOT, "plugins", "plugins/sync", "store"]
    sync = found.module("plugins/sync")
    assert sync.path == "src/todo/plugins/sync" and sync.run is False
    assert [(s.name, s.file) for s in sync.symbols] == [("go", "src/todo/plugins/sync/run.py")]
    assert sync.functions == 2
    # a file belongs to the deepest part it is in
    assert _files(tmp_path, ["plugins/sync"]) == {
        ROOT: ["__init__.py"],
        "plugins": ["plugins/__init__.py", "plugins/loose.py", "plugins/mail.py"],
        "plugins/sync": [
            "plugins/sync/__init__.py",
            "plugins/sync/run.py",
            "plugins/sync/steps.py",
        ],
        "store": ["store.py"],
    }
    assert found.part_of("src/todo/plugins/sync/run.py") == "plugins/sync"
    assert found.part_of("src/todo/plugins/loose.py") == "plugins"


def test_a_nested_file_is_a_part_of_its_own(tmp_path):
    tree(tmp_path, NESTED)
    found = extract_python(tmp_path, "src/todo", ["plugins/mail"])
    assert [m.name for m in found.modules] == [ROOT, "plugins", "plugins/mail", "store"]
    mail = found.module("plugins/mail")
    assert mail.path == "src/todo/plugins/mail.py"
    assert [s.name for s in mail.symbols] == ["send"] and mail.functions == 1
    # what it imports of the folder around it is an import of the parent
    assert mail.imports == ("plugins",)
    assert _files(tmp_path, ["plugins/mail"])["plugins/mail"] == ["plugins/mail.py"]
    assert "plugins/mail.py" not in _files(tmp_path, ["plugins/mail"])["plugins"]


def test_the_parent_keeps_its_init_and_its_loose_files(tmp_path):
    tree(tmp_path, NESTED)
    nested = ["plugins/sync", "plugins/mail"]
    found = extract_python(tmp_path, "src/todo", nested)
    parent = found.module("plugins")
    assert parent.path == "src/todo/plugins"
    assert _files(tmp_path, nested)["plugins"] == ["plugins/__init__.py", "plugins/loose.py"]
    # it offers what its own __init__.py does, and counts its own functions only
    assert [s.name for s in parent.symbols] == ["load"]
    assert parent.functions == 2 and parent.imports == ()
    # a name that is declared and is not there is no part
    assert extract_python(tmp_path, "src/todo", [*nested, "plugins/gone"]) == found
    assert found == extract_python(tmp_path, "src/todo", reversed(nested))


def _imports_of(tmp_path, source: str, nested=("plugins/sync",)) -> list[tuple]:
    tree(tmp_path, NESTED | {"src/todo/cli.py": source})
    cli = extract_python(tmp_path, "src/todo", nested).module("cli")
    assert cli.imports == tuple(sorted({site.target for site in cli.sites}))
    return [(site.target, site.line, site.names) for site in cli.sites]


def test_an_import_of_a_nested_part_is_resolved_to_it(tmp_path):
    assert _imports_of(tmp_path, "from todo.plugins import sync\n") == [
        ("plugins/sync", 1, ("sync",))
    ]
    assert _imports_of(tmp_path, "from todo.plugins.sync import go\n") == [
        ("plugins/sync", 1, ("go",))
    ]
    assert _imports_of(tmp_path, "from todo.plugins.sync.run import go\n") == [
        ("plugins/sync", 1, ("go",))
    ]
    assert _imports_of(tmp_path, "import os\nimport todo.plugins.sync.steps\n") == [
        ("plugins/sync", 2, ("todo.plugins.sync.steps",))
    ]
    assert _imports_of(tmp_path, "from .plugins import sync as s\n") == [
        ("plugins/sync", 1, ("sync",))
    ]
    # not a part: the same import is one of the folder that holds it
    assert _imports_of(tmp_path, "from todo.plugins import sync\n", nested=()) == [
        ("plugins", 1, ("sync",))
    ]


def test_an_import_of_the_parent_is_resolved_to_the_parent(tmp_path):
    assert _imports_of(tmp_path, "from todo import plugins\n") == [("plugins", 1, ("plugins",))]
    assert _imports_of(tmp_path, "from todo.plugins import load\n") == [("plugins", 1, ("load",))]
    assert _imports_of(tmp_path, "from todo.plugins import loose\n") == [("plugins", 1, ("loose",))]
    assert _imports_of(tmp_path, "from todo.plugins.loose import tidy\n") == [
        ("plugins", 1, ("tidy",))
    ]
    assert _imports_of(tmp_path, "import todo.plugins\n") == [("plugins", 1, ("todo.plugins",))]
    # one statement that imports from both names each with what it takes
    assert _imports_of(tmp_path, "from todo.plugins import load, sync, loose\n") == [
        ("plugins", 1, ("load", "loose")),
        ("plugins/sync", 1, ("sync",)),
    ]


def test_a_nested_part_and_its_parent_import_each_other_like_any_two_parts(tmp_path):
    tree(tmp_path, NESTED)
    found = extract_python(tmp_path, "src/todo", ["plugins/sync"])
    # sync/run.py reads `from .. import loose`; its own `from . import steps` is no import
    assert found.module("plugins/sync").imports == ("plugins",)
    # mail.py, a loose file of the parent, reads `from todo.plugins.sync import go`
    parent = found.module("plugins")
    assert parent.imports == ("plugins/sync",)
    assert [(s.target, s.file, s.line) for s in parent.sites] == [
        ("plugins/sync", "src/todo/plugins/mail.py", 1)
    ]


def test_the_layout_reads_the_nested_names_from_the_bones(tmp_path):
    tree(tmp_path, NESTED)
    layout = FakeManifest({"language": "python", "module_root": "src/todo"})
    assert [m.name for m in extract(tmp_path, layout).modules] == [ROOT, "plugins", "store"]
    bones = (
        '[parts.plugins]\npurpose = "p"\n\n[parts."plugins/sync"]\npurpose = "s"\n\n'
        '[parts."out/side"]\npurpose = "o"\noutside = true\n'
    )
    tree(tmp_path, {".seamful/bones.toml": bones})
    assert [m.name for m in extract(tmp_path, layout).modules] == [
        ROOT,
        "plugins",
        "plugins/sync",
        "store",
    ]


def test_a_test_and_a_private_reach_name_the_deepest_part(tmp_path):
    from seamful.extract.python import tests_importing

    tree(
        tmp_path,
        NESTED
        | {
            "src/todo/plugins/sync/steps.py": "_SEEN = []\n",
            "src/todo/store.py": "from todo.plugins.sync.steps import _SEEN\n",
            "tests/test_sync.py": "from todo.plugins.sync import go\n",
            "tests/test_plugins.py": "from todo.plugins import load\n",
        },
    )
    nested = ["plugins/sync"]
    assert tests_importing(tmp_path, "src/todo", ["tests"], nested) == {
        "plugins": ["tests/test_plugins.py"],
        "plugins/sync": ["tests/test_sync.py"],
    }
    reaches = private_reaches(tmp_path, "src/todo", nested)
    assert [(r.source, r.target, r.name) for r in reaches] == [("store", "plugins/sync", "_SEEN")]
    assert [(r.source, r.target) for r in private_reaches(tmp_path, "src/todo")] == [
        ("store", "plugins")
    ]
    found = extract_python(tmp_path, "src/todo", nested)
    uses = export_uses(tmp_path, "src/todo", ["tests"], found, nested)
    assert uses[("plugins/sync", "go")] == Use(True, False, True)
    assert uses[("plugins", "load")] == Use(False, False, True)
