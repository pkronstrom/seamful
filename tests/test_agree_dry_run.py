"""`seamful agree --dry-run`: what agreeing now would change, writing nothing."""

import json
import re
from pathlib import Path

import pytest
from conftest import BONES, append, write

from seamful import bones, gitops, shapediff

AGREED = """
[parts.journal]
purpose = "Keeps the marks"
uses = ["stripe"]
keeps = { orders = "the journal file" }

[parts.plan]
purpose = "Plans the day"
uses = ["journal"]

[parts.stripe]
outside = true
purpose = "Charges a card."
"""
JOURNAL = '''def record(text: str) -> None:
    """Record a mark."""
    raise NotImplementedError
'''
PLAN = '''def today() -> list[str]:
    """Today's plan."""
    raise NotImplementedError
'''
TIMER = '''def start() -> None:
    """Start a block."""
    raise NotImplementedError
'''
TEST = "def test_it():\n    pass\n"


@pytest.fixture
def agreed(run, todo_project):
    root = todo_project.root
    append(root, BONES, AGREED)
    write(root, "src/todo/journal.py", JOURNAL)
    write(root, "src/todo/plan.py", PLAN)
    assert run("agree", "first")[0] == 0
    return todo_project


def _bones(root, old: str, new: str) -> None:
    text = (root / BONES).read_text()
    assert old in text
    (root / BONES).write_text(text.replace(old, new))


def _dry(run) -> tuple[int, dict]:
    code, out, _ = run("agree", "--dry-run", "--json")
    return code, json.loads(out)


def _texts(run) -> list[str]:
    return [c["text"] for c in _dry(run)[1]["changes"]]


def test_part_added(run, agreed):
    root = agreed.root
    append(root, BONES, '\n[parts.timer]\npurpose = "Focus-block rules"\n')
    write(root, "src/todo/timer.py", TIMER)
    code, data = _dry(run)
    assert code == 0 and data["needs_yes"] is True
    assert data["changes"][0] == {
        "kind": "part-added",
        "text": "New part: timer. Focus-block rules.",
    }


def test_part_removed(run, agreed):
    root = agreed.root
    _bones(root, '[parts.plan]\npurpose = "Plans the day"\nuses = ["journal"]\n', "")
    (root / "src/todo/plan.py").unlink()
    code, data = _dry(run)
    # what it could use goes with it
    assert data["changes"][0] == {"kind": "part-removed", "text": "Removed part: plan."}
    assert [c["text"] for c in data["changes"][1:]] == ["- today() -> list[str]"]
    assert code == 0 and data["needs_yes"] is True


def test_uses_gained_and_a_changed_purpose(run, agreed):
    root = agreed.root
    _bones(root, 'uses = ["journal"]', 'uses = ["journal", "store"]')
    _bones(root, '"Keeps the marks"', '"Keeps the marks and their times"')
    code, data = _dry(run)
    assert data["changes"] == [
        {"kind": "details", "text": "Other details of journal changed: purpose."},
        {"kind": "uses-gained", "text": "plan -> store", "shape": "May now use"},
    ]
    assert data["needs_yes"] is True


def test_taking_a_permission_away_needs_no_yes(run, agreed):
    root = agreed.root
    _bones(root, 'uses = ["journal"]', "uses = []")
    code, out, _ = run("agree", "--dry-run")
    assert code == 0 and out.splitlines()[:2] + out.splitlines()[-1:] == [
        "May no longer use",
        "  plan -> journal",
        "No yes needed: this tightens the shape, and nothing in it is loosened.",
    ]
    assert _yes(run) is False
    _bones(root, "uses = []", 'uses = ["store"]')
    code, out, _ = run("agree", "--dry-run")
    assert [" ".join(line.split()) for line in out.splitlines()[:8]] == [
        "Where it fits",
        "plan plans the day 3 33%",
        "uses: + store",
        "used by: nothing",
        "May now use",
        "plan -> store",
        "May no longer use",
        "plan -> journal",
    ]
    assert out.splitlines()[-1] == "Needs the person's yes: this changes who may use whom."
    _bones(root, 'uses = ["store"]', "uses = []")
    _bones(root, '"the journal file"', '"a table of the database"')
    last = run("agree", "--dry-run")[1].splitlines()[-1]
    assert last == "Needs the person's yes: this changes what the app remembers."


