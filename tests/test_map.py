"""What `seamful map` prints: the table, a part's card, a use case's path, and who
owns what the app remembers, on small hand-built overviews."""

import json

import pytest
from conftest import BONES, write

from seamful import drafts, mapview
from seamful.errors import SeamfulError


def _module(name, purpose, **extra):
    return {
        "name": name,
        "purpose": purpose,
        "built_with": [],
        "path": f"src/yoga/{name}.py",
        "run": False,
        "keeps": [],
        "drift": None,
        "label": False,
        "exports": 0,
        "unwritten": 0,
        "used_by": [],
        "started_by": [],
        "lines": 0,
        "share": 0,
        "files": 0,
        "largest_file": None,
        "uses": [],
        "imports": [],
        "part_of": [],
        "test": None,
        "test_exists": None,
        "tested_by": [],
        "symbols": [],
        **extra,
    }


def _size(lines: int, share: int, largest: str, largest_lines: int | None = None, files=1):
    largest_file = {"path": f"src/yoga/{largest}", "lines": largest_lines or lines}
    return {"lines": lines, "share": share, "files": files, "largest_file": largest_file}


BOTH = ["buy-a-workshop", "nightly-check"]


def _overview(areas: bool = False) -> dict:
    """A small overview, as `overview.build` gives it. The argument is from when parts
    were grouped in areas: the tests that import this still pass it, and nothing reads it."""
    return {
        "modules": [
            {**_module("(root)", None), "path": "src/yoga"},
            _module(
                "web",
                "The pages people use to buy",
                built_with=["Flask"],
                keeps=["cart"],
                imports=["checkout"],
                part_of=["buy-a-workshop"],
                **_size(120, 24, "web.py"),
            ),
            _module(
                "checkout",
                "Starts a payment",
                used_by=["web"],
                uses=["purchases", "stripe"],
                imports=["purchases"],
                keeps=["payments"],
                unwritten=2,
                part_of=BOTH,
                **_size(1300, 60, "checkout/pay.py", 742, files=3),
                test="tests/seams/test_checkout.py",
                test_exists=True,
            ),
            _module(
                "purchases",
                "Who bought what. The only part that decides who may watch.",
                built_with=["SQLite"],
                keeps=["purchases"],
                **_size(80, 16, "purchases.py"),
                used_by=["checkout"],
                part_of=BOTH,
                test="tests/seams/test_purchases.py",
                test_exists=False,
                symbols=[
                    {
                        "name": "may_watch",
                        "kind": "function",
                        "signature": "(person: str, workshop: str) -> bool",
                        "doc": "Says whether they bought it.",
                        "stub": False,
                    },
                    {
                        "name": "record",
                        "kind": "function",
                        "signature": "(person: str, ref: str) -> None",
                        "doc": "Records a purchase.",
                        "stub": True,
                    },
                ],
            ),
            {**_module("loyalty", "Stamps"), "path": None, "drift": "missing"},
        ],
        "outside": [
            {
                "name": "stripe",
                "purpose": "Charges a card. Never stores it.",
                "built_with": ["Stripe"],
                "keeps": [],
                "uses": [],
                "used_by": ["checkout"],
                "part_of": ["buy-a-workshop"],
                "test": "tests/seams/test_stripe.py",
                "test_exists": True,
            }
        ],
        "entry_uses": ["web"],
        "groups": [],
        "misfits": [],
        "agreed": None,
        "data": [
            {
                "name": "purchases",
                "owner": "purchases",
                "stored_in": "the SQLite file",
                "also_written_by": [],
            },
            {
                "name": "cart",
                "owner": "web",
                "stored_in": "the session cookie",
                "also_written_by": [],
            },
            {"name": "payments", "owner": "checkout", "stored_in": "", "also_written_by": []},
        ],
        "uses": [
            {
                "name": "buy-a-workshop",
                "story": "I pay for a workshop and can watch it.",
                "trigger": "",
                "steps": ['press "Buy" on a workshop page', "sees: the lesson, unlocked"],
                "stores": ["purchases"],
                "through": [],
                "later": False,
                "served_by": ["checkout", "purchases", "stripe", "web"],
                "test": "tests/uses/test_buy_a_workshop.py",
                "test_exists": True,
            },
            {
                "name": "nightly-check",
                "story": "Unpaid carts are emptied.",
                "trigger": "every night",
                "steps": [],
                "stores": [],
                "through": [],
                "later": False,
                "served_by": ["checkout", "purchases"],
                "test": "tests/uses/test_nightly_check.py",
                "test_exists": False,
            },
        ],
    }


