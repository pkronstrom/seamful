"""Use cases in the bones: parsed, checked against the bones, shown, and agreed."""

import json

import pytest
from conftest import BONES, ENTRY, append, write

from seamful import bones, overview
from seamful.bones import Bones, PartSpec, UseSpec

# the first line goes into `[parts.store]`, the last table of the fixture's bones
USE = """keeps = { tasks = "a file" }

[uses.add-task]
story = "I add a task and see its number."
steps = ["types: todo add milk", "sees: 1"]
stores = ["tasks"]
"""
USE_TEST = "from todo.store import add_task\n\n\ndef test_add():\n    assert add_task\n"
# where the use case enters the code
ENTERED = ENTRY.replace(") -> int:\n", ") -> int:  # seam: use add-task\n")


def _codes(findings) -> dict[str, str]:
    return {f.code: f.severity for f in findings}


def _bones(**uses: UseSpec) -> Bones:
    return Bones(
        {
            "cli": PartSpec("cli", "Commands", ("store",)),
            "store": PartSpec("store", "Keeps", ("mail",), {"tasks": "a file"}),
            "spare": PartSpec("spare", "Spare"),
            "mail": PartSpec("mail", "Sends mail", outside=True),
        },
        uses,
    )


def test_parse():
    parsed = bones.parse(
        '[uses.x]\nstory = "S"\nsteps = ["a"]\ntrigger = "every night"\nstores = ["d"]\n'
        'test = "t.py"\nlater = true\nthrough = ["a", "b"]\n'
    )
    assert parsed.uses == {
        "x": UseSpec("x", "S", ("a",), "every night", ("d",), "t.py", True, ("a", "b"))
    }
    assert bones.parse('[uses.y]\nstory = "S"\n').uses == {"y": UseSpec("y", "S")}
    plain = bones.parse('[uses.y]\nstory = "S"\n').uses["y"]
    assert (plain.steps, plain.trigger, plain.stores, plain.test) == ((), "", (), None)
    assert plain.later is False and plain.through == ()
    with pytest.raises(Exception, match="unknown field `who`"):
        bones.parse('[uses.x]\nstory = "S"\nwho = "me"\n')


def test_invalid_use_cases():
    found = bones.findings(
        Bones(
            {"a": PartSpec("a", "A", keeps={"things": "a file"})},
            {
                "x": UseSpec("x", "", through=("a", "ghost")),
                "y": UseSpec("y", "Y", stores=("things", "nothing")),
                # a use case for later is the plan: what it names need not be declared yet
                "z": UseSpec("z", "Z", stores=("soon",), later=True, through=("planned",)),
            },
        )
    )
    invalid = [f for f in found if f.code == "bones-invalid"]
    assert all(f.severity == "fail" and f.path == BONES for f in invalid)
    assert [f.message for f in invalid] == [
        "use case x has no story",
        "use case x: through names ghost, which is not a declared part",
        "use case y: stores nothing, which no part keeps",
    ]


def test_warnings():
    found = bones.findings(
        _bones(
            half=UseSpec("half", "H"),
            timed=UseSpec("timed", "T", trigger="every night at two"),
            stepped=UseSpec("stepped", "S", ("a",)),
            long=UseSpec("long", "L", tuple("abcdefghi"), through=("store",)),
            # a planned use case is not half described, and what only it names serves none
            planned=UseSpec("planned", "P", later=True, through=("spare",), stores=("tasks",)),
        )
    )
    assert {f.severity for f in found} == {"warn"} and {f.path for f in found} == {BONES}
    assert [(f.code, f.message, f.subject) for f in found] == [
        ("use-half-described", "use case half has neither steps nor a trigger", "half"),
        (
            "use-too-long",
            "use case long has 9 steps; more than 8 is a sign it is several",
            "long",
        ),
        (
            "serves-no-use",
            "part cli serves no use case: none enters the code in it or reaches it through "
            "the imports, and none names it in through",
            "cli",
        ),
        (
            "serves-no-use",
            "part spare serves no use case: none enters the code in it or reaches it through "
            "the imports, and none names it in through",
            "spare",
        ),
        ("serves-no-use", "data tasks is stored by no use case", "data tasks"),
    ]