TIGHTER = """
[parts.checkout]
purpose = "Takes the order"

[parts.web]
purpose = "The pages"

[parts.claw]
outside = true
purpose = "Calls."
"""
LOOSER = (
    TIGHTER.replace('"The pages"', '"The pages"\nuses = ["checkout", "claw"]')
    .replace('"Calls."', '"Calls."\nuses = ["web"]')
    .replace('"Takes the order"', '"Takes the order"\nkeeps = { orders = "a file" }')
    + '\n[[misfit]]\nkind = "twin"\nabout = "checkout, web"\nwhy = "Both total the order"\n'
    + '\n[[misfit]]\nkind = "import-not-allowed"\nabout = "checkout -> web"\nwhy = "For now"\n'
)


def _bones_changes(before: str, after: str) -> list[tuple[str, bool]]:
    old, new = bones.parse(before), bones.parse(after)
    changes = shapediff._parts(old, new, set(new.parts)) + shapediff._kept(old, new)
    changes += shapediff._uses(old, new) + shapediff._misfits(old, new)
    changes += shapediff._allowed(old, new)
    return [(c.text, c.kind not in shapediff.NO_YES) for c in changes]


def test_accepting_a_warning_needs_no_yes():
    # a warning never fails, so accepting one loosens nothing
    warned = (
        TIGHTER + '\n[[misfit]]\nkind = "test-reach"\nabout = "web"\nwhy = "Pins the cover fix"\n'
    )
    assert _bones_changes(TIGHTER, warned) == [
        ("Warning accepted: test-reach (web): Pins the cover fix.", False)
    ]


def test_what_goes_needs_a_yes_only_when_the_person_loses_something():
    assert _bones_changes(LOOSER, TIGHTER) == [
        ("Removed stored data: orders.", True),
        ("No longer a misfit: twin (checkout, web).", False),
        ("No longer a misfit: import-not-allowed (checkout -> web).", False),
        ("web -> checkout, claw", False),
        ("claw -> web", False),
    ]
    assert _bones_changes(TIGHTER, LOOSER) == [
        ("New stored data: orders, owned by checkout.", True),
        ("twin (checkout, web): Both total the order", True),
        ("import-not-allowed (checkout -> web): For now", True),
        ("web -> checkout, claw", True),
        ("claw -> web", True),
    ]
    one = LOOSER.replace('uses = ["checkout", "claw"]', 'uses = ["claw"]')
    assert _bones_changes(LOOSER, one) == [("web -> checkout", False)]
    # a twin or a fused that names fewer than was agreed
    three = LOOSER.replace('"checkout, web"', '"checkout, web, claw"')
    assert _bones_changes(three, LOOSER) == [
        ("Smaller misfit: twin (checkout, web), no longer claw.", False)
    ]
    assert _bones_changes(LOOSER, three) == [
        ("twin (checkout, web, claw): Both total the order", True),
        ("No longer a misfit: twin (checkout, web).", False),
    ]


def test_kept_data_that_comes_moves_or_lives_elsewhere_needs_a_yes():
    moved = LOOSER.replace('\nkeeps = { orders = "a file" }', "").replace(
        '"The pages"', '"The pages"\nkeeps = { orders = "a file" }'
    )
    assert _bones_changes(LOOSER, moved) == [
        ("Stored data orders: owner changed from checkout to web.", True)
    ]
    elsewhere = LOOSER.replace('"a file"', '"a table"')
    assert _bones_changes(LOOSER, elsewhere) == [("Stored data orders is now kept: a table.", True)]
    more = LOOSER.replace('orders = "a file"', 'orders = "a file", carts = "memory"')
    assert _bones_changes(LOOSER, more) == [("New stored data: carts, owned by checkout.", True)]


USE = '\n[uses.pay]\nstory = "I pay"\nsteps = ["clicks: pay"]\n'


