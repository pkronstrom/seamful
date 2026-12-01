import json
from pathlib import Path

import pytest
import tomlkit
from conftest import BONES, CONTRACT_TEST, FIX, INTERFACES, STUB, append, write

from seamful import gitops, nextstep

FILLED = STUB.replace("raise NotImplementedError", "return 1")
REPORT = '''from todo.store import add_task


def total() -> int:
    """Count the tasks."""
    return add_task("x")
'''
REMOVE = '''

def remove(id: int) -> None:
    """Remove a task."""
'''

DRIFT_STEP = (
    "The shape differs from what was agreed. Fix the code, or run "
    '`seamful agree "<label>"` if the change is intended.'
)
YES_STEP = (
    "The shape differs from what was agreed, and the change needs the person's yes. Fix the "
    "code, or show the person `seamful agree --dry-run`, get their yes, then run "
    '`seamful agree "<label>"`.'
)
DONE_STEP = (
    "Nothing outstanding in the shape. Run `seamful check --strict` for lint and tests, "
    "ask the person to try it, then take the next task from the tracker."
)


def subjects(root: Path) -> list[str]:
    return gitops.git(root, "log", "--format=%s").splitlines()


def codes(out: str) -> dict:
    return {f["code"]: f["severity"] for f in json.loads(out)["findings"]}


def test_agree_commits_the_shape(run, todo_project):
    root = todo_project.root
    code, out, _ = run("agree", "store", "--json")
    assert code == 0
    data = json.loads(out)
    assert data["label"] == "store" and data["findings"] == []
    assert data["commit"] == gitops.git(root, "rev-parse", "--short", "HEAD")
    assert subjects(root)[0] == "agree: store"
    assert gitops.is_clean(root)
    committed = gitops.show(root, "HEAD", INTERFACES)
    assert committed is not None and "add_task(title: str) -> int" in committed
    assert gitops.show(root, "HEAD", "tests/seams/test_store.py") == CONTRACT_TEST
    assert 'test = "tests/seams/test_store.py"' in gitops.show(root, "HEAD", BONES)


def test_right_after_agree_only_pending(run, todo_project):
    run("agree", "store")
    code, out, _ = run("check", "--json")
    assert code == 0
    assert codes(out) == {"stub-unfilled": "pending", "test-failed": "pending"}
    assert json.loads(out)["strict"] is False
    code, out, _ = run("check", "--strict", "--json")
    assert code == 1
    assert codes(out) == {"stub-unfilled": "fail", "test-failed": "fail"}
    assert json.loads(out)["strict"] is True


def test_a_failing_test_is_pending_only_while_a_stub_is_unfilled(run, todo_project):
    root = todo_project.root
    write(root, "src/todo/store.py", FILLED)
    write(root, "tests/test_wrong.py", "def test_wrong():\n    assert 1 == 2\n")
    run("agree", "store")
    code, out, _ = run("check", "--json")
    assert code == 1 and codes(out) == {"test-failed": "fail"}
    append(root, "src/todo/store.py", SCREEN)
    code, out, _ = run("check", "--json")
    assert code == 0 and codes(out) == {"stub-unfilled": "pending", "test-failed": "pending"}


SCREEN = '''

class _Screen:
    def compose(self) -> None:
        """Lay out the screen."""
        raise NotImplementedError
'''


def test_an_unexported_stub_is_still_unwritten(run, todo_project):
    write(todo_project.root, "src/todo/store.py", FILLED + SCREEN)
    run("agree", "store")
    data = json.loads(run("check", "--json")[1])
    stubs = [f["message"] for f in data["findings"] if f["code"] == "stub-unfilled"]
    assert stubs == ["store: _Screen.compose is not filled in"]


def test_filling_the_body_is_not_drift(run, todo_project):
    run("agree", "store")
    write(todo_project.root, "src/todo/store.py", FILLED)
    code, out, _ = run("check", "--json")
    assert code == 0 and codes(out) == {}
    assert run("check", "--strict")[0] == 0


