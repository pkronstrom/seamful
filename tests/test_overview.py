import json

from conftest import BONES, append, write

from seamful import gitops, overview

REPORT = '''from todo.store import add_task


def total() -> int:
    """Count the tasks."""
    return add_task("x")
'''
WITH_REPORT = """
[parts.store]
purpose = "Keeps the tasks"
keeps = { tasks = "a JSON file" }
test = "tests/seams/test_store.py"

[parts.report]
purpose = "Reports"
uses = ["store", "postmark"]
built_with = ["Jinja"]

[parts.postmark]
outside = true
purpose = "Sends one mail per day"
test = "tests/seams/test_postmark.py"

[uses.daily-mail]
story = "I get a mail with the count."
trigger = "every morning"
stores = ["tasks"]
through = ["report"]
"""
MAIL_TEST = "def test_mail():\n    assert True\n"


def _module(data, name):
    return next(m for m in data["modules"] if m["name"] == name)


def _with_report(root):
    write(root, "src/todo/report.py", REPORT)
    write(root, BONES, WITH_REPORT)
    write(root, "tests/seams/test_postmark.py", MAIL_TEST)
    write(root, "tests/uses/test_daily_mail.py", MAIL_TEST)


def test_module_fields(run, todo_project):
    root = todo_project.root
    run("agree", "store")
    _with_report(root)
    run("agree", "report")
    data = overview.build(todo_project)
    store = _module(data, "store")
    assert store["symbols"] == [
        {
            "name": "add_task",
            "kind": "function",
            "signature": "(title: str) -> int",
            "doc": "Add a task and return its id.",
            "stub": True,
        }
    ]
    assert store["declared"] and store["drift"] is None and store["imports"] == []
    assert store["keeps"] == ["tasks"] and store["run"] is False
    for gone in ("area", "runs_in", "public", "contract", "via", "trust_boundary"):
        assert gone not in store
    report = _module(data, "report")
    assert report["imports"] == ["store"]
    assert report["built_with"] == ["Jinja"] and report["started_by"] == []
    assert report["exports"] == 1 and report["keeps"] == []
    assert report["symbols"][0]["stub"] is False
    assert data["modules"][0]["name"] == "(root)" and data["modules"][0]["declared"]
    assert data["undeclared_imports"] == [] and data["error"] is None and data["ref"] is None
    assert "seams" not in data


def test_used_by_and_uses(run, todo_project):
    _with_report(todo_project.root)
    data = overview.build(todo_project)
    store = _module(data, "store")
    assert store["used_by"] == ["report"] and store["uses"] == []
    assert store["test"] == "tests/seams/test_store.py" and store["test_exists"] is True
    report = _module(data, "report")
    assert report["used_by"] == [] and report["uses"] == ["store", "postmark"]
    assert report["test"] is None and report["test_exists"] is None
    root = _module(data, "(root)")
    assert root["used_by"] == [] and root["uses"] == [] and root["test"] is None
    assert root["purpose"] is None


def test_outside(run, todo_project):
    _with_report(todo_project.root)
    data = overview.build(todo_project)
    assert data["outside"] == [
        {
            "name": "postmark",
            "purpose": "Sends one mail per day",
            "built_with": [],
            "keeps": [],
            "uses": [],
            "used_by": ["report"],
            "part_of": ["daily-mail"],
            "test": "tests/seams/test_postmark.py",
            "test_exists": True,
        }
    ]
    # an outside part has no code: it is no row among the parts with code
    assert "postmark" not in [m["name"] for m in data["modules"]]


def test_what_serves_a_use_case_and_what_the_app_keeps(run, todo_project):
    """A part serves a use case named in its `through`, and so does what that part
    reaches: what it imports, and the outside part its `uses` names."""
    _with_report(todo_project.root)
    data = overview.build(todo_project)
    assert data["uses"] == [
        {
            "name": "daily-mail",
            "story": "I get a mail with the count.",
            "trigger": "every morning",
            "steps": [],
            "stores": ["tasks"],
            "through": ["report"],
            "later": False,
            "served_by": ["postmark", "report", "store"],
            "enters": [],
            "test": "tests/uses/test_daily_mail.py",
            "test_exists": True,
        }
    ]
    assert [_module(data, name)["part_of"] for name in ("(root)", "store", "report")] == [
        [],
        ["daily-mail"],
        ["daily-mail"],
    ]
    assert data["data"] == [
        {"name": "tasks", "owner": "store", "stored_in": "a JSON file", "also_written_by": []}
    ]
    assert data["described"] is True and data["fits"] == {"parts": 2, "of": 2}