def test_a_use_case_that_comes_or_does_something_else_needs_a_yes():
    assert _bones_changes(LOOSER, LOOSER + USE) == [("New use case: pay. I pay.", True)]
    assert _bones_changes(LOOSER + USE, LOOSER) == [("Removed use case: pay.", True)]
    stores = USE + 'stores = ["orders"]\n'
    assert _bones_changes(LOOSER + USE, LOOSER + stores) == [("What pay does changed.", True)]
    through = USE + 'through = ["web"]\n'
    assert _bones_changes(LOOSER + USE, LOOSER + through) == [("What pay does changed.", True)]
    # its words and where its test is are details
    words = USE.replace('"I pay"', '"I pay for the order"').replace("clicks", "presses")
    assert _bones_changes(LOOSER + USE, LOOSER + words) == [("The wording of pay changed.", False)]
    placed = USE + 'test = "tests/test_pay.py"\n'
    assert _bones_changes(LOOSER + USE, LOOSER + placed) == [
        ("Other details of pay changed: test.", False)
    ]
    # one for later is the plan
    later = USE + "later = true\n"
    assert _bones_changes(LOOSER, LOOSER + later) == [("Planned for later: pay. I pay.", False)]
    assert _bones_changes(LOOSER + later, LOOSER + later + 'through = ["web"]\n') == [
        ("The plan for pay changed.", False)
    ]
    assert _bones_changes(LOOSER + later, LOOSER) == [("No longer planned: pay.", False)]
    assert _bones_changes(LOOSER + later, LOOSER + USE) == [("New use case: pay. I pay.", True)]


def test_outside_service_rows(run, agreed):
    root = agreed.root
    _bones(root, 'uses = ["journal"]', 'uses = ["journal", "stripe", "postmark"]')
    _bones(root, 'purpose = "Charges a card."', 'purpose = "Charges a card."\nuses = ["plan"]')
    append(root, BONES, '\n[parts.postmark]\noutside = true\npurpose = "Mails."\n')
    code, data = _dry(run)
    assert data["changes"] == [
        {"kind": "outside-added", "text": "New outside service: postmark."},
        {"kind": "uses-gained", "text": "plan -> postmark, stripe", "shape": "May now use"},
        {"kind": "uses-gained", "text": "stripe -> plan", "shape": "May now use"},
    ]
    assert code == 0 and data["needs_yes"] is True
    last = run("agree", "--dry-run")[1].splitlines()[-1]
    assert last == (
        "Needs the person's yes: this changes the outside services and who may use whom."
    )


def test_outside_removed(run, agreed):
    root = agreed.root
    _bones(root, '[parts.stripe]\noutside = true\npurpose = "Charges a card."\n', "")
    _bones(root, 'uses = ["stripe"]\n', "")
    code, data = _dry(run)
    assert data["changes"] == [
        {"kind": "outside-removed", "text": "Removed outside service: stripe."},
        {"kind": "uses-lost", "text": "journal -> stripe", "shape": "May no longer use"},
    ]
    assert data["needs_yes"] is True


def test_data_rows(run, agreed):
    root = agreed.root
    _bones(root, 'keeps = { orders = "the journal file" }', 'keeps = { marks = "a file" }')
    _bones(
        root, 'uses = ["journal"]\n', 'uses = ["journal"]\nkeeps = { orders = "the plan file" }\n'
    )
    code, data = _dry(run)
    assert data["changes"] == [
        {"kind": "data-added", "text": "New stored data: marks, owned by journal."},
        {"kind": "data-owner", "text": "Stored data orders: owner changed from journal to plan."},
        {"kind": "data-stored-in", "text": "Stored data orders is now kept: the plan file."},
    ]
    assert data["needs_yes"] is True
    _bones(root, 'keeps = { orders = "the plan file" }\n', "")
    assert _dry(run)[1]["changes"][-1] == {
        "kind": "data-removed",
        "text": "Removed stored data: orders.",
    }


def test_nothing_would_change(run, agreed):
    code, out, _ = run("agree", "--dry-run")
    assert code == 0 and out.strip() == "Nothing would change in the shape."
    data = _dry(run)[1]
    assert data["changes"] == [] and data["needs_yes"] is False and data["findings"] == []
    assert data["weight"]["before"] == data["weight"]["now"]


def test_only_functions_needs_no_yes(run, agreed):
    root = agreed.root
    append(root, "src/todo/journal.py", '\n\ndef forget() -> None:\n    """Forget."""\n')
    code, data = _dry(run)
    assert code == 0 and data["needs_yes"] is False
    assert data["changes"] == [
        {
            "kind": "shape-line",
            "text": "+ forget() -> None",
            "shape": "Functions and fields",
            "part": "journal",
        }
    ]
    code, out, _ = run("agree", "--dry-run")
    assert out.splitlines() == [
        "Functions and fields",
        "  [journal]",
        "  + forget() -> None",
        "This change:  +1 function  +2 lines",
        "The app now:  3 parts  2 connections  1 outside service  5 functions  "
        "0 dependencies  25 lines  0 use cases",
        "No yes needed: only functions, fields and small details change.",
    ]