def test_new_public_function_then_agreed(run, todo_project):
    run("agree", "store")
    append(todo_project.root, "src/todo/store.py", REMOVE)
    code, out, _ = run("check", "--json")
    assert code == 1 and codes(out)["shape-changed"] == "fail"
    assert "+ remove(id: int) -> None" in out
    assert run("agree", "remove")[0] == 0
    code, out, _ = run("check", "--json")
    assert code == 0 and "shape-changed" not in codes(out)


def test_changed_signature(run, todo_project):
    run("agree", "store")
    write(todo_project.root, "src/todo/store.py", STUB.replace("title: str", "title: str, n: int"))
    code, out, _ = run("check", "--json")
    assert code == 1 and codes(out)["shape-changed"] == "fail"


def test_hand_edited_shape_file(run, todo_project):
    run("agree", "store")
    append(todo_project.root, INTERFACES, "purge() -> None\n")
    code, out, _ = run("check", "--json")
    assert code == 1 and codes(out)["shape-changed"] == "fail"


def test_hand_edited_bones(run, todo_project):
    run("agree", "store")
    append(todo_project.root, BONES, "# a thought\n")
    code, out, _ = run("check", "--json")
    assert code == 1 and codes(out)["bones-changed"] == "fail"


def test_bones_not_agreed_yet(run, project):
    (project.root / BONES).unlink()
    gitops.git(project.root, "commit", "-q", "-am", "drop")
    write(project.root, BONES, '[parts.x]\npurpose = "X"\n')
    _, out, _ = run("check", "--json")
    found = json.loads(out)["findings"]
    assert [f["message"] for f in found if f["code"] == "bones-changed"] == ["not agreed yet"]


def test_new_part_needs_declaring_and_to_be_allowed(run, todo_project):
    root = todo_project.root
    run("agree", "store")
    write(root, "src/todo/report.py", REPORT)
    code, out, _ = run("check", "--json")
    assert code == 1 and codes(out)["undeclared-module"] == "fail"

    append(root, BONES, '\n[parts.report]\npurpose = "Reports"\n')
    code, out, _ = run("check", "--json")
    assert code == 1 and codes(out)["import-not-allowed"] == "fail"
    assert "undeclared-module" not in codes(out)
    # the entry point imports store too, and may import anything
    found = [f for f in json.loads(out)["findings"] if f["code"] == "import-not-allowed"]
    assert [(f["message"], f["subject"]) for f in found] == [
        (
            "report imports store, and report's uses does not name store (src/todo/report.py:1)",
            "report -> store",
        )
    ]

    append(root, BONES, 'uses = ["store"]\n')
    assert run("agree", "report")[0] == 0
    code, out, _ = run("check", "--json")
    assert code == 0 and "fail" not in codes(out).values()


def test_an_import_the_bones_accept_as_a_misfit_does_not_fail(run, todo_project):
    root = todo_project.root
    write(root, "src/todo/report.py", REPORT)
    append(root, BONES, '\n[parts.report]\npurpose = "Reports"\n')
    entry = '\n[[misfit]]\nkind = "import-not-allowed"\nabout = "report -> store"\n'
    append(root, BONES, entry)
    # an entry with no reason accepts nothing
    code, out, _ = run("agree", "report", "--json")
    assert code == 1 and [f["message"] for f in json.loads(out)["findings"]] == [
        "misfit import-not-allowed (report -> store) has no why",
        "report imports store, and report's uses does not name store (src/todo/report.py:1)",
    ]
    append(root, BONES, 'why = "report still counts by adding"\n')
    assert run("agree", "report")[0] == 0
    code, out, _ = run("check", "--json")
    data = json.loads(out)
    assert code == 0 and "import-not-allowed" not in codes(out)
    assert [(m["kind"], m["about"], m["part"], m["text"]) for m in data["misfits"]] == [
        (
            "import-not-allowed",
            "report -> store",
            "report",
            "uses store against the cutter (1 line)",
        )
    ]
    recorded = (root / ".seamful/shapes/pointers.txt").read_text().splitlines()
    assert (
        recorded[-1] == "misfit import-not-allowed report -> store: add_task (src/todo/report.py)"
    )
    # the import goes and the entry stays: it is stale
    write(root, "src/todo/report.py", REPORT.replace("from todo.store import add_task\n", ""))
    found = json.loads(run("check", "--json")[1])["findings"]
    assert [(f["severity"], f["message"]) for f in found if f["code"] == "misfit-stale"] == [
        ("warn", "misfit import-not-allowed (report -> store) no longer happens; remove the entry")
    ]