def test_eight_steps_are_not_too_long():
    use = UseSpec("deep", "D", tuple("abcdefgh"), through=("store",))
    assert "use-too-long" not in [f.code for f in bones.findings(_bones(deep=use))]


def _idle(use: UseSpec, imports: dict | None = None, entered: set[str] | None = None) -> list[str]:
    found = bones.findings(_bones(add=use), None, imports or {}, {"add": entered or set()})
    return [f.subject for f in found if f.code == "serves-no-use"]


def test_a_part_serves_a_use_case_that_enters_the_code_in_it_or_reaches_it():
    use = UseSpec("add", "A", ("a",), stores=("tasks",))
    assert _idle(use) == ["cli", "store", "spare", "mail"]
    # where a `seam: use` pointer says it enters the code
    assert _idle(use, entered={"cli"}) == ["store", "spare", "mail"]
    # and from there what the imports reach, directly and through another part; store may
    # use mail, which is outside the app and imported by nothing: it is reached with store
    assert _idle(use, {"cli": ("store",), "store": ("spare",)}, {"cli"}) == []
    assert _idle(use, {"cli": ("store",)}, {"cli"}) == ["spare"]
    assert _idle(use, {"cli": ("spare",)}, {"cli"}) == ["store", "mail"]
    # what a part may use and does not import is not reached
    assert _idle(use, {}, {"cli"}) == ["store", "spare", "mail"]
    assert _idle(use, {"spare": ("store",)}, {"cli"}) == ["store", "spare", "mail"]
    # the entry point is no part that serves: what only it imports serves no use case
    assert _idle(use, {bones.ENTRY: ("spare", "store")}, {"cli"}) == ["store", "spare", "mail"]
    assert _idle(use, {bones.ENTRY: ("spare",), "cli": ("store",)}, {"cli"}) == ["spare"]
    # unless the use case enters the code there
    assert _idle(use, {bones.ENTRY: ("store",)}, {bones.ENTRY}) == ["cli", "spare"]


def test_a_part_serves_a_use_case_that_names_it_in_through():
    use = UseSpec("add", "A", ("a",), stores=("tasks",), through=("spare",))
    assert _idle(use) == ["cli", "store", "mail"]
    assert _idle(use, {"spare": ("store",)}) == ["cli"]
    both = UseSpec("add", "A", ("a",), stores=("tasks",), through=("spare", "mail"))
    assert _idle(both, entered={"cli"}) == ["store"]


def test_serving_says_which_parts_serve_each_use_case():
    declared = _bones(
        add=UseSpec("add", "A", through=("spare",)),
        show=UseSpec("show", "S"),
        idle=UseSpec("idle", "I"),
    )
    imports = {bones.ENTRY: ("cli",), "cli": ("store",)}
    entered = {"add": {"cli"}, "show": {bones.ENTRY}}
    assert bones.serving(declared, imports, entered) == {
        "add": {"spare", "cli", "store", "mail"},
        "show": {"cli", "store", "mail"},
        "idle": set(),
    }


def test_a_part_that_holds_one_that_serves_a_use_case_serves_it_too():
    declared = Bones(
        {
            name: PartSpec(name, "x")
            for name in ("shop", "shop/orders", "shop/orders/lines", "shop/cart", "shopping")
        },
        {"add": UseSpec("add", "A", ("a",))},
    )
    assert bones.serving(declared, {}, {"add": {"shop/orders"}}) == {"add": {"shop/orders", "shop"}}
    found = bones.findings(declared, None, {}, {"add": {"shop/orders"}})
    # what is nested in it, what is beside it and what only starts with its name do not
    assert [f.subject for f in found if f.code == "serves-no-use"] == [
        "shop/orders/lines",
        "shop/cart",
        "shopping",
    ]