def test_a_changed_function_is_under_the_name_of_its_part(run, agreed):
    root = agreed.root
    append(root, "src/todo/journal.py", '\n\ndef forget() -> None:\n    """Forget."""\n')
    write(root, "src/todo/plan.py", PLAN + '\n\ndef forget(day: str) -> None:\n    """F."""\n')
    out = run("agree", "--dry-run")[1]
    assert out.splitlines()[:5] == [
        "Functions and fields",
        "  [journal]",
        "  + forget() -> None",
        "  [plan]",
        "  + forget(day: str) -> None",
    ]


def test_shape_lines_are_capped(run, agreed):
    root = agreed.root
    many = "".join(f'\n\ndef f{i:02}() -> None:\n    """F."""\n' for i in range(45))
    append(root, "src/todo/journal.py", many)
    lines = [c["text"] for c in _dry(run)[1]["changes"]]
    assert len(lines) == 41 and lines[-1] == "… and 5 more"


def test_the_tree_is_unchanged(run, agreed):
    root = agreed.root
    append(root, BONES, '\n[parts.timer]\npurpose = "Focus-block rules"\n')
    append(root, "src/todo/journal.py", '\n\ndef forget() -> None:\n    """Forget."""\n')

    def snapshot():
        status = gitops.git(root, "status", "--porcelain", "--untracked-files=all")
        files = sorted(p for p in root.rglob("*") if p.is_file() and ".git" not in p.parts)
        return status, {p: p.read_bytes() for p in files}, gitops.git(root, "rev-parse", "HEAD")

    before = snapshot()
    run("agree", "--dry-run")
    assert snapshot() == before
    assert "New part: timer. Focus-block rules." in run("agree", "--dry-run")[1]
    assert not (root / "src/todo/timer.py").exists()


def test_a_failing_check_exits_1_and_lists_the_changes(run, agreed):
    root = agreed.root
    append(root, BONES, '\n[parts.timer]\npurpose = "Focus-block rules"\nuses = ["plan"]\n')
    append(root, BONES, 'test = "tests/test_timer.py"\n')
    code, out, _ = run("agree", "--dry-run")
    assert code == 1
    # what stops the agreement comes first, then what would change
    lines = out.splitlines()
    assert lines[0] == "fail (1)" and "seam-no-test" in lines[1] and "does not exist" in lines[1]
    assert lines[lines.index("") + 1 :][:5] == [
        "Where it fits",
        "+ timer   focus-block rules (no code yet)",
        "      uses: + plan",
        "      used by: nothing",
        "New part: timer. Focus-block rules.",
    ]
    assert "timer -> plan" in out and "Needs the person's yes" not in out
    # and it does not end like a pass
    assert lines[-1] == "Cannot be agreed until the failure above is fixed."


def test_people_facing_words(run, agreed):
    root = agreed.root
    append(root, BONES, '\n[parts.timer]\npurpose = "Focus-block rules"\n')
    append(root, "src/todo/journal.py", '\n\ndef forget() -> None:\n    """Forget."""\n')
    out = run("agree", "--dry-run")[1].lower()
    for word in ("seam", "bones", "stub", "drift"):
        assert word not in out


def test_first_agreement_lists_everything(run, todo_project):
    code, data = _dry(run)
    assert code == 0 and data["needs_yes"] is True
    texts = [(c["text"], c.get("part")) for c in data["changes"]]
    # `seamful add` drafted and committed the bones, which agrees nothing
    assert texts == [
        ("New part: store. Keeps the tasks.", None),
        # an entry: called from outside, so its parameters are not recorded
        ("+ main(…)", "(root)"),
        ("+ add_task(title: str) -> int", "store"),
    ]
    assert (
        "  [(root)]\n  + main(…)\n  [store]\n  + add_task(title: str) -> int\n"
        in run("agree", "--dry-run")[1]
    )


def _yes(run) -> bool:
    return _dry(run)[1]["needs_yes"]