def test_declared_part_without_code(run, todo_project):
    root = todo_project.root
    run("agree", "store")
    append(root, BONES, '\n[parts.notes]\npurpose = "Keeps notes"\n')
    code, out, _ = run("check", "--json")
    assert code == 1 and codes(out)["module-missing"] == "fail"
    assert run("agree", "notes")[0] == 0
    assert (root / "src/todo/notes.py").read_text() == '"""Keeps notes"""\n'
    assert subjects(root)[0] == "agree: notes" and gitops.is_clean(root)
    assert "[notes]" in (root / INTERFACES).read_text()


@pytest.mark.parametrize("test_text", [None, "# nothing here yet\n"])
def test_agree_needs_the_test_a_part_names(run, todo_project, test_text):
    root = todo_project.root
    own_test = root / "tests/seams/test_store.py"
    if test_text is None:
        own_test.unlink()
    else:
        own_test.write_text(test_text)
    before = subjects(root)
    code, out, _ = run("agree", "store", "--json")
    assert code == 1 and codes(out)["seam-no-test"] == "fail"
    found = json.loads(out)["findings"]
    assert [f["path"] for f in found if f["code"] == "seam-no-test"] == [
        "tests/seams/test_store.py"
    ]
    assert json.loads(out)["commit"] is None
    assert subjects(root) == before
    assert not (root / INTERFACES).exists()


MAIL = '\n[parts.mail]\noutside = true\npurpose = "Sends mail."\n'


def test_agree_needs_the_test_an_outside_service_names(run, todo_project):
    root = todo_project.root
    append(root, BONES, 'uses = ["mail"]\n' + MAIL + 'test = "tests/test_mail.py"\n')
    code, out, _ = run("agree", "mail", "--json")
    assert code == 1 and codes(out)["seam-no-test"] == "fail"
    write(root, "tests/test_mail.py", "def test_mail():\n    pass\n")
    assert run("agree", "mail")[0] == 0


def test_agree_refuses_bones_that_do_not_hold(run, todo_project):
    root = todo_project.root
    append(root, BONES, '\n[parts.x]\noutside = true\npurpose = "X"\nuses = ["nope"]\n')
    before = subjects(root)
    code, out, _ = run("agree", "store", "--json")
    assert code == 1 and codes(out)["bones-invalid"] == "fail"
    assert [f["message"] for f in json.loads(out)["findings"]] == [
        "part x: uses names nope, which is not a declared part"
    ]
    assert subjects(root) == before


def test_agree_twice_has_nothing_to_agree(run, todo_project):
    assert run("agree", "store")[0] == 0
    code, _, err = run("agree", "again")
    assert code == 1 and "nothing to agree: the shape is unchanged" in err


def test_agree_needs_a_label(run, todo_project):
    code, _, err = run("agree")
    assert code == 1 and "agree needs a label" in err
    code, _, err = run("agree", "  ")
    assert code == 1 and err.startswith("error: ")