def test_serves_no_use_only_once_there_are_use_cases():
    assert [f for f in bones.findings(_bones()) if f.severity == "warn"] == []
    planned = UseSpec("planned", "P", later=True, through=("cli",))
    assert [f for f in bones.findings(_bones(planned=planned)) if f.severity == "warn"] == []


@pytest.fixture
def with_use(run, todo_project):
    append(todo_project.root, BONES, USE)
    write(todo_project.root, "src/todo/__main__.py", ENTERED)
    return todo_project


def test_agree_needs_the_use_case_test(run, with_use):
    code, out, _ = run("agree", "add task", "--json")
    assert code == 1
    found = json.loads(out)["findings"]
    assert {
        "code": "use-no-test",
        "severity": "fail",
        "message": "use case add-task has no test",
        "path": "tests/uses/test_add_task.py",
        "subject": "add-task",
    } in found
    write(with_use.root, "tests/uses/test_add_task.py", USE_TEST)
    assert run("agree", "add task")[0] == 0


def test_a_use_case_with_no_test_can_be_a_misfit(run, with_use):
    why = "nothing drives the menu yet"
    entry = f'\n[[misfit]]\nkind = "use-no-test"\nabout = "add-task"\nwhy = "{why}"\n'
    # a part of the same name is not what it is about
    append(with_use.root, BONES, entry + '\n[parts.add-task]\npurpose = "Adds"\n')
    write(with_use.root, "src/todo/add-task.py", '"""Adds."""\n')
    code, out, _ = run("agree", "--dry-run", "--json")
    data = json.loads(out)
    assert code == 0 and not [f for f in data["findings"] if f["code"] == "use-no-test"]
    assert data["needs_yes"] and data["misfits"] == [
        {
            "kind": "use-no-test",
            "about": "add-task",
            "part": "",
            "text": "use case add-task has no test",
            "parts": [],
            "why": why,
            "files": [],
            "by": {},
            "enters": [{"part": "entry", "file": "src/todo/__main__.py"}],
        }
    ]
    assert run("agree", "add task, not tested yet")[0] == 0
    code, out, _ = run("check")
    assert f"  use-no-test: use case add-task has no test — {why}" in out
    assert (
        "\nDoes not fit yet: 1. 2 of 2 parts fit the cutter.\n  —   use case add-task has no test\n"
        in run("map")[1]
    )
    # once it has its test the entry is stale
    write(with_use.root, "tests/uses/test_add_task.py", USE_TEST)
    found = json.loads(run("check", "--json")[1])["findings"]
    assert "misfit use-no-test (add-task) no longer happens; remove the entry" in [
        f["message"] for f in found
    ]
    # the dry run says so too, and its last line says what to do
    code, out, _ = run("agree", "--dry-run")
    assert code == 0 and out.splitlines() == [
        f"misfit-stale: {BONES}: misfit use-no-test (add-task) no longer happens; remove the entry",
        "Nothing would change in the shape. Remove the stale entry above.",
    ]
    data = json.loads(run("agree", "--dry-run", "--json")[1])
    assert "misfit-stale" in [f["code"] for f in data["findings"]]


def test_warnings_never_change_an_exit_code(run, with_use):
    root = with_use.root
    write(root, "tests/uses/test_add_task.py", USE_TEST)
    append(root, BONES, '\n[uses.half]\nstory = "Half"\n')
    write(root, "tests/uses/test_half.py", USE_TEST)
    write(
        root,
        "src/todo/store.py",
        'def add_task(title: str) -> int:\n    """Add."""\n    return 1\n',
    )
    assert run("agree", "uses")[0] == 0
    code, out, _ = run("check", "--json")
    assert code == 0 and json.loads(out)["findings"] == [
        {
            "code": "use-half-described",
            "severity": "warn",
            "message": "use case half has neither steps nor a trigger",
            "path": BONES,
            "subject": "half",
        }
    ]
    assert run("check", "--strict")[0] == 0
    out = run("check")[1]
    assert out.startswith("warn (1)\n  use-half-described:")
    assert "0 fail, 1 warn, 0 pending" in run("map")[1]
    # a trigger, in words, describes it as steps do
    append(root, BONES, 'trigger = "every night at two"\n')
    found = json.loads(run("check", "--json")[1])["findings"]
    assert [f["code"] for f in found] == ["bones-changed"]