def test_built_with_and_a_tests_place_need_no_yes(run, agreed):
    root = agreed.root
    _bones(
        root, 'purpose = "Plans the day"\n', 'purpose = "Plans the day"\nbuilt_with = ["SQLite"]\n'
    )
    _bones(root, '"tests/seams/test_store.py"', '"tests/test_store.py"')
    write(root, "tests/test_store.py", TEST)
    code, data = _dry(run)
    assert data["changes"] == [
        {"kind": "test-place", "text": "Other details of store changed: test."},
        {"kind": "built-with", "text": "plan is now built with SQLite."},
    ]
    assert code == 0 and data["needs_yes"] is False
    last = run("agree", "--dry-run")[1].splitlines()[-1]
    assert last == "No yes needed: only functions, fields and small details change."
    assert run("agree", "built with")[0] == 0
    _bones(root, 'built_with = ["SQLite"]\n', "")
    assert _texts(run) == ["plan no longer says what it is built with."]
    assert _yes(run) is False


def test_a_part_whose_code_moves_out_of_the_package_needs_a_yes(run, agreed):
    root = agreed.root
    _bones(
        root,
        'purpose = "Plans the day"\nuses = ["journal"]\n',
        'purpose = "Plans the day"\npath = "scripts"\n',
    )
    (root / "src/todo/plan.py").unlink()
    write(root, "scripts/plan.py", PLAN)
    code, data = _dry(run)
    assert [c["text"] for c in data["changes"] if c["kind"] != "shape-line"] == [
        "plan is code at scripts, outside the package: run, not imported.",
        "plan -> journal",
    ]
    assert code == 0 and data["needs_yes"] is True
    last = run("agree", "--dry-run")[1].splitlines()[-1]
    assert last == "Needs the person's yes: this changes the parts."


def test_a_changed_trigger(run, agreed):
    root = agreed.root
    append(root, BONES, '\n[uses.daily]\nstory = "S"\ntrigger = "every night"\n')
    write(root, "tests/uses/test_daily.py", TEST)
    assert run("agree", "daily")[0] == 0
    # what starts it is free words: other words for it are wording
    _bones(root, 'trigger = "every night"', 'trigger = "when a mark is made"')
    assert _texts(run) == ["The wording of daily changed."]
    assert _yes(run) is False
    # a person starting it, where none did, is another thing it does
    _bones(root, 'trigger = "when a mark is made"', 'steps = ["types: plan"]')
    assert _texts(run) == ["What daily does changed."]
    assert _yes(run) is True


def test_a_changed_signature_is_said_as_what_changed(run, agreed):
    root = agreed.root
    changed = JOURNAL.replace("(text: str) -> None", "(text: int, *, loud: bool = False) -> int")
    write(root, "src/todo/journal.py", changed)
    write(root, "src/todo/plan.py", PLAN.replace("()", "(day: str)").replace("today", "todays"))
    said = "~ record: added loud: bool = False; changed text: str → text: int; returns None → int"
    out = run("agree", "--dry-run")[1]
    # a function that came and one that went are no change of one signature
    assert (
        f"  {said}\n  [plan]\n  - today() -> list[str]\n  + todays(day: str) -> list[str]\n" in out
    )
    whole = ["- record(text: str) -> None", "+ record(text: int, *, loud: bool = False) -> int"]
    for flags in (("--all",), ("--json",)):
        out = run("agree", "--dry-run", *flags)[1]
        assert all(line in out for line in whole) and "~ record" not in out


def test_a_function_that_moved_to_another_part_is_no_changed_signature(run, agreed):
    root = agreed.root
    write(root, "src/todo/journal.py", '"""Keeps the marks."""\n')
    write(root, "src/todo/plan.py", PLAN + "\n\n" + JOURNAL.replace("text: str", "text: int"))
    out = run("agree", "--dry-run")[1]
    assert "  - record(text: str) -> None\n" in out and "  + record(text: int) -> None\n" in out
    assert "~ record" not in out


def test_the_yes_sentence_names_what_needs_it(run, agreed):
    root = agreed.root
    append(root, BONES, '\n[uses.mark]\nstory = "I mark."\n')
    write(root, "tests/uses/test_mark.py", TEST)
    text = (root / "pyproject.toml").read_text()
    write(root, "pyproject.toml", text.replace("dependencies = []", 'dependencies = ["rich"]'))
    append(root, "src/todo/journal.py", '\n\ndef forget() -> None:\n    """Forget."""\n')
    last = run("agree", "--dry-run")[1].splitlines()[-1]
    assert last == "Needs the person's yes: this changes the use cases and the dependencies."
    _bones(root, 'uses = ["journal"]\n', 'uses = ["journal", "store"]\n')
    last = run("agree", "--dry-run")[1].splitlines()[-1]
    assert last == (
        "Needs the person's yes: this changes who may use whom, the use cases and the dependencies."
    )


