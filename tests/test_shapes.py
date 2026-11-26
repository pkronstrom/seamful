import json
import subprocess
import sys
from pathlib import Path

import pytest

from seamful import bones, gitops, manifest, shapes
from seamful.appmap import ROOT, AppMap, Module, Symbol
from seamful.errors import SeamfulError
from seamful.extract.python import extract_python
from seamful.manifest import Instance, Manifest

LAYOUT = {"language": "python", "module_root": "src/todo"}
INTERFACES = {
    "name": "interfaces",
    "file": "interfaces.txt",
    "produce": "builtin:python-interfaces",
}


def _read(project, found) -> shapes.Reading:
    return shapes.read(project, found, bones.load(project))


def sym(name, kind, signature="", doc="Doc.", stub=False):
    return Symbol(name, kind, signature, doc, stub, "src/todo/x.py", 1)


SMALL = AppMap(
    (
        Module(ROOT, "src/todo", (sym("main", "function", "() -> None"),), ()),
        Module(
            "store",
            "src/todo/store.py",
            (
                sym("Store", "class"),
                sym("Store.get", "method", "(id: int) -> str", stub=True),
                sym("Task", "class"),
                sym("Task.title", "field", ": str", doc=""),
                sym("Task.done", "field", ": bool", doc=""),
                sym("add_task", "function", "(title: str) -> int"),
            ),
            (),
        ),
        Module("empty", "src/todo/empty.py", (), ()),
    )
)

EXPECTED = """\
# Produced by seamful from the code. Changes only through `seamful agree`.

[(root)]
main() -> None

[empty]

[store]
Store.get(id: int) -> str
Task.done: bool
Task.title: str
add_task(title: str) -> int
class Store
class Task
"""


def test_interfaces_text_exact():
    assert shapes.interfaces_text(SMALL) == EXPECTED


def test_interfaces_text_ignores_the_order_symbols_come_in():
    shuffled = AppMap(
        tuple(
            Module(m.name, m.path, tuple(reversed(m.symbols)), ()) for m in reversed(SMALL.modules)
        )
    )
    assert shapes.interfaces_text(shuffled) == EXPECTED


def test_async_function_line():
    m = AppMap((Module("a", "src/todo/a.py", (sym("go", "function", "async (n: int)"),), ()),))
    assert "async go(n: int)\n" in shapes.interfaces_text(m)


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_moving_or_filling_a_function_changes_nothing(tmp_path):
    first = (
        "def add_task(title: str) -> int:\n    'Add a task.'\n    raise NotImplementedError\n\n"
        "def count() -> int:\n    'Count.'\n    raise NotImplementedError\n"
    )
    second = (
        "def count() -> int:\n    'How many there are.'\n    return 0\n\n"
        "def add_task(title: str) -> int:\n    'Add.'\n    return 1\n"
    )
    _write(tmp_path, "src/todo/store.py", first)
    before = shapes.interfaces_text(extract_python(tmp_path, "src/todo"))
    _write(tmp_path, "src/todo/store.py", second)
    assert shapes.interfaces_text(extract_python(tmp_path, "src/todo")) == before


def _instance(shape_tables: list[dict]) -> Instance:
    return Instance(
        id="pylang@project",
        recipe="pylang",
        source="path",
        digest="",
        params={"package": "todo"},
        bound={},
        files=[],
        keys=[],
        deps=[],
        dev_deps=[],
        commands={},
        layout=LAYOUT,
        shapes=shape_tables,
    )