@pytest.mark.parametrize("command", [["check"], ["agree", "--dry-run"], ["map"]])
def test_a_file_that_does_not_parse_stops_no_command(run, todo_project, command):
    write(todo_project.root, "src/todo/store.py", "def add_task(:\n")
    code, out, err = run(*command, "--json")
    assert err == "" and "Traceback" not in out
    said = [f["message"] for f in json.loads(out)["findings"] if f["code"] == "unreadable"]
    assert said == [
        "src/todo/store.py is not valid Python (line 1) and was skipped: store's shape "
        "would leave it out"
    ]


def test_test_command_that_cannot_run(run, todo_project):
    document = tomlkit.parse(todo_project.manifest_path.read_text())
    for instance in document["instance"]:
        if "test" in instance["commands"]:
            instance["commands"]["test"] = ["no-such-binary"]
    todo_project.manifest_path.write_text(tomlkit.dumps(document))
    code, out, _ = run("check", "--json")
    assert code == 1 and codes(out)["check-failed"] == "fail"


def test_lint_command_failing(run, todo_project):
    document = tomlkit.parse(todo_project.manifest_path.read_text())
    document["instance"][0]["commands"]["lint"] = ["python", "-c", "raise SystemExit(3)"]
    todo_project.manifest_path.write_text(tomlkit.dumps(document))
    code, out, _ = run("check", "--json")
    assert code == 1 and codes(out)["check-failed"] == "fail"


def test_missing_scaffold_file(run, todo_project):
    run("agree", "store")
    (todo_project.root / "tests" / "test_entry.py").unlink()
    code, out, _ = run("check", "--json")
    assert code == 1 and codes(out)["file-missing"] == "fail"


def _next(run) -> dict:
    code, out, _ = run("map", "--json")
    assert code == 0
    return json.loads(out)["next"]


def test_next_on_a_fresh_project(run, project):
    step = _next(run)
    assert "seamful add" in step["step"] and step["tier"] == "planning"


def test_next_with_no_parts(run, project, monkeypatch):
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", str(FIX))
    run("add", "pylang", "--param", "package=todo")
    assert _next(run) == {
        "step": "Describe the parts in .seamful/bones.toml, write the stubs and the use-case "
        'tests, then run `seamful agree "<label>"`.',
        "tier": "planning",
    }


FIRST_STEP = (
    "Nothing is agreed yet. Run `seamful agree --dry-run`, fix what it says stops the "
    'agreement, show the person the shape, then run `seamful agree "<label>"`.'
)


def test_next_through_the_loop(run, todo_project):
    assert _next(run) == {"step": FIRST_STEP, "tier": "planning"}
    run("agree", "store")
    append(todo_project.root, "src/todo/store.py", "\n\ndef more() -> None:\n    'More.'\n")
    assert _next(run) == {"step": DRIFT_STEP, "tier": "planning"}
    run("agree", "more")
    assert _next(run) == {
        "step": "Fill the 1 function that is not written yet; run `seamful check` as you go.",
        "tier": "building",
    }
    write(todo_project.root, "src/todo/store.py", FILLED + "\n\ndef more() -> None:\n    'More.'\n")
    assert _next(run) == {"step": DONE_STEP, "tier": "planning"}
    # a change that needs the person's yes is shown to them before it is agreed
    entry = '\n[[misfit]]\nkind = "fused"\nabout = "store"\nwhy = "soon"\n'
    append(todo_project.root, BONES, entry)
    assert _next(run) == {"step": YES_STEP, "tier": "planning"}
    assert run("agree", "--dry-run")[1].splitlines()[-1].startswith("Needs the person's yes")
    run("agree", "a misfit")
    step = "1 thing does not fit yet: the list shrinks as features pass through, or by a round "
    assert _next(run) == {"step": f"{step}of its own. {DONE_STEP[34:]}", "tier": "planning"}
    assert nextstep._fit(3).startswith("3 things do not fit yet: the list shrinks")


def test_next_for_other_failures(run, todo_project):
    root = todo_project.root
    run("agree", "store")
    (root / "tests" / "test_entry.py").unlink()
    assert _next(run) == {"step": "Fix the failing checks: file-missing.", "tier": "building"}