IMPORTS = "from todo.store import add_task\n\n\n"
ACCEPTED = """
[[misfit]]
kind = "import-not-allowed"
about = "plan -> store"
why = "plan still adds the tasks itself"
"""
LINE = "misfit import-not-allowed plan -> store: {} (src/todo/plan.py{})"


def _pointer_lines(data: dict) -> list[str]:
    return [c["text"] for c in data["changes"] if c.get("shape") == "Pointers"]


def test_a_new_misfit_needs_a_yes_and_more_of_an_agreed_one_does_too(run, agreed):
    root = agreed.root
    write(root, "src/todo/plan.py", IMPORTS + PLAN)
    code, data = _dry(run)
    assert code == 1 and [f["code"] for f in data["findings"]] == ["import-not-allowed"]
    assert data["findings"][0]["message"] == (
        "plan imports store, and plan's uses does not name store (src/todo/plan.py:1)"
    )
    append(root, BONES, ACCEPTED)
    code, data = _dry(run)
    assert code == 0 and data["findings"] == [] and data["needs_yes"] is True
    assert data["changes"][0] == {
        "kind": "misfit-added",
        "shape": "Newly accepted as not fitting",
        "text": "import-not-allowed (plan -> store): plan still adds the tasks itself",
    }
    # what the entry accepts is listed as lines of the shape
    assert _pointer_lines(data) == ["+ " + LINE.format("add_task", "")]
    last = run("agree", "--dry-run")[1].splitlines()[-1]
    assert last == "Needs the person's yes: this changes what does not fit."
    assert run("agree", "plan adds tasks")[0] == 0
    assert _texts(run) == []

    # another name under the agreed entry
    write(root, "src/todo/plan.py", IMPORTS.replace("add_task", "add_task, drop") + PLAN)
    code, data = _dry(run)
    assert data["changes"] == [
        {
            "kind": "misfit-added",
            "shape": "Newly accepted as not fitting",
            "text": "more of import-not-allowed (plan -> store): drop in src/todo/plan.py",
        }
    ]
    assert code == 0 and data["needs_yes"] is True

    # the same name on more lines
    write(root, "src/todo/plan.py", IMPORTS + IMPORTS + PLAN)
    code, data = _dry(run)
    assert data["changes"] == [
        {
            "kind": "misfit-added",
            "shape": "Newly accepted as not fitting",
            "text": "more of import-not-allowed (plan -> store): add_task on 1 → 2 lines "
            "in src/todo/plan.py",
        }
    ]
    assert data["needs_yes"] is True
    assert run("agree", "twice")[0] == 0

    # fewer lines of it, and then none: no yes
    write(root, "src/todo/plan.py", IMPORTS + PLAN)
    code, data = _dry(run)
    assert _pointer_lines(data) == [
        "- " + LINE.format("add_task", ", 2 lines"),
        "+ " + LINE.format("add_task", ""),
    ]
    assert data["needs_yes"] is False


def test_an_agreed_misfit_in_another_file_needs_a_yes(run, agreed):
    root = agreed.root
    (root / "src/todo/plan.py").unlink()
    write(root, "src/todo/plan/__init__.py", IMPORTS + PLAN)
    append(root, BONES, ACCEPTED)
    assert run("agree", "plan adds tasks")[0] == 0
    write(root, "src/todo/plan/week.py", IMPORTS)
    code, data = _dry(run)
    assert {
        "kind": "misfit-added",
        "shape": "Newly accepted as not fitting",
        "text": "more of import-not-allowed (plan -> store): add_task in src/todo/plan/week.py",
    } in data["changes"]
    assert code == 0 and data["needs_yes"] is True