def test_a_part_no_use_case_reaches_is_a_warning(run, with_use):
    root = with_use.root
    write(root, "tests/uses/test_add_task.py", USE_TEST)
    said = (
        "part store serves no use case: none enters the code in it or reaches it through "
        "the imports, and none names it in through"
    )

    def idle() -> list[str]:
        found = json.loads(run("check", "--json")[1])["findings"]
        return [f["message"] for f in found if f["code"] == "serves-no-use"]

    # it enters the code in the entry point, which imports store
    assert idle() == []
    # with no pointer nothing says where it enters
    write(root, "src/todo/__main__.py", ENTRY)
    assert idle() == [said]
    # unless the use case names the part
    append(root, BONES, 'through = ["store"]\n')
    assert idle() == []


def test_overview_and_brief(run, with_use):
    write(with_use.root, "tests/uses/test_add_task.py", USE_TEST)
    data = overview.build(with_use)
    assert data["uses"] == [
        {
            "name": "add-task",
            "story": "I add a task and see its number.",
            "trigger": "",
            "steps": ["types: todo add milk", "sees: 1"],
            "stores": ["tasks"],
            "through": [],
            "later": False,
            "served_by": ["store"],
            "enters": ["entry"],
            "test": "tests/uses/test_add_task.py",
            "test_exists": True,
        }
    ]
    card = json.loads(run("map", "store", "--json")[1])
    assert card["part_of"] == ["add-task"] and card["keeps"][0]["name"] == "tasks"
    assert "  PART OF       add-task\n" in run("map", "store")[1]
    assert "add-task   I add a task and see its number." in run("map", "--use")[1]


def test_dry_run_rows(run, with_use):
    root = with_use.root
    write(root, "tests/uses/test_add_task.py", USE_TEST)
    data = json.loads(run("agree", "--dry-run", "--json")[1])
    assert {
        "kind": "use-added",
        "text": "New use case: add-task. I add a task and see its number.",
    } in data["changes"]
    assert data["needs_yes"] is True
    run("agree", "add task")
    text = (root / BONES).read_text().replace('"sees: 1"', '"sees: task 1"')
    text = text.replace("see its number", "see the number")
    (root / BONES).write_text(text)
    # the story and the steps are wording: no yes
    data = json.loads(run("agree", "--dry-run", "--json")[1])
    assert data["changes"] == [{"kind": "wording", "text": "The wording of add-task changed."}]
    assert data["needs_yes"] is False
    # what it stores, the parts it names and whether a person starts it are what it does
    for old, new in (
        ('stores = ["tasks"]', "stores = []"),
        ('stores = ["tasks"]', 'stores = ["tasks"]\nthrough = ["store"]'),
        ('stores = ["tasks"]', 'stores = ["tasks"]\ntrigger = "every night"'),
    ):
        assert old in text
        (root / BONES).write_text(text.replace(old, new))
        data = json.loads(run("agree", "--dry-run", "--json")[1])
        assert {"kind": "use-changed", "text": "What add-task does changed."} in data["changes"]
        assert data["needs_yes"] is True
    # the words of a trigger it already has are wording
    timed = text.replace('stores = ["tasks"]', 'stores = ["tasks"]\ntrigger = "every night"')
    (root / BONES).write_text(timed)
    assert run("agree", "nightly")[0] == 0
    (root / BONES).write_text(timed.replace("every night", "every night at two"))
    data = json.loads(run("agree", "--dry-run", "--json")[1])
    assert data["changes"] == [{"kind": "wording", "text": "The wording of add-task changed."}]
    start = text.index("[uses.add-task]")
    (root / BONES).write_text(text[:start])
    texts = [c["text"] for c in json.loads(run("agree", "--dry-run", "--json")[1])["changes"]]
    assert texts == ["Removed use case: add-task."]