# the path of each use case as the tool follows it from the code
PATHS = {
    "buy-a-workshop": drafts.Draft(
        hops=[("entry", "web"), ("web", "checkout"), ("checkout", "purchases")]
    ),
    "nightly-check": drafts.Draft(hops=[("entry", "checkout"), ("checkout", "purchases")]),
}


PARTS = """\
  part        what it is for                     lines
  web         the pages people use to buy          120   24%
  checkout    starts a payment (2 not written)   1,300   60%
  purchases   who bought what                       80   16%
  loyalty     stamps (no code yet)
  stripe      charges a card                                   outside the app"""


def test_the_parts_table():
    assert "\n".join(mapview.parts_table(_overview())) == PARTS
    assert mapview.parts_table({"modules": [], "outside": [], "groups": []}) == ["  nothing yet"]


def test_a_part_not_agreed():
    data = _overview()
    data["modules"].append({**_module("reports", None), "drift": "undeclared"})
    lines = mapview.parts_table(data)
    assert lines[0].split() == ["part", "what", "it", "is", "for", "lines"]
    assert lines[-2].split()[:3] == ["reports", "(not", "agreed)"]
    assert lines[-1].split()[0] == "stripe"


GROUPED = """\
  part         what it is for                     lines
  money        money
  purchases    who bought what                       80   16%   offers 2 names, used by 1 of 2 members of money
  stripe       charges a card                                   outside the app
  money/*   2 parts   1,300 lines   87% of the app   1 of 2 keep the rule
    each may use: purchases; loaded by: web
    checkout   starts a payment (2 not written)   1,300   60%   ✗ 3 past the rule
    loyalty    stamps (no code yet)
  shop/*   1 part   120 lines   8% of the app
    web        the pages people use to buy          120   24%"""  # noqa: E501


def test_the_parts_come_under_their_groups_and_a_label_is_a_heading_only():
    data = _overview()
    data["modules"][3]["exports"] = 2
    data["modules"][2:2] = [
        {**_module("money", "Money", path="src/yoga/money"), "lines": 0},
        {**_module("shop", "The shop"), "path": None, "label": True},
    ]
    rule = {"uses": ["purchases"], "loaded_by": "web", "past": {"checkout": 3}}
    data["groups"] = [
        {"name": "money", "members": ["checkout", "loyalty"], **rule},
        {"name": "shop", "members": ["web"], "uses": None, "loaded_by": None, "past": {}},
    ]
    assert "\n".join(mapview.parts_table(data)) == GROUPED


def test_who_imports_whom():
    data = _overview()
    assert mapview.who_imports_whom(data) == [
        "Who imports whom",
        "  web        → checkout",
        "  checkout   → purchases",
    ]
    shown, text = mapview.imports_view(data)
    assert shown["imports"]["checkout"] == ["purchases"] and text.startswith("Who imports whom\n")
    for module in data["modules"]:
        module["imports"] = []
    assert mapview.who_imports_whom(data) == []
    assert mapview.imports_view(data)[1] == "No part imports another."


def test_what_a_part_is_for_is_cut_at_sixty_and_the_share_is_said_from_a_tenth():
    data = _overview()
    data["modules"][1]["purpose"] = "p" * 90
    data["modules"][3]["share"] = 9
    lines = mapview.parts_table(data)
    assert lines[0].split() == ["part", "what", "it", "is", "for", "lines"]
    assert "p" * 59 + "… " in lines[1] and lines[1].endswith("  120   24%")
    assert lines[2].endswith("1,300   60%") and lines[3].endswith("   80")
    assert lines[4].split() == ["loyalty", "stamps", "(no", "code", "yet)"]


