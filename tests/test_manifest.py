from seamful import manifest
from seamful.manifest import Instance, Manifest


def _instance(name: str, **overrides) -> Instance:
    fields = {
        "id": f"{name}@project",
        "recipe": name,
        "source": "path",
        "digest": "sha256:abc",
        "params": {"package": "todo"},
        "bound": {},
        "files": [],
        "keys": [],
        "deps": [],
        "dev_deps": [],
        "commands": {},
        "layout": {},
        "shapes": [],
    }
    fields.update(overrides)
    return Instance(**fields)


def test_empty_manifest_loads(project):
    assert manifest.load(project).instances == []


def test_round_trip_every_field(project):
    full = _instance(
        "pycli",
        bound={"pylang": "pylang@project"},
        files=[{"path": "src/todo/__main__.py", "sha256": "123"}],
        keys=[{"file": "pyproject.toml", "key": "project.scripts.todo"}],
        deps=["typer"],
        dev_deps=["pytest", "ruff"],
        commands={"test": ["python", "-m", "pytest"]},
        layout={"language": "python", "module_root": "src/todo"},
        shapes=[
            {"name": "interfaces", "file": "interfaces.txt", "produce": "builtin:x"},
            {"name": "schema", "file": "schema.sql", "produce": ["python", "-m", "x"]},
        ],
        provides=["cli-entry"],
    )
    manifest.save(project, Manifest([_instance("pylang"), full]))
    loaded = manifest.load(project)
    assert loaded.instances == [_instance("pylang"), full]
    assert "version = 1" in project.manifest_path.read_text()


def test_commands_returns_every_instance_that_has_one():
    m = Manifest(
        [
            _instance("a", commands={"test": ["a"]}),
            _instance("b", commands={"lint": ["b"]}),
            _instance("c", commands={"test": ["c"]}),
        ]
    )
    assert m.commands("test") == [("a@project", ["a"]), ("c@project", ["c"])]
    assert m.commands("nothing") == []


def test_layout_of_the_instance_that_has_one():
    assert Manifest([_instance("a")]).layout() is None
    layout = {"language": "python", "module_root": "src/todo"}
    assert Manifest([_instance("a"), _instance("b", layout=layout)]).layout() == layout


def test_shapes_with_their_instance():
    shape = {"name": "interfaces", "file": "interfaces.txt", "produce": "builtin:x"}
    m = Manifest([_instance("a"), _instance("b", shapes=[shape])])
    assert m.shapes() == [("b@project", shape)]


def test_instance_for_kind_by_name_and_provides():
    m = Manifest([_instance("pylang", provides=["python"]), _instance("pycli")])
    assert m.instance_for_kind("pycli").id == "pycli@project"
    assert m.instance_for_kind("python").id == "pylang@project"
    assert m.instance_for_kind("rust") is None