def _commit_all(root: Path, message: str) -> None:
    subprocess.run(["git", "add", "-A"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-q", "-m", message], cwd=root, check=True)


STORE = "def add_task(title: str) -> int:\n    'Add a task.'\n    raise NotImplementedError\n"


@pytest.fixture
def store_project(project):
    manifest.save(project, Manifest([_instance([INTERFACES])]))
    _write(project.root, "src/todo/store.py", STORE)
    _commit_all(project.root, "skeleton")
    return project


def test_shape_findings_lifecycle(store_project):
    project = store_project
    found = manifest.load(project)
    path = ".seamful/shapes/interfaces.txt"

    before = shapes.changed_findings(shapes.compare(project, _read(project, found)))
    assert [(f.code, f.severity, f.path) for f in before] == [("shape-changed", "fail", path)]
    assert "not agreed yet" in before[0].message

    produced = shapes.produce(project, _read(project, found))
    assert list(produced) == [path] and "add_task(title: str) -> int\n" in produced[path]
    _write(project.root, path, produced[path])
    _commit_all(project.root, "agree: store")
    assert gitops.show_agreed(project.root, path) == produced[path]
    assert shapes.changed_findings(shapes.compare(project, _read(project, found))) == []

    _write(
        project.root,
        "src/todo/store.py",
        STORE + "\ndef remove(id: int) -> None:\n    'Remove a task.'\n",
    )
    added = shapes.changed_findings(shapes.compare(project, _read(project, found)))
    assert [f.code for f in added] == ["shape-changed"]
    assert "+ remove(id: int) -> None" in added[0].message
    assert "not agreed yet" not in added[0].message

    _write(project.root, "src/todo/store.py", STORE)
    assert shapes.changed_findings(shapes.compare(project, _read(project, found))) == []
    _write(project.root, path, produced[path] + "extra() -> None\n")
    edited = shapes.changed_findings(shapes.compare(project, _read(project, found)))
    assert [f.code for f in edited] == ["shape-changed"]
    assert "+ extra() -> None" in edited[0].message


def test_changed_lines_are_capped_at_ten(store_project):
    project = store_project
    found = manifest.load(project)
    path = ".seamful/shapes/interfaces.txt"
    _write(project.root, path, shapes.produce(project, _read(project, found))[path])
    _commit_all(project.root, "agree: store")
    many = "".join(f"\ndef f{i}() -> None:\n    'F.'\n" for i in range(15))
    _write(project.root, "src/todo/store.py", STORE + many)
    message = shapes.changed_findings(shapes.compare(project, _read(project, found)))[0].message
    assert message.count("\n    + ") == 10 and "5 more" in message


def test_command_producer(project):
    script = "print('table tasks')"
    shape = {
        "name": "schema",
        "file": "schema.sql",
        "produce": [sys.executable, "-c", script],
    }
    found = Manifest([_instance([shape])])
    assert shapes.produce(project, _read(project, found)) == {
        ".seamful/shapes/schema.sql": "table tasks\n"
    }


def test_failing_command_producer_is_an_error(project):
    failing = [sys.executable, "-c", "import sys; sys.exit('no schema')"]
    found = Manifest([_instance([{"name": "schema", "file": "s.sql", "produce": failing}])])
    with pytest.raises(SeamfulError, match="shape schema") as raised:
        shapes.produce(project, _read(project, found))
    assert "no schema" in str(raised.value)


def test_missing_command_producer_is_an_error(project):
    missing = ["no-such-binary-anywhere"]
    found = Manifest([_instance([{"name": "schema", "file": "s.sql", "produce": missing}])])
    with pytest.raises(SeamfulError, match="shape schema.*no-such-binary-anywhere"):
        shapes.produce(project, _read(project, found))


def test_unknown_builtin_is_an_error(project):
    found = Manifest([_instance([{"name": "x", "file": "x.txt", "produce": "builtin:nope"}])])
    with pytest.raises(SeamfulError, match="builtin:nope"):
        shapes.produce(project, _read(project, found))


LOCAL_RECIPE = """\
name = "notes-sql"
role = "capability"
needs = ["pylang"]

[params]
module = { about = "the part that owns the schema" }

[[shape]]
name = "schema"
file = "schema.sql"
produce = "builtin:file:src/{package}/{module}.sql"
"""


def test_a_local_recipe_records_an_authored_file_as_a_shape(run, todo_project):
    root = todo_project.root
    assert run("agree", "store")[0] == 0
    recipe = todo_project.local_recipes_dir / "notes-sql"
    recipe.mkdir(parents=True)
    (recipe / "recipe.toml").write_text(LOCAL_RECIPE)
    gitops.commit_all(root, "chore: a local recipe")
    assert run("add", "notes-sql", "--param", "module=store")[0] == 0
    shape = root / ".seamful/shapes/schema.sql"
    assert not shape.exists()

    # the authored file is the source: without it there is no shape to agree
    code, out, _ = run("check", "--json")
    found = [
        (f["code"], f["severity"], f["path"], f["message"]) for f in json.loads(out)["findings"]
    ]
    missing = (
        "shape-source-missing",
        "fail",
        ".seamful/shapes/schema.sql",
        "its source src/todo/store.sql does not exist",
    )
    assert code == 1 and missing in found
    assert "shape-changed" not in {f[0] for f in found}
    assert (
        "shape-source-missing: .seamful/shapes/schema.sql: "
        "its source src/todo/store.sql does not exist"
    ) in run("check")[1]
    assert "  .seamful/shapes/schema.sql       no source\n" in run("map")[1]
    shapes_now = json.loads(run("map", "--json")[1])["shapes"]
    assert {"file": ".seamful/shapes/schema.sql", "state": "no source"} in shapes_now
    code, out, _ = run("agree", "a schema", "--json")
    assert code == 1 and json.loads(out)["commit"] is None
    assert "shape-source-missing" in {f["code"] for f in json.loads(out)["findings"]}
    assert not shape.exists()
    code, out, _ = run("agree", "--dry-run")
    assert code == 1 and "shape-source-missing" in out

    (root / "src/todo/store.sql").write_text("CREATE TABLE tasks (id INTEGER PRIMARY KEY);\n")
    code, out, _ = run("check", "--json")
    found = [(f["code"], f["path"], f["message"]) for f in json.loads(out)["findings"]]
    assert code == 1 and ("shape-changed", ".seamful/shapes/schema.sql", "not agreed yet") in found
    code, out, _ = run("agree", "--dry-run")
    assert code == 0 and "+ CREATE TABLE tasks (id INTEGER PRIMARY KEY);" in out
    assert run("agree", "tasks table")[0] == 0
    assert "CREATE TABLE tasks" in shape.read_text()
    assert run("check")[0] == 0