def test_map_overview(run, todo_project):
    run("agree", "store")
    code, out, _ = run("map")
    assert code == 0
    assert out.splitlines()[:3] == [
        "Parts",
        "  part    what it is for                    lines",
        "  store   keeps the tasks (1 not written)       3   100%",
    ]
    assert "Shapes\n" in out
    assert INTERFACES in out and "current" in out
    assert "0 fail, 0 warn, 1 pending" in out
    assert "Next (building)" in out
    data = json.loads(run("map", "--json")[1])
    assert set(data) == {
        "project",
        "recipes",
        "modules",
        "groups",
        "agreements",
        "outside",
        "uses",
        "shapes",
        "ignored",
        "read_around",
        "outside_code",
        "unread_source",
        "outside_pointers",
        "findings",
        "misfits",
        "fits",
        "trend",
        "tighten",
        "rules",
        "seen",
        "missing_seams",
        "next",
        "weight",
    }
    assert data["project"] == "todo" and data["outside"] == []
    assert data["recipes"] == ["pylang@project", "pycli@project", "pystore@project"]
    assert data["shapes"] == [{"file": INTERFACES, "state": "current"}]
    store = next(m for m in data["modules"] if m["name"] == "store")
    assert store["path"] == "src/todo/store.py" and store["exports"] == 1
    assert store["unwritten"] == 1 and store["purpose"] == "Keeps the tasks"
    assert store["built_with"] == [] and store["keeps"] == []
    assert store["uses"] == [] and store["used_by"] == []
    assert store["test"] == "tests/seams/test_store.py" and store["test_exists"] is True


def test_map_with_an_outside_service(run, todo_project):
    root = todo_project.root
    write(root, "src/todo/report.py", '"""Reports."""\n')
    append(
        root,
        BONES,
        'uses = ["mail"]\n\n[parts.report]\npurpose = "Reports"\nuses = ["store", "mail"]\n'
        + MAIL
        + 'built_with = ["SMTP"]\n',
    )
    code, out, _ = run("map")
    assert code == 0
    assert "mail sends mail outside the app" in [" ".join(row.split()) for row in out.splitlines()]
    assert "⚑" not in out
    data = json.loads(run("map", "--json")[1])
    assert data["outside"] == [
        {
            "name": "mail",
            "purpose": "Sends mail.",
            "built_with": ["SMTP"],
            "keeps": [],
            "uses": [],
            "used_by": ["store", "report"],
            "part_of": [],
            "test": None,
            "test_exists": None,
        }
    ]


def test_map_shape_states(run, todo_project):
    data = json.loads(run("map", "--json")[1])
    assert data["shapes"] == [{"file": INTERFACES, "state": "not agreed yet"}]
    run("agree", "store")
    data = json.loads(run("map", "--json")[1])
    assert data["shapes"] == [{"file": INTERFACES, "state": "current"}]
    append(todo_project.root, "src/todo/store.py", REMOVE)
    data = json.loads(run("map", "--json")[1])
    assert data["shapes"] == [{"file": INTERFACES, "state": "changed"}]


def test_map_card(run, todo_project):
    run("agree", "store")
    code, out, _ = run("map", "store")
    assert code == 0
    assert out == (
        "store\n"
        "Keeps the tasks\n"
        "\n"
        "  BUILT WITH    plain code\n"
        "  WHERE         src/todo/store.py\n"
        "  SIZE          3 lines, 100% of the app\n"
        "  OFFERS        add_task(title: str) -> int    Add a task and return its id. "
        "(not written yet)\n"
        "  USED BY       the entry point\n"
        "  TESTS         tests/seams/test_store.py (its own)\n"
    )
    data = json.loads(run("map", "store", "--json")[1])
    assert data["name"] == "store" and data["purpose"] == "Keeps the tasks"
    assert data["outside"] is False and data["used_by"] == [] and "promises" not in data
    assert data["entry_point_uses_it"] is True
    assert data["test"] == "tests/seams/test_store.py" and data["test_exists"] is True


