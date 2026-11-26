"""Less to write: a part has a test of its own only where it names one,
`map` takes a file's path, a card lists the tests, and a run reads each file once."""

import ast
import json

from conftest import BONES, STUB, append, invoke, write

REPORT = (
    "from todo.store import add_task\n\n\n"
    'def report() -> int:\n    """Report."""\n    return add_task("x")\n'
)
A_TEST = "def test_it():\n    pass\n"


def _codes(out: str) -> set[str]:
    return {f["code"] for f in json.loads(out)["findings"]}


def _two_parts(root) -> None:
    """`store` used by `report`, neither with a test of its own."""
    write(root, "src/todo/report.py", REPORT)
    write(
        root,
        BONES,
        '[parts.store]\npurpose = "Keeps the tasks"\n'
        '\n[parts.report]\npurpose = "Reports"\nuses = ["store"]\n',
    )
    (root / "tests/seams/test_store.py").unlink()


def test_a_part_others_use_needs_no_test(run, todo_project):
    _two_parts(todo_project.root)
    code, out, _ = run("agree", "--dry-run", "--json")
    assert code == 0 and not {"bones-invalid", "seam-no-test"} & _codes(out)
    assert run("agree", "two parts")[0] == 0


def test_an_outside_service_needs_no_test(run, todo_project):
    mail = '\n[parts.mail]\noutside = true\npurpose = "Sends mail"\n'
    append(todo_project.root, BONES, 'uses = ["mail"]\n' + mail)
    code, out, _ = run("agree", "--dry-run", "--json")
    assert code == 0 and not {"bones-invalid", "seam-no-test"} & _codes(out)
    card = run("map", "mail")[1]
    assert "USED BY       store\n" in card and "TESTS" not in card


def test_a_part_that_names_no_test_asks_for_none(run, todo_project):
    root = todo_project.root
    write(
        root, BONES, (root / BONES).read_text().replace('test = "tests/seams/test_store.py"\n', "")
    )
    (root / "tests/seams/test_store.py").unlink()
    assert run("agree", "store")[0] == 0
    assert json.loads(run("map", "store", "--json")[1])["test"] is None


def test_a_named_test_must_exist_and_hold_a_test(run, todo_project):
    root = todo_project.root
    (root / "tests/seams/test_store.py").unlink()
    code, out, _ = run("agree", "--dry-run", "--json")
    found = [f for f in json.loads(out)["findings"] if f["code"] == "seam-no-test"]
    assert code == 1 and found == [
        {
            "code": "seam-no-test",
            "severity": "fail",
            "message": "store names the test tests/seams/test_store.py, which does not exist",
            "path": "tests/seams/test_store.py",
            "subject": "store",
        }
    ]
    write(root, "tests/seams/test_store.py", "# nothing yet\n")
    found = json.loads(run("agree", "--dry-run", "--json")[1])["findings"]
    assert [f["message"] for f in found if f["code"] == "seam-no-test"] == [
        "store names the test tests/seams/test_store.py, which holds no `def test_`"
    ]


def test_the_layout_has_no_place_for_the_tests_of_parts(todo_project):
    from seamful import manifest

    assert "seam_tests" not in manifest.load(todo_project).layout()


def test_map_takes_the_path_of_a_file(run, todo_project):
    root = todo_project.root
    write(root, "src/todo/notes/__init__.py", "")
    write(root, "src/todo/notes/deep/inner.py", 'def note() -> None:\n    """Note."""\n')
    append(root, BONES, '\n[parts.notes]\npurpose = "Keeps notes"\n')
    assert run("map", "src/todo/store.py")[1] == run("map", "store")[1]
    assert run("map", "src/todo/notes/deep/inner.py")[1].startswith("notes\nKeeps notes\n")
    assert json.loads(run("map", "src/todo/notes", "--json")[1])["name"] == "notes"
    code, _, err = run("map", "src/todo/__main__.py")
    assert code == 1 and "src/todo/__main__.py is the entry point, which is no part" in err
    code, _, err = run("map", "tests/seams/test_store.py")
    assert code == 1 and "tests/seams/test_store.py is in no part" in err