def test_the_size_on_a_card():
    data = _overview()
    shown, text = mapview.card(data, "checkout")
    assert (
        "  WHERE         src/yoga/checkout.py\n"
        "  SIZE          1,300 lines, 60% of the app; largest file src/yoga/checkout/pay.py (742)\n"
    ) in text
    assert (shown["lines"], shown["share"]) == (1300, 60)
    assert shown["largest_file"] == {"path": "src/yoga/checkout/pay.py", "lines": 742}
    assert "  SIZE          120 lines, 24% of the app\n" in mapview.card(data, "web")[1]
    data["modules"][1].update(lines=1, share=0)
    assert "  SIZE          1 line, 0% of the app\n" in mapview.card(data, "web")[1]
    assert "SIZE" not in mapview.card(data, "loyalty")[1]
    assert "  WHERE         no code yet\n" in mapview.card(data, "loyalty")[1]


CARD = """\
purchases
Who bought what. The only part that decides who may watch.

  BUILT WITH    SQLite
  WHERE         src/yoga/purchases.py
  SIZE          80 lines, 16% of the app
  OFFERS        may_watch(person: str, workshop: str) -> bool    Says whether they bought it.
                record(person: str, ref: str) -> None            Records a purchase. (not written yet)
  KEEPS         purchases: the SQLite file
  USED BY       checkout
  PART OF       buy-a-workshop, nightly-check
  TESTS         tests/seams/test_purchases.py (its own, missing)
                tests/uses/test_buy_a_workshop.py (buy-a-workshop)
                tests/uses/test_nightly_check.py (nightly-check, missing)"""  # noqa: E501


def test_card():
    shown, text = mapview.card(_overview(), "purchases")
    assert text == CARD
    assert shown["outside"] is False and shown["built_with"] == ["SQLite"]
    assert shown["offers"][1] == {
        "line": "record(person: str, ref: str) -> None",
        "description": "Records a purchase.",
        "stub": True,
    }
    for gone in ("PROMISES", "REACHED", "REPLIES", "READS"):
        assert gone not in text


def test_card_of_a_part_that_needs_others():
    text = mapview.card(_overview(), "checkout")[1]
    assert text.splitlines()[0] == "checkout"
    assert "  NEEDS         purchases, stripe (outside)\n" in text
    assert "  USED BY       web\n" in text
    assert "  OFFERS        nothing yet\n" in text
    # stored data that does not say where it is
    assert "  KEEPS         payments\n" in text


def test_card_of_the_part_the_entry_point_uses():
    data = _overview()
    text = mapview.card(data, "web")[1]
    assert text.splitlines()[0] == "web"
    assert "  KEEPS         cart: the session cookie\n" in text
    assert "  USED BY       the entry point\n" in text
    # what starts it from outside the code comes after who uses it
    data["modules"][1]["started_by"] = ["the yoga command"]
    assert "  USED BY       the entry point, the yoga command\n" in mapview.card(data, "web")[1]


def test_card_says_who_else_writes_what_the_part_keeps():
    data = _overview()
    data["data"][0]["also_written_by"] = ["web"]
    assert (
        "  KEEPS         purchases: the SQLite file; also written by web\n"
        in mapview.card(data, "purchases")[1]
    )


def test_card_of_a_part_that_is_run_and_one_only_the_code_has():
    data = _overview()
    data["modules"][1].update(run=True, path="scripts")
    text = mapview.card(data, "web")[1]
    assert "  WHERE         scripts\n" in text and "  RUN, NOT IMPORTED\n" in text
    assert "OFFERS" not in text
    data["modules"][1]["path"] = None
    assert "  WHERE         nothing at its path yet\n" in mapview.card(data, "web")[1]
    data["modules"].append({**_module("reports", None), "drift": "undeclared"})
    assert mapview.card(data, "reports")[1].splitlines()[:2] == ["reports", "(not agreed)"]


STRIPE = """\
stripe
Charges a card. Never stores it.

  BUILT WITH    Stripe
  WHERE         outside the app
  USED BY       checkout
  PART OF       buy-a-workshop
  TESTS         tests/seams/test_stripe.py (its own)
                tests/uses/test_buy_a_workshop.py (buy-a-workshop)"""


def test_card_of_an_outside_service():
    data = _overview()
    shown, text = mapview.card(data, "stripe")
    assert text == STRIPE
    assert shown["outside"] is True and "path" not in shown and "offers" not in shown
    # the parts it calls
    data["outside"][0]["uses"] = ["web", "checkout"]
    shown, text = mapview.card(data, "stripe")
    assert "  WHERE         outside the app\n  CALLS         web, checkout\n" in text
    assert shown["needs"] == ["web", "checkout"]