def test_a_misfit_that_goes_needs_no_yes(run, agreed):
    root = agreed.root
    write(root, "src/todo/plan.py", IMPORTS + PLAN)
    append(root, BONES, ACCEPTED)
    assert run("agree", "plan adds tasks")[0] == 0
    # the import is gone and the entry is not: the entry is stale, and a line says so
    write(root, "src/todo/plan.py", PLAN)
    code, data = _dry(run)
    assert code == 0 and [(f["code"], f["severity"], f["message"]) for f in data["findings"]] == [
        (
            "misfit-stale",
            "warn",
            "misfit import-not-allowed (plan -> store) no longer happens; remove the entry",
        )
    ]
    assert data["needs_yes"] is False
    assert (
        "misfit-stale: .seamful/bones.toml: misfit import-not-allowed (plan -> store) no longer "
        "happens; remove the entry" in run("agree", "--dry-run")[1].splitlines()
    )
    _bones(root, ACCEPTED, "")
    code, data = _dry(run)
    assert code == 0 and data["needs_yes"] is False
    assert data["changes"] == [
        {
            "kind": "misfit-removed",
            "text": "No longer a misfit: import-not-allowed (plan -> store).",
        },
        {"kind": "shape-line", "text": "- " + LINE.format("add_task", ""), "shape": "Pointers"},
    ]
    last = run("agree", "--dry-run")[1].splitlines()[-1]
    assert last == "No yes needed: this tightens the shape, and nothing in it is loosened."


def test_more_of_an_agreed_private_reach_needs_a_yes(run, agreed):
    root = agreed.root
    append(root, "src/todo/store.py", "\n_tasks: list[str] = []\n_ids: list[int] = []\n")
    _bones(root, 'uses = ["journal"]', 'uses = ["journal", "store"]')
    write(root, "src/todo/plan.py", "from todo import store\n\n\n" + PLAN + "\n\nstore._tasks\n")
    append(root, BONES, ACCEPTED.replace("import-not-allowed", "private-reach"))
    code, data = _dry(run)
    assert code == 0 and data["needs_yes"] is True
    assert "private-reach (plan -> store): plan still adds the tasks itself" in [
        c["text"] for c in data["changes"]
    ]
    assert _pointer_lines(data) == [
        "+ misfit private-reach plan -> store: _tasks (src/todo/plan.py)"
    ]
    assert run("agree", "plan reads the tasks")[0] == 0
    append(root, "src/todo/plan.py", "store._ids\n")
    code, data = _dry(run)
    assert data["changes"] == [
        {
            "kind": "misfit-added",
            "shape": "Newly accepted as not fitting",
            "text": "more of private-reach (plan -> store): _ids in src/todo/plan.py",
        }
    ]
    assert data["needs_yes"] is True


WRITES = '\n\ndef move() -> None:\n    """Move."""\n    return None  # seam: writes orders\n'
SECOND = '\n[[misfit]]\nkind = "second-writer"\nabout = "orders: plan"\nwhy = "plan moves them"\n'


def test_a_second_writer_needs_an_entry_and_more_of_it_a_yes(run, agreed):
    root = agreed.root
    append(root, "src/todo/plan.py", WRITES)
    code, data = _dry(run)
    assert code == 1 and [(f["code"], f["message"], f["subject"]) for f in data["findings"]] == [
        (
            "second-writer",
            "plan writes orders, which journal keeps (src/todo/plan.py:8)",
            "orders: plan",
        )
    ]
    append(root, BONES, SECOND)
    code, data = _dry(run)
    assert code == 0 and data["findings"] == [] and data["needs_yes"] is True
    assert "second-writer (orders: plan): plan moves them" in _texts(run)
    assert _pointer_lines(data) == ["+ writes orders in plan (src/todo/plan.py), not its owner"]
    assert run("agree", "plan moves orders")[0] == 0
    append(root, "src/todo/plan.py", WRITES.replace("move", "move_back"))
    code, data = _dry(run)
    assert {
        "kind": "second-writer-added",
        "shape": "Newly accepted as not fitting",
        "text": "orders is written on more lines by plan (src/todo/plan.py, 1 → 2 lines).",
    } in data["changes"]
    assert data["needs_yes"] is True


def test_every_kind_of_change_needs_a_yes_in_words_or_needs_none():
    source = (Path(shapediff.__file__)).read_text()
    kinds = set(re.findall(r'Change\(\s*"([a-z-]+)"', source))
    kinds |= set(re.findall(r'"((?:part|outside)-removed|(?:uses|rule)-[a-z]+)"', source))
    assert {"part-removed", "outside-removed", "uses-gained", "misfit-added"} <= kinds
    starts = tuple(start for starts, _ in shapediff.YES for start in starts)
    assert shapediff.NO_YES <= kinds
    assert all(kind.startswith(starts) for kind in kinds - shapediff.NO_YES)
