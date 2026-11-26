"""A service outside the app that calls the app: an outside part with `uses`."""

import json

from conftest import BONES, append, write

from seamful import bones, weight
from seamful.appmap import AppMap
from seamful.bones import PartSpec

BASE = """
[parts.server]
purpose = "Answers tool calls"
uses = ["keep"]

[parts.keep]
purpose = "Keeps things"
"""
CALLER = """
[parts.claw]
outside = true
purpose = "Calls the tools it lists."
uses = ["server"]
"""


def _problems(text: str) -> list[str]:
    return [f.message for f in bones.findings(bones.parse(text)) if f.severity == "fail"]


def test_an_outside_part_may_call_parts():
    parsed = bones.parse(BASE + CALLER)
    claw = PartSpec("claw", "Calls the tools it lists.", ("server",), outside=True)
    assert parsed.outside == {"claw": claw} and set(parsed.code) == {"server", "keep"}
    assert parsed.users("server") == ["claw"]
    assert _problems(BASE + CALLER) == []
    # it needs a purpose like any part, and calls only what is declared; calling is optional
    assert _problems(BASE + "[parts.claw]\noutside = true\n") == ["part claw has no purpose"]
    assert _problems(BASE + CALLER.replace('"server"', '"nope"')) == [
        "part claw: uses names nope, which is not a declared part"
    ]
    assert _problems(BASE + CALLER.replace('uses = ["server"]\n', "")) == []


def _idle(text: str, entered: set[str]) -> list[str]:
    use = '\n[uses.ask]\nstory = "s"\ntrigger = "when the claw calls"\n'
    found = bones.findings(bones.parse(text + use), None, {}, {"ask": entered})
    return [f.subject for f in found if f.code == "serves-no-use"]


def test_an_outside_part_serves_a_use_case_with_the_part_it_calls_or_that_uses_it():
    # it calls a part that serves the use case
    assert _idle(BASE + CALLER, {"server"}) == ["keep"]
    assert _idle(BASE + CALLER, {"keep"}) == ["server", "claw"]
    assert _idle(BASE + CALLER, set()) == ["server", "keep", "claw"]
    # a part that serves it may use it: nothing imports an outside part
    mail = '\n[parts.mail]\noutside = true\npurpose = "Sends mail"\n'
    used = BASE.replace('uses = ["keep"]', 'uses = ["keep", "mail"]') + mail
    assert _idle(used, {"server"}) == ["keep"]
    assert _idle(used, {"keep"}) == ["server", "mail"]
    # and what an outside part calls is reached through it
    calls = used + 'uses = ["keep"]\n'
    assert _idle(calls, {"server"}) == []
    # a use case may name it
    named = BASE + CALLER + '\n[uses.named]\nstory = "s"\nsteps = ["a"]\nthrough = ["claw"]\n'
    found = bones.findings(bones.parse(named))
    assert [f.subject for f in found if f.code == "serves-no-use"] == ["keep"]


def test_the_weight_counts_calls_as_connections(tmp_path):
    class Nothing:
        def layout(self):
            return None

    weighed = weight.weigh(tmp_path, Nothing(), bones.parse(BASE + CALLER), AppMap(()))
    assert weighed.connections == 2 and (weighed.parts, weighed.outside) == (2, 1)
    alone = weight.weigh(tmp_path, Nothing(), bones.parse(BASE), AppMap(()))
    assert alone.connections == 1 and alone.outside == 0


CLAW = """
[parts.claw]
outside = true
purpose = "Asks for the tasks."
uses = ["store"]
built_with = ["HTTP"]

[parts.mail]
outside = true
purpose = "Sends mail."

[uses.ask]
story = "The claw asks for the tasks."
trigger = "when the claw calls"
"""
ASKED = 'def add_task(title: str) -> int:  # seam: use ask\n    """Add."""\n    return 1\n'


def test_the_cards_show_who_calls(run, todo_project):
    root = todo_project.root
    # `uses` goes into `[parts.store]`, the last table of the fixture's bones
    append(root, BONES, 'uses = ["mail"]\n' + CLAW)
    write(root, "src/todo/store.py", ASKED)
    write(root, "tests/uses/test_ask.py", "def test_it():\n    pass\n")
    assert run("map", "claw")[1] == (
        "claw\n"
        "Asks for the tasks.\n"
        "\n"
        "  BUILT WITH    HTTP\n"
        "  WHERE         outside the app\n"
        "  CALLS         store\n"
        # it calls a part that serves the use case
        "  PART OF       ask\n"
        "  TESTS         tests/uses/test_ask.py (ask)\n"
    )
    shown = json.loads(run("map", "claw", "--json")[1])
    assert shown["outside"] is True and shown["needs"] == ["store"] and shown["used_by"] == []
    assert shown["part_of"] == ["ask"] and "path" not in shown
    # a service the app calls has no CALLS, and says who uses it
    mail = run("map", "mail")[1]
    assert "  CALLS" not in mail and "  WHERE         outside the app\n" in mail
    assert "  USED BY       store\n" in mail and "  PART OF       ask\n" in mail
    store = run("map", "store")[1]
    assert "  NEEDS         mail (outside)\n" in store
    assert "  USED BY       the entry point, claw (outside)\n" in store
    assert json.loads(run("map", "store", "--json")[1])["used_by"] == ["claw"]
    assert run("map", "nope") == (1, "", "error: no part named 'nope'\n")
    overview = json.loads(run("map", "--json")[1])
    assert [(o["name"], o["uses"], o["used_by"]) for o in overview["outside"]] == [
        ("claw", ["store"], []),
        ("mail", [], ["store"]),
    ]
    assert overview["weight"]["connections"] == 2 and overview["weight"]["outside"] == 2
    assert not [f for f in overview["findings"] if f["code"] == "serves-no-use"]


def _changes(run) -> tuple[list[str], bool]:
    data = json.loads(run("agree", "--dry-run", "--json")[1])
    return [c["text"] for c in data["changes"] if c["kind"] != "shape-line"], data["needs_yes"]


def test_the_dry_run_says_who_can_now_call(run, todo_project):
    root = todo_project.root
    write(root, "src/todo/store.py", ASKED)
    write(root, "tests/uses/test_ask.py", "def test_it():\n    pass\n")
    append(root, BONES, 'uses = ["mail"]\n' + CLAW.replace('uses = ["store"]\n', ""))
    assert run("agree", "the app")[0] == 0
    text = (root / BONES).read_text()
    asks = 'purpose = "Asks for the tasks."\n'
    assert _changes(run) == ([], False) and asks in text
    write(root, BONES, text.replace(asks, asks + 'uses = ["store"]\n'))
    assert _changes(run) == (["claw -> store"], True)
    append(root, BONES, '\n[parts.sheet]\noutside = true\npurpose = "A sheet"\nuses = ["store"]\n')
    assert _changes(run) == (
        ["New outside service: sheet.", "claw -> store", "sheet -> store"],
        True,
    )
    assert run("agree", "callers")[0] == 0
    # one that goes tightens the shape: no yes
    write(root, BONES, text + '\n[parts.sheet]\noutside = true\npurpose = "A sheet"\n')
    changes, needs_yes = _changes(run)
    assert changes == ["claw -> store", "sheet -> store"]
    assert needs_yes is False
    write(root, BONES, text)
    changes, needs_yes = _changes(run)
    assert changes == ["Removed outside service: sheet.", "claw -> store"]
    assert needs_yes is True