def test_map_does_not_run_the_recipes_commands(run, todo_project):
    run("agree", "store")
    document = tomlkit.parse(todo_project.manifest_path.read_text())
    for instance in document["instance"]:
        if "test" in instance.get("commands", {}):
            instance["commands"]["test"] = ["no-such-binary"]
    todo_project.manifest_path.write_text(tomlkit.dumps(document))
    data = json.loads(run("map", "--json")[1])
    assert "check-failed" not in {f["code"] for f in data["findings"]}


def test_agree_refuses_when_only_bodies_changed(run, todo_project):
    run("agree", "store")
    write(todo_project.root, "src/todo/store.py", FILLED)
    code, _, err = run("agree", "fill")
    assert code == 1 and "nothing to agree" in err


def test_map_card_shows_what_it_needs(run, todo_project):
    root = todo_project.root
    write(root, "src/todo/report.py", REPORT)
    append(root, BONES, '\n[parts.report]\npurpose = "Reports"\nuses = ["store", "mail"]\n' + MAIL)
    code, out, _ = run("map", "report")
    assert code == 0
    assert "  NEEDS         store, mail (outside)\n" in out
    assert "USED BY" not in out
    data = json.loads(run("map", "report", "--json")[1])
    assert data["needs"] == ["store", "mail"]
    assert data["test"] is None and data["tests"] == []
    append(root, BONES, 'uses = ["store"]\n')
    code, out, _ = run("map", "mail")
    assert out == (
        "mail\n"
        "Sends mail.\n"
        "\n"
        "  BUILT WITH    plain code\n"
        "  WHERE         outside the app\n"
        "  CALLS         store\n"
        "  USED BY       report\n"
    )
    assert json.loads(run("map", "store", "--json")[1])["used_by"] == ["report", "mail"]


def test_map_unknown_part(run, todo_project):
    code, _, err = run("map", "nope")
    assert code == 1 and "no part named 'nope'" in err


# ---------- a part names its own test ----------

DB = """uses = ["db"]

[parts.db]
purpose = "Keeps the rows"
test = "tests/test_db.py"
"""
DB_CODE = 'def keep(row: str) -> None:\n    """Keep a row."""\n'
A_TEST = "def test_it():\n    pass\n"


def test_a_part_names_its_own_test(run, todo_project):
    root = todo_project.root
    append(root, BONES, DB)
    write(root, "src/todo/db.py", DB_CODE)
    write(root, "src/todo/store.py", "from todo import db\n\n" + STUB + "\ndb.keep('x')\n")
    code, out, _ = run("agree", "db", "--json")
    found = [f for f in json.loads(out)["findings"] if f["code"] == "seam-no-test"]
    assert code == 1 and found == [
        {
            "code": "seam-no-test",
            "severity": "fail",
            "message": "db names the test tests/test_db.py, which does not exist",
            "path": "tests/test_db.py",
            "subject": "db",
        }
    ]
    card = json.loads(run("map", "db", "--json")[1])
    assert card["test"] == "tests/test_db.py" and card["test_exists"] is False
    assert "  TESTS         tests/test_db.py (its own, missing)\n" in run("map", "db")[1]
    write(root, "tests/test_db.py", A_TEST)
    module = next(m for m in json.loads(run("map", "--json")[1])["modules"] if m["name"] == "db")
    assert module["test"] == "tests/test_db.py" and module["test_exists"] is True
    assert "  TESTS         tests/test_db.py (its own)\n" in run("map", "db")[1]
    assert run("agree", "db")[0] == 0