def test_who_else_writes_stored_data(run, todo_project):
    root = todo_project.root
    _with_report(root)
    write(root, "src/todo/report.py", REPORT + "    # seam: writes tasks\n")
    append(
        root,
        BONES,
        '\n[[misfit]]\nkind = "second-writer"\nabout = "tasks: postmark"\nwhy = "It files."\n',
    )
    data = overview.build(todo_project)
    assert data["data"][0]["also_written_by"] == ["postmark", "report"]
    assert [f["subject"] for f in data["findings"] if f["code"] == "second-writer"] == [
        "tasks: report"
    ]
    assert [(m["kind"], m["about"], m["text"]) for m in data["misfits"]] == [
        ("second-writer", "tasks: postmark", "also written by postmark, outside the app")
    ]


def test_what_starts_a_part_is_the_commands_of_the_entry_points(run, todo_project):
    root = todo_project.root
    _with_report(root)
    scripts = "[project.scripts]\n"
    text = (root / "pyproject.toml").read_text()
    write(root, "pyproject.toml", text.replace(scripts, scripts + 'tally = "todo.report:total"\n'))
    data = overview.build(todo_project)
    assert _module(data, "report")["started_by"] == ["the tally command"]
    assert _module(data, "store")["started_by"] == []


def test_contract_test_not_written_yet(run, todo_project):
    (todo_project.root / "tests/seams/test_store.py").unlink()
    store = _module(overview.build(todo_project), "store")
    assert store["test"] == "tests/seams/test_store.py" and store["test_exists"] is False


def test_entry_uses_what_the_entry_point_imports(run, todo_project):
    root = todo_project.root
    _with_report(root)
    assert overview.build(todo_project)["entry_uses"] == ["store"]
    main = root / "src/todo/__main__.py"
    write(root, "src/todo/__main__.py", "from todo.report import total\n" + main.read_text())
    assert overview.build(todo_project)["entry_uses"] == ["report", "store"]


def test_project_is_the_package_name(run, todo_project):
    assert overview.build(todo_project)["project"] == "todo"


def test_project_without_a_package_is_the_folder_name(run, project):
    assert overview.build(project)["project"] == project.root.name


def test_symbols_are_sorted_by_name(run, todo_project):
    write(
        todo_project.root,
        "src/todo/store.py",
        'def zeta() -> None:\n    """Z."""\n\n\nclass Task:\n    """A task."""\n\n'
        '    title: str\n\n    def done(self) -> bool:\n        """Done?"""\n',
    )
    names = [s["name"] for s in _module(overview.build(todo_project), "store")["symbols"]]
    assert names == ["Task", "Task.done", "Task.title", "zeta"]


def test_drift(run, todo_project):
    root = todo_project.root
    run("agree", "store")
    write(root, "src/todo/report.py", REPORT)
    append(root, BONES, '\n[parts.notes]\npurpose = "Keeps notes"\n')
    data = overview.build(todo_project)
    assert _module(data, "report")["drift"] == "undeclared"
    assert _module(data, "report")["declared"] is False
    assert _module(data, "notes")["drift"] == "missing"
    assert _module(data, "store")["drift"] is None
    assert data["undeclared_imports"] == [{"from": "report", "to": "store"}]
    assert _module(data, "report")["used_by"] == [] and _module(data, "report")["test"] is None


def test_shape_state_and_changes(run, todo_project):
    root = todo_project.root
    data = overview.build(todo_project)
    assert data["shapes"][0]["state"] == "not agreed yet"
    run("agree", "store")
    data = overview.build(todo_project)
    shape = data["shapes"][0]
    assert shape["state"] == "current" and shape["changes"] == []
    append(root, "src/todo/store.py", '\n\ndef purge() -> None:\n    """Purge."""\n')
    shape = overview.build(todo_project)["shapes"][0]
    assert shape["state"] == "changed" and shape["changes"] == ["+ purge() -> None"]


def test_agreements_oldest_first(run, todo_project):
    root = todo_project.root
    assert overview.build(todo_project)["agreements"] == []
    run("agree", "store")
    _with_report(root)
    run("agree", "report")
    found = overview.build(todo_project)["agreements"]
    assert [a["label"] for a in found] == ["store", "report"]
    assert found[1]["commit"] == gitops.git(root, "rev-parse", "--short", "HEAD")
    assert found[0]["files"] == 2  # the shape, and the bones
    assert found[1]["files"] == 2