def test_map_takes_a_path_from_the_root_or_from_the_folder_it_runs_in(run, todo_project):
    root = todo_project.root
    card = run("map", "store")[1]
    # from a folder below the root, a path from the root is no file there and is still found
    assert invoke(root / "src/todo", "map", "src/todo/store.py") == (0, card, "")
    assert invoke(root / "src/todo", "map", "store.py") == (0, card, "")
    assert invoke(root / "src", "map", "todo/store.py") == (0, card, "")
    # in a part by neither: the file that exists is the one named
    code, _, err = invoke(root / "tests", "map", "seams/test_store.py")
    assert code == 1 and "tests/seams/test_store.py is in no part" in err
    code, _, err = invoke(root / "src/todo", "map", "src/nothing.py")
    assert code == 1 and "src/nothing.py is in no part" in err
    code, _, err = invoke(root, "map", "../elsewhere.py")
    assert code == 1 and "../elsewhere.py is outside the project" in err


def test_a_card_lists_its_own_test_and_those_of_its_use_cases(run, todo_project):
    root = todo_project.root
    append(
        root,
        BONES,
        '\n[uses.add]\nstory = "I add a task."\nsteps = ["types: it"]\n'
        'through = ["store"]\n'
        '\n[uses.list]\nstory = "I list."\ntest = "tests/test_listing.py"\n',
    )
    write(root, "tests/uses/test_add.py", A_TEST)
    out = run("map", "store")[1]
    assert (
        "  TESTS         tests/seams/test_store.py (its own)\n"
        "                tests/uses/test_add.py (add)\n"
    ) in out
    assert "test_listing" not in out
    # then the test files that import the part, each once
    write(root, "tests/test_rules.py", "from todo.store import add_task\n")
    write(root, "tests/test_other.py", "import todo\n")
    assert (
        "  TESTS         tests/seams/test_store.py (its own)\n"
        "                tests/uses/test_add.py (add)\n"
        "                tests/test_rules.py (imports it)\n"
    ) in run("map", "store")[1] + "\n"
    data = json.loads(run("map", "store", "--json")[1])
    assert data["tests"] == [
        {"path": "tests/seams/test_store.py", "of": None, "exists": True},
        {"path": "tests/uses/test_add.py", "of": "add", "exists": True},
        {"path": "tests/test_rules.py", "of": "imports it", "exists": True},
    ]
    (root / "tests/uses/test_add.py").unlink()
    assert "                tests/uses/test_add.py (add, missing)\n" in run("map", "store")[1]


def test_a_run_parses_each_file_once(run, todo_project, monkeypatch):
    root = todo_project.root
    write(root, "src/todo/report.py", REPORT + "# read in this test only\n")
    write(root, "src/todo/store.py", STUB + "# changed in this test only\n")
    parsed: list[str] = []
    real = ast.parse

    def counting(source, filename="<unknown>", *args, **kwargs):
        parsed.append(filename)
        return real(source, filename, *args, **kwargs)

    monkeypatch.setattr(ast, "parse", counting)
    assert run("map")[0] == 0
    files = [name for name in parsed if name.endswith(".py")]
    assert "src/todo/report.py" in files and len(files) == len(set(files))
    # a file that changed is read again
    write(root, "src/todo/store.py", STUB + "# changed again in this test only\n")
    parsed.clear()
    assert run("map")[0] == 0
    assert parsed.count("src/todo/store.py") == 1


def test_a_card_cuts_a_long_signature_and_names_a_test_file_once(run, todo_project):
    root = todo_project.root
    long = ", ".join(f"argument_number_{i}: str = 'a default value'" for i in range(6))
    write(
        root, "src/todo/store.py", f'def add_task({long}) -> int:\n    """Add."""\n    return 1\n'
    )
    append(
        root,
        BONES,
        '\n[uses.add]\nstory = "I add."\nsteps = ["types: it"]\n'
        'through = ["store"]\ntest = "tests/test_both.py"\n'
        '\n[uses.list]\nstory = "I list."\nsteps = ["types: it"]\n'
        'through = ["store"]\ntest = "tests/test_both.py"\n',
    )
    write(root, "tests/test_both.py", A_TEST)
    out = run("map", "store")[1]
    offers = next(line for line in out.splitlines() if "OFFERS" in line)
    assert offers.endswith("…    Add.") and len(offers) < 100
    assert "              tests/test_both.py (add, list)\n" in out
    card = json.loads(run("map", "store", "--json")[1])
    assert card["offers"][0]["line"].endswith("-> int") and len(card["tests"]) == 3