def test_an_outside_service_names_its_own_test(run, todo_project):
    root = todo_project.root
    append(root, BONES, 'uses = ["mail"]\n' + MAIL + 'test = "tests/test_outbox.py"\n')
    code, out, _ = run("agree", "mail", "--json")
    paths = [f["path"] for f in json.loads(out)["findings"] if f["code"] == "seam-no-test"]
    assert code == 1 and paths == ["tests/test_outbox.py"]
    assert "  TESTS         tests/test_outbox.py (its own, missing)\n" in run("map", "mail")[1]
    write(root, "tests/test_outbox.py", A_TEST)
    assert run("agree", "mail")[0] == 0


def test_moving_a_parts_own_test_needs_no_yes(run, todo_project):
    root = todo_project.root
    assert run("agree", "store")[0] == 0
    write(root, "tests/test_store.py", A_TEST)
    bones = (root / BONES).read_text().replace("tests/seams/test_store.py", "tests/test_store.py")
    write(root, BONES, bones)
    code, out, _ = run("agree", "--dry-run", "--json")
    data = json.loads(out)
    assert code == 0 and data["needs_yes"] is False
    assert data["changes"] == [
        {"kind": "test-place", "text": "Other details of store changed: test."}
    ]


def test_a_plain_commit_of_the_bones_agrees_nothing(run, todo_project):
    root = todo_project.root
    assert run("agree", "store")[0] == 0
    append(root, BONES, '\n[parts.report]\npurpose = "Counts"\n')
    write(root, "src/todo/report.py", '"""Counts"""\n')
    gitops.git(root, "add", "-A")
    gitops.git(root, "commit", "-q", "-m", "feat: a report, by hand")
    code, out, _ = run("check", "--json")
    assert code == 1
    found = {f["code"]: f["message"] for f in json.loads(out)["findings"]}
    assert "+ [parts.report]" in found["bones-changed"]
    code, out, _ = run("agree", "--dry-run", "--json")
    assert "New part: report. Counts." in [c["text"] for c in json.loads(out)["changes"]]
    assert json.loads(out)["weight"]["before"]["parts"] == 1
    assert run("agree", "report")[0] == 0
    assert subjects(root)[0] == "agree: report"
    assert "bones-changed" not in codes(run("check", "--json")[1])
    assert "nothing to agree" in run("agree", "again")[2]


def test_a_plain_commit_of_a_shape_file_agrees_nothing(run, todo_project):
    root = todo_project.root
    assert run("agree", "store")[0] == 0
    append(root, "src/todo/store.py", REMOVE)
    from seamful import check, shapes

    reading = check.run_checks(todo_project, commands=False).reading
    produced = shapes.produce(todo_project, reading)[INTERFACES]
    write(root, INTERFACES, produced)
    gitops.git(root, "add", "-A")
    gitops.git(root, "commit", "-q", "-m", "feat: remove, with the shape by hand")
    code, out, _ = run("check", "--json")
    found = {f["code"]: f["message"] for f in json.loads(out)["findings"]}
    assert "+ remove(id: int) -> None" in found["shape-changed"]
    assert run("agree", "remove")[0] == 0
    assert subjects(root)[0] == "agree: remove"
    assert "shape-changed" not in codes(run("check", "--json")[1])


def test_before_the_first_agree_nothing_is_agreed(run, todo_project):
    root = todo_project.root
    assert not (root / INTERFACES).exists()
    assert "scaffold: record shapes" not in subjects(root)
    gitops.git(root, "add", "-A")
    gitops.git(root, "commit", "-q", "-m", "wip: everything, by hand")
    code, out, _ = run("check", "--json")
    found = [(f["code"], f["path"], f["message"]) for f in json.loads(out)["findings"]]
    assert ("bones-changed", BONES, "not agreed yet") in found
    assert ("shape-changed", INTERFACES, "not agreed yet") in found
    assert {c for c, _, _ in found if c in ("bones-changed", "shape-changed")} == {
        "bones-changed",
        "shape-changed",
    }
    assert len([1 for c, _, _ in found if c in ("bones-changed", "shape-changed")]) == 2