USE = """\
BUY A WORKSHOP
I pay for a workshop and can watch it.

  you       press "Buy" on a workshop page
            sees: the lesson, unlocked

  inside    the entry point → web
            web → checkout
            checkout → purchases    ▤ purchases"""


def test_use_case():
    shown, text = mapview.use_view(_overview(), "buy-a-workshop", PATHS)
    assert text == USE
    assert shown["hops"][-1] == {"from": "checkout", "to": "purchases", "stores": ["purchases"]}
    assert shown["name"] == "buy-a-workshop" and shown["served_by"][-1] == "web"


def test_use_case_not_started_by_a_person():
    text = mapview.use_view(_overview(), "nightly-check", PATHS)[1]
    assert text == (
        "NIGHTLY CHECK\n"
        "Unpaid carts are emptied.\n"
        "\n"
        "  starts when  every night\n"
        "\n"
        "  inside       the entry point → checkout\n"
        "               checkout → purchases"
    )


def test_use_case_with_no_path_in_the_code():
    """Without a `seam: use` pointer there is nothing to follow: the parts it names in
    `through` and what it stores are said apart."""
    data = _overview()
    shown, text = mapview.use_view(data, "buy-a-workshop", {})
    assert shown["hops"] == []
    assert text.splitlines()[-2:] == ["", "  stores    ▤ purchases"]
    data["uses"][0].update(through=["checkout", "stripe"], later=True)
    text = mapview.use_view(data, "buy-a-workshop", {})[1]
    assert text.splitlines()[0] == "BUY A WORKSHOP, later"
    assert text.splitlines()[-2:] == ["  through   checkout, stripe", "  stores    ▤ purchases"]
    data["uses"][1]["trigger"] = ""
    assert mapview.use_view(data, "nightly-check", {})[1] == (
        "NIGHTLY CHECK\nUnpaid carts are emptied."
    )


def test_every_use_case():
    data = _overview()
    text = mapview.use_view(data, "", PATHS)[1]
    assert text == (
        "buy-a-workshop   I pay for a workshop and can watch it.\n"
        "                 entry → web → checkout → purchases (3 hops)\n"
        "nightly-check    Unpaid carts are emptied.\n"
        "                 entry → checkout → purchases (2 hops)"
    )
    # one with no pointer names its parts, or has no path yet; one for later comes last
    data["uses"][0].update(through=["checkout", "stripe"], later=True)
    assert mapview.use_view(data, None, {})[1] == (
        "nightly-check    Unpaid carts are emptied.\n"
        "                 (no path yet)\n"
        "buy-a-workshop   later: I pay for a workshop and can watch it.\n"
        "                 through checkout, stripe\n"
        "1 use case, 1 later"
    )
    data["uses"] = []
    assert mapview.use_view(data, "", {}) == ({"uses": []}, "No use cases yet.")


def test_a_path_that_branches_starts_again_after_a_comma():
    data = _overview()
    path = drafts.Draft(hops=[("entry", "web"), ("web", "checkout"), ("web", "purchases")])
    text = mapview.use_view(data, "", {"buy-a-workshop": path})[1]
    assert text.splitlines()[1].strip() == "entry → web → checkout, web → purchases (3 hops)"


def test_what_a_use_case_needs_that_is_not_agreed_yet():
    data = _overview()
    data["agreed"] = {"parts": ["web", "checkout"], "data": [], "uses": []}
    shown, text = mapview.use_view(data, "", PATHS)
    assert text.splitlines()[2] == (
        "                 not agreed yet: parts purchases; data purchases"
    )
    assert shown["uses"][0]["not_agreed"] == {"parts": ["purchases"], "data": ["purchases"]}
    assert shown["uses"][1]["not_agreed"] == {"parts": ["purchases"], "data": []}
    # of one for later, also what is not declared yet
    data["uses"][1].update(later=True, through=["refunds"], stores=["refunds-made"])
    shown = mapview.use_view(data, "", {})[0]
    assert shown["uses"][1]["not_agreed"] == {"parts": ["refunds"], "data": ["refunds-made"]}


DATA = """\
What the app remembers
  what        owned by    where
  cart        web         the session cookie
  payments    checkout    —
  purchases   purchases   the SQLite file

  changed by  nothing yet → cart;  nothing yet → payments;  buy-a-workshop → purchases"""