def test_at_an_earlier_agreement(run, todo_project):
    root = todo_project.root
    run("agree", "store")
    first = gitops.git(root, "rev-parse", "--short", "HEAD")
    _with_report(root)
    run("agree", "report")
    write(root, "src/todo/store.py", "def broken(:\n")
    data = overview.build(todo_project, at=first)
    assert data["ref"] == first and data["project"] == "todo"
    assert "report" not in {m["name"] for m in data["modules"]}
    assert [a["label"] for a in data["agreements"]] == ["store"]
    assert data["findings"] == [] and data["next"] is None and data["error"] is None
    assert data["shapes"][0]["state"] == "current"
    assert not any(line.startswith("??") for line in gitops.git(root, "status", "--porcelain"))


def test_a_tree_that_cannot_be_read_falls_back_to_the_bones(run, todo_project):
    write(todo_project.root, "src/todo/store/__init__.py", "")
    data = overview.build(todo_project)
    assert "two parts are named store" in data["error"]
    assert _module(data, "store")["purpose"] == "Keeps the tasks"
    assert _module(data, "store")["drift"] is None
    assert data["findings"] == [] and data["next"] is None
    # with no code read, nothing says what the entry point uses
    assert data["entry_uses"] == [] and data["weight"] is None


def test_a_file_that_is_not_python_is_skipped_and_reported_once(run, todo_project):
    root = todo_project.root
    run("agree", "store")
    write(root, "src/todo/store.py", (root / "src/todo/store.py").read_text())
    template = "import sys\n\nfrom {package}.__main__ import main\n\n\ndef test():\n    pass\n"
    write(root, "src/todo/bank/templates/test_entry.py", template)
    write(root, "src/todo/bank/kept.py", 'def kept() -> int:\n    """Kept."""\n    return 1\n')
    data = overview.build(todo_project)
    assert data["error"] is None
    bank = _module(data, "bank")
    assert (bank["exports"], bank["functions"], bank["lines"]) == (0, 1, 3)
    unreadable = [f for f in data["findings"] if f["code"] == "unreadable"]
    assert unreadable == [
        {
            "code": "unreadable",
            "severity": "fail",
            "message": "src/todo/bank/templates/test_entry.py is not valid Python (line 3) "
            "and was skipped: bank's shape would leave it out",
            "path": None,
            "subject": "src/todo/bank/templates/test_entry.py",
        }
    ]
    code, out, _ = run("check")
    assert out.count("is not valid Python (line 3) and was skipped") == 1


def test_export(repo):
    (repo / "a.txt").write_text("one")
    gitops.commit(repo, ["a.txt"], "chore: a")
    (repo / "a.txt").write_text("two")
    dest = repo.parent / "out"
    dest.mkdir()
    gitops.export(repo, "HEAD", dest)
    assert (dest / "a.txt").read_text() == "one"


def test_how_big_each_part_is(run, todo_project):
    root = todo_project.root
    append(root, BONES, '\n[parts.report]\npurpose = "Reports"\n\n[parts.notes]\npurpose = "x"\n')
    write(root, "src/todo/report/__init__.py", '"""Reports."""\n\n\nimport os\n')
    write(root, "src/todo/report/daily.py", "a = 1\n\nb = 2\n   \nc = 3\n" + "d = 4\n" * 11)
    write(root, "src/todo/report/_private.py", "x = 1\n")
    data = overview.build(todo_project)
    report, store, notes = (_module(data, name) for name in ("report", "store", "notes"))
    assert (store["lines"], store["files"]) == (3, 1)
    assert store["largest_file"] == {"path": "src/todo/store.py", "lines": 3}
    assert (report["lines"], report["files"]) == (17, 3)
    assert report["largest_file"] == {"path": "src/todo/report/daily.py", "lines": 14}
    assert (report["share"], store["share"]) == (85, 15)
    assert (notes["lines"], notes["share"], notes["files"], notes["largest_file"]) == (
        0,
        0,
        0,
        None,
    )
    entry = _module(data, "(root)")
    assert entry["share"] is None and entry["largest_file"]["path"] == "src/todo/__main__.py"
    assert entry["lines"] + report["lines"] + store["lines"] == data["weight"]["lines"]
    mapped = json.loads(run("map", "--json")[1])["modules"]
    assert [(m["name"], m["lines"], m["share"]) for m in mapped][1:] == [
        ("store", 3, 15),
        ("report", 17, 85),
        ("notes", 0, 0),
    ]