def test_data():
    data = _overview()
    shown, text = mapview.data_view(data)
    assert text == DATA
    assert [d["name"] for d in shown["data"]] == ["cart", "payments", "purchases"]
    assert shown["changed_by"]["purchases"] == ["buy-a-workshop"]
    data["data"][0]["also_written_by"] = ["web", "stripe"]
    lines = mapview.data_view(data)[1].splitlines()
    assert lines[4:6] == [
        "  purchases   purchases   the SQLite file",
        "              also written by: web, stripe",
    ]
    data["data"] = []
    assert mapview.data_view(data)[1] == "What the app remembers\n  nothing yet"


@pytest.mark.parametrize(
    "call, said",
    [
        (lambda d: mapview.card(d, "nope"), "no part named 'nope'"),
        (lambda d: mapview.use_view(d, "nope", {}), "no use case named 'nope'"),
    ],
)
def test_unknown_names(call, said):
    with pytest.raises(SeamfulError, match=said):
        call(_overview())


def test_plain_words():
    data = _overview()
    texts = [
        "\n".join(mapview.parts_table(data)),
        mapview.card(data, "purchases")[1],
        mapview.card(data, "stripe")[1],
        mapview.use_view(data, "buy-a-workshop", PATHS)[1],
        mapview.use_view(data, "", PATHS)[1],
        mapview.data_view(data)[1],
    ]
    for text in texts:
        for word in ("seam", "bones", "stub", "drift"):
            assert word not in text.replace("tests/seams", "").lower()


STORE_BONES = """
[parts.store]
purpose = "Keeps the tasks"
keeps = { tasks = "a JSON file" }
"""


def test_the_command(run, todo_project):
    root = todo_project.root
    write(root, BONES, STORE_BONES)
    out = run("map", "store")[1]
    assert out.startswith("store\nKeeps the tasks\n\n")
    assert "  KEEPS         tasks: a JSON file\n" in out
    assert "  USED BY       the entry point" in out
    shown = json.loads(run("map", "store", "--json")[1])
    assert shown["name"] == "store" and shown["entry_point_uses_it"] is True
    # a file of a part is the part
    assert run("map", "src/todo/store.py")[1] == out
    code, _, err = run("map", "nope")
    assert code == 1 and "no part named 'nope'" in err
    assert run("map", "--data")[1] == (
        "What the app remembers\n"
        "  what    owned by   where\n"
        "  tasks   store      a JSON file\n"
        "\n"
        "  changed by  nothing yet → tasks\n"
    )
    assert run("map", "--use")[1] == "No use cases yet.\n"
    code, _, err = run("map", "store", "--data")
    assert code == 1 and "one thing at a time" in err
    code, _, err = run("map", "--use", "nope")
    assert code == 1 and "no use case named 'nope'" in err


def test_the_path_of_a_use_case_comes_from_the_code(run, todo_project):
    """`map --use` follows the calls from the `seam: use` pointer; the bones say no path."""
    root = todo_project.root
    use = '\n[uses.add-a-task]\nstory = "I add a task."\nsteps = ["types: todo add milk"]\n'
    write(root, BONES, STORE_BONES + use + 'stores = ["tasks"]\n')
    assert run("map", "--use")[1] == "add-a-task   I add a task.\n             (no path yet)\n"
    out = run("map", "--use", "add-a-task")[1]
    assert out.splitlines()[-2:] == ["", "  stores    ▤ tasks"]
    main = (root / "src/todo/__main__.py").read_text()
    write(root, "src/todo/__main__.py", main.replace("-> int:", "-> int:  # seam: use add-a-task"))
    assert run("map", "--use")[1] == (
        "add-a-task   I add a task.\n             entry → store (1 hop)\n"
    )
    out = run("map", "--use", "add-a-task")[1]
    assert out == (
        "ADD A TASK\n"
        "I add a task.\n"
        "\n"
        "  you       types: todo add milk\n"
        "\n"
        "  inside    the entry point → store   ▤ tasks\n"
    )
    shown = json.loads(run("map", "--use", "add-a-task", "--json")[1])
    assert shown["hops"] == [{"from": "entry", "to": "store", "stores": ["tasks"]}]
