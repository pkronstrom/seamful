"""What the tool drafts without judgment: the functions where something outside starts
the app, the path of a use case through the parts from its entry, and what each use case
still needs."""

import json
import re

import pytest
from conftest import BONES, FIX, append, write

from seamful import gitops

CLI = '''import functools

import typer

from shop import orders
from shop.orders import place as place_order

app = typer.Typer()


@app.command()
def buy(item: str) -> None:  # seam: use buy
    """Buy."""
    place_order(item)


@app.command()
def show() -> None:
    """Show."""
    print(orders.listing())


@functools.cache
def helper() -> int:
    """Help."""
    return 1


def main() -> None:
    """Run."""
    app()
'''
ORDERS = '''from shop import audit
from shop.store import Store


def place(item):
    """Place."""
    store = Store()
    store.save(item)
    _check(item)
    return item


def _check(item):
    audit.note(item)


def listing():
    """List."""
    return Store().load()
'''
STORE = '''class Store:
    """Keeps."""

    def __init__(self):
        self._open()

    def _open(self):
        # seam: writes orders
        self.rows = []

    def save(self, item):
        """Save."""

    def load(self):
        """Load."""
'''
APP = {
    "pyproject.toml": '[project]\nname = "shop"\nversion = "0"\ndependencies = []\n'
    '[project.scripts]\nshop = "shop.cli:app"\n',
    "src/shop/__init__.py": "",
    "src/shop/__main__.py": 'from shop.cli import main\n\nif __name__ == "__main__":\n    main()\n',
    "src/shop/cli.py": CLI,
    "src/shop/orders.py": ORDERS,
    "src/shop/store.py": STORE,
    "src/shop/audit.py": 'def note(item):\n    """Note."""\n',
    "tests/uses/test_buy.py": "def test_buy():\n    pass\n",
    "tests/uses/test_look.py": "def test_look():\n    pass\n",
}
SHOP = """
[parts.cli]
purpose = "The commands"
uses = ["orders"]

[parts.orders]
purpose = "Order rules"
uses = ["store", "audit", "ledger"]

[parts.store]
purpose = "Keeps orders"
keeps = { orders = "a list in memory" }

[parts.audit]
purpose = "Notes what happened"

[parts.ledger]
purpose = "Counts money"
uses = ["bank"]
keeps = { totals = "a file" }

[parts.bank]
outside = true
purpose = "Holds the money"

[uses.buy]
story = "I buy a thing."
steps = ["types: shop buy bread"]
stores = ["orders"]

[uses.look]
story = "I look at my orders."
steps = ["types: shop show"]
"""


@pytest.fixture
def shop(repo, run, monkeypatch):
    for path, text in APP.items():
        write(repo, path, text)
    write(repo, "src/shop/ledger.py", '"""Counts money."""\n')
    gitops.commit(repo, [*APP, "src/shop/ledger.py"], "the app as it was")
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", str(FIX))
    assert run("init")[0] == 0
    assert run("add", "pylang", "--adopt", "--param", "package=shop")[0] == 0
    write(repo, BONES, SHOP)
    return repo


def test_the_entries_are_found_without_judgment(run, shop):
    code, out, _ = run("map", "--entries")
    lines = out.splitlines()
    assert code == 0 and lines[0] == "Where something outside starts the app"
    assert [re.split(r" {3,}", line.strip()) for line in lines[1:]] == [
        ["cli", "app", "src/shop/cli.py:8", "the shop command"],
        ["cli", "buy", "src/shop/cli.py:12", "@app.command()", "seam: use buy"],
        ["cli", "show", "src/shop/cli.py:18", "@app.command()", "—"],
        [
            "cli",
            "main",
            "src/shop/cli.py:29",
            "called when run as a script (src/shop/__main__.py)",
        ],
    ]
    assert len({line.index("src/shop") for line in lines[1:]}) == 1  # in columns
    data = json.loads(run("map", "--entries", "--json")[1])
    assert data["entries"][1] == {
        "part": "cli",
        "name": "buy",
        "file": "src/shop/cli.py",
        "line": 12,
        "how": "@app.command()",
        "uses": ["buy"],
        "no_use": False,
    }
    # every use case it carries
    write(shop, "src/shop/cli.py", APP["src/shop/cli.py"].replace("use buy", "use buy, look"))
    assert re.search(r"@app.command\(\) +seam: use buy, look\n", run("map", "--entries")[1])
    write(shop, "src/shop/cli.py", APP["src/shop/cli.py"])
    assert "helper" not in [entry["name"] for entry in data["entries"]]
    # `app` is no function, `buy` carries a use case, `main` calls the object beside it
    assert [entry["name"] for entry in data["entries"] if entry["no_use"]] == ["show"]
    warning = "entry-no-use: 1 command or route has no use case; seamful map --entries lists it"
    assert f"  - {warning}" in run("map")[1]
    write(shop, "src/shop/cli.py", APP["src/shop/cli.py"].replace("def show", "def show2"))
    append(shop, "src/shop/cli.py", "\n\n@app.command()\ndef show():\n    show2()\n")
    append(shop, "src/shop/cli.py", "\n\n@app.command()\ndef again():\n    buy()\n")
    found = json.loads(run("check", "--json")[1])["findings"]
    listed = [f for f in found if f["code"] == "entry-no-use"]
    assert [(f["severity"], f["subject"], f["message"]) for f in listed] == [
        (
            "warn",
            "entries",
            "2 commands or routes have no use case; seamful map --entries lists them",
        )
    ]


LEDGER = '''"""Counts money."""

import atexit

import typer

jobs = typer.Typer()


@jobs.command()
def yearly() -> None:
    """A decorator registers it."""


def nightly() -> None:
    """A call at the top level registers it."""


def monthly() -> None:
    """A decorator applied by hand registers it, here inside a function."""


def closing() -> None:
    """The standard library is no framework."""


def by_hand(nightly: str) -> None:
    """Inside a function, a plain call registers nothing: the name may be its own."""
    jobs.add_command(nightly)
    jobs.command()(monthly)


atexit.register(closing)
jobs.add_command(nightly, name="nightly")
'''


def test_a_function_registered_by_a_call_is_an_entry(run, shop):
    write(shop, "src/shop/ledger.py", LEDGER)
    entries = json.loads(run("map", "--entries", "--json")[1])["entries"]
    assert [(e["name"], e["line"], e["how"]) for e in entries if e["part"] == "ledger"] == [
        ("yearly", 11, "@jobs.command()"),
        ("nightly", 15, "jobs.add_command(nightly)"),
        ("monthly", 19, "jobs.command()(monthly)"),
    ]


def test_only_an_object_of_the_app_registers_an_entry(run, shop):
    """A decorator that is an attribute of a module from outside the app is no framework
    being told to call the function; one of an object imported from the app is."""
    text = "import click\nimport tenacity\n\nfrom shop.cli import app\nfrom . import cli\n\n\n"
    text += "@tenacity.retry\ndef again():\n    pass\n\n\n"
    text += "@click.command()\ndef straight():\n    pass\n\n\n"
    text += "@app.command()\ndef imported():\n    pass\n\n\n"
    text += "@cli.app.command()\ndef through():\n    pass\n\n\n"
    text += "def handed():\n    pass\n\n\nclick.echo(handed)\n\n\n"
    text += "def build():\n    made = click.Group()\n    made.command()(handed)\n"
    write(shop, "src/shop/ledger.py", text)
    entries = json.loads(run("map", "--entries", "--json")[1])["entries"]
    assert [(e["name"], e["how"]) for e in entries if e["part"] == "ledger"] == [
        ("imported", "@app.command()"),
        ("through", "@cli.app.command()"),
        ("handed", "made.command()(handed)"),
    ]


def test_an_entry_is_in_use_and_its_part_is_started(run, shop):
    write(
        shop,
        BONES,
        SHOP.replace('uses = ["store", "audit", "ledger"]', 'uses = ["store", "audit"]'),
    )
    write(shop, "src/shop/ledger.py", LEDGER)
    found = json.loads(run("map", "--json")[1])["findings"]
    unused = [f["subject"] for f in found if f["code"] in ("unused-export", "unused-part")]
    assert unused == ["ledger: closing", "ledger: by_hand"]
    write(shop, "src/shop/ledger.py", LEDGER.split("@jobs")[0] + "def alone():\n    pass\n")
    found = json.loads(run("map", "--json")[1])["findings"]
    unused = [f["subject"] for f in found if f["code"] in ("unused-export", "unused-part")]
    assert unused == ["ledger: alone", "ledger"]


PATH = "The path it follows: entry → cli → orders → store, orders → audit\n"
NOT_FOLLOWED = "A draft: 1 call through an object or a name built at run time was not followed.\n"


def test_a_draft_follows_direct_calls_from_the_entry_through_the_parts(run, shop):
    """The block is the use case whole: its words as the bones have them, and what it
    stores as the bones and the draft say; the path is said under it, and is no part of
    the block."""
    write(shop, BONES, SHOP.replace('stores = ["orders"]', 'stores = ["totals"]'))
    code, out, _ = run("map", "--use", "buy", "--draft")
    assert code == 0 and out == (
        "BUY, drafted from buy (src/shop/cli.py:12)\n"
        "  [uses.buy]\n"
        '  story = "I buy a thing."\n'
        '  steps = ["types: shop buy bread"]\n'
        '  stores = ["totals", "orders"]\n'
        '  through = ["ledger"]\n'
        "\n" + PATH + "Differs from what the bones say it stores\n"
        "  + orders   the draft finds it, the bones do not say it\n"
        "  - totals   the bones say it, the draft does not find it\n" + NOT_FOLLOWED
    )
    data = json.loads(run("map", "--use", "buy", "--draft", "--json")[1])
    assert data["hops"] == [
        {"from": "entry", "to": "cli"},
        {"from": "cli", "to": "orders"},
        {"from": "orders", "to": "store"},
        {"from": "orders", "to": "audit"},
    ]
    assert data["stores"] == ["orders"] and data["not_followed"] == 1
    assert data["differs"] == {"added": ["orders"], "missing": ["totals"]}
    assert data["entries"] == [{"name": "buy", "file": "src/shop/cli.py", "line": 12}]
    assert data["block"] == [
        "[uses.buy]",
        'story = "I buy a thing."',
        'steps = ["types: shop buy bread"]',
        'stores = ["totals", "orders"]',  # what the bones say is kept: a draft misses
        'through = ["ledger"]',
    ]


def test_a_pointer_on_a_statement_drafts_from_that_statement(run, shop):
    main = (
        "import sys\n\nfrom shop import audit, orders\n\n\n"
        "def main() -> None:\n"
        '    """Run."""\n'
        '    if sys.argv[1] == "buy":  # seam: use buy\n'
        "        orders.place(sys.argv[2])\n"
        "    else:\n"
        "        audit.note(1)\n"
    )
    write(shop, "src/shop/cli.py", main)
    data = json.loads(run("map", "--use", "buy", "--draft", "--json")[1])
    assert data["hops"][:2] == [{"from": "entry", "to": "cli"}, {"from": "cli", "to": "orders"}]
    assert {"from": "cli", "to": "audit"} not in data["hops"]
    assert data["entries"] == [{"name": "main", "file": "src/shop/cli.py", "line": 8}]


def _hops(run) -> list[str]:
    data = json.loads(run("map", "--use", "buy", "--draft", "--json")[1])
    return [f"{hop['from']} -> {hop['to']}" for hop in data["hops"]], data["stores"]


def test_a_draft_follows_a_nested_definition_only_when_it_is_named(run, shop):
    orders = (
        "from shop import audit, store\n\n\n"
        "def place(item):\n"
        '    """Place."""\n'
        "    def later():\n"
        "        # seam: writes orders\n"
        "        audit.note(item)\n\n"
        "    class Kept:\n"
        "        def keep(self):\n"
        "            store.Store()\n\n"
        "    return item\n"
    )
    write(shop, "src/shop/orders.py", orders)
    assert _hops(run) == (["entry -> cli", "cli -> orders"], [])
    # called, returned or handed on, it runs: its calls and what it writes are found
    for named in ("later()", "return later", "audit.note(later)"):
        write(shop, "src/shop/orders.py", orders.replace("return item", named))
        assert _hops(run) == (["entry -> cli", "cli -> orders", "orders -> audit"], ["orders"])
    write(shop, "src/shop/orders.py", orders.replace("return item", "return Kept().keep()"))
    assert _hops(run)[0] == ["entry -> cli", "cli -> orders"]  # making one runs no method
    # a lambda runs where it is written
    write(shop, "src/shop/orders.py", orders.replace("return item", "return lambda: audit.note(1)"))
    assert _hops(run)[0] == ["entry -> cli", "cli -> orders", "orders -> audit"]


def test_an_import_inside_a_function_binds_inside_that_function_only(run, shop):
    cli = (
        "from shop.orders import place\n\n\n"
        "def buy(item):  # seam: use buy\n"
        '    """Buy."""\n'
        "    place(item)\n\n\n"
        "def other(item):\n"
        '    """Other."""\n'
        "    from shop.audit import note as place\n\n"
        "    place(item)\n"
    )
    write(shop, "src/shop/cli.py", cli)
    assert _hops(run)[0] == ["entry -> cli", "cli -> orders", "orders -> store", "orders -> audit"]
    # inside the function that imports it, and inside what that function defines, it holds
    write(
        shop,
        "src/shop/cli.py",
        cli.replace("# seam: use buy", "").replace(
            "def other(item):", "def other(item):  # seam: use buy"
        ),
    )
    assert _hops(run)[0] == ["entry -> cli", "cli -> audit"]
    nested = "    def inner():\n        from shop.audit import note\n\n        place(item)\n"
    nested += "        note(1)\n\n    inner()\n\n\ndef other"
    inner = cli.replace("    place(item)\n\n\ndef other", nested)
    write(shop, "src/shop/cli.py", inner)
    assert _hops(run)[0] == [
        "entry -> cli",
        "cli -> orders",
        "orders -> store",
        "orders -> audit",
        "cli -> audit",
    ]


def test_only_name_equal_to_main_is_a_main_guard(run, shop):
    def scripts(guard: str) -> list[str]:
        write(shop, "src/shop/ledger.py", f"def tidy():\n    pass\n\n\n{guard}\n    tidy()\n")
        entries = json.loads(run("map", "--entries", "--json")[1])["entries"]
        return [e["name"] for e in entries if e["how"] == "called when run as a script"]

    assert scripts('if __name__ == "__main__":') == ["tidy"]
    assert scripts('if "__main__" == __name__:') == ["tidy"]
    assert scripts('if __name__ != "__main__":') == []
    assert scripts('if __name__ == "shop.ledger":') == []
    assert scripts('if __name__ in ("__main__",):') == []


def test_a_draft_needs_a_use_case_with_a_pointer(run, shop):
    code, _, err = run("map", "--use", "look", "--draft")
    assert code == 1 and (
        "use case look has no `seam: use look` pointer in a part: put one on the function "
        "where it enters the code" in err
    )
    code, _, err = run("map", "--use", "nope", "--draft")
    assert code == 1 and "use case nope has no `seam: use nope` pointer in a part" in err
    code, _, err = run("map", "--use", "--draft")
    assert code == 1 and "--draft goes with --use <name>" in err
    code, _, err = run("map", "--draft")
    assert code == 1 and "--draft goes with --use <name>" in err


def test_a_draft_that_matches_the_bones_says_so(run, shop):
    code, out, _ = run("map", "--use", "buy", "--draft")
    assert code == 0 and out == (
        "BUY, drafted from buy (src/shop/cli.py:12)\n"
        "  [uses.buy]\n"
        '  story = "I buy a thing."\n'
        '  steps = ["types: shop buy bread"]\n'
        '  stores = ["orders"]\n'
        "\n" + PATH + "It stores what the bones say.\n" + NOT_FOLLOWED
    )
    data = json.loads(run("map", "--use", "buy", "--draft", "--json")[1])
    assert data["differs"] == {"added": [], "missing": []} and data["through"] == []


def test_a_draft_keeps_the_words_the_bones_have(run, shop):
    """A use case that something other than a person starts says so in words: the block
    keeps them, with its story."""
    text = SHOP.replace('steps = ["types: shop buy bread"]', 'trigger = "every night at two"')
    write(shop, BONES, text)
    block = json.loads(run("map", "--use", "buy", "--draft", "--json")[1])["block"]
    assert block[:2] == ["[uses.buy]", 'story = "I buy a thing."']
    assert 'trigger = "every night at two"' in block and block[-1] == 'stores = ["orders"]'


def _through(run) -> tuple[list[str], list[str]]:
    data = json.loads(run("map", "--use", "buy", "--draft", "--json")[1])
    return data["stores"], data["through"]


def test_a_draft_names_in_through_the_keeper_the_imports_do_not_reach(run, shop):
    """`through` is suggested only for the part that keeps something the use case stores
    and that the imports do not reach from where it enters the code."""
    assert _through(run) == (["orders"], [])
    assert "through =" not in run("map", "--use", "buy", "--draft")[1]
    # orders writes what ledger keeps, and imports nothing of ledger
    wrote = ORDERS.replace(
        "    audit.note(item)", "    # seam: writes totals\n    audit.note(item)"
    )
    write(shop, "src/shop/orders.py", wrote)
    assert _through(run) == (["orders", "totals"], ["ledger"])
    out = run("map", "--use", "buy", "--draft")[1]
    assert '  stores = ["orders", "totals"]\n  through = ["ledger"]\n\n' in out
    assert "  + totals   the draft finds it, the bones do not say it\n" in out
    # reached through an import, its keeper needs no naming
    write(shop, "src/shop/orders.py", wrote.replace("import audit", "import audit, ledger"))
    assert _through(run) == (["orders", "totals"], [])


def test_a_draft_keeps_the_parts_the_bones_name_in_through(run, shop):
    named = 'stores = ["orders"]\nthrough = ["audit", "bank"]'
    write(shop, BONES, SHOP.replace('stores = ["orders"]', named))
    assert _through(run) == (["orders"], ["audit", "bank"])
    out = run("map", "--use", "buy", "--draft")[1]
    assert '  stores = ["orders"]\n  through = ["audit", "bank"]\n\n' in out
    # and adds the keeper that neither they nor the imports reach, once
    write(shop, BONES, SHOP.replace('stores = ["orders"]', named.replace("orders", "totals")))
    assert _through(run) == (["orders"], ["audit", "bank", "ledger"])
    named = named.replace("orders", "totals").replace('"bank"', '"ledger"')
    write(shop, BONES, SHOP.replace('stores = ["orders"]', named))
    assert _through(run) == (["orders"], ["audit", "ledger"])


def test_the_list_of_use_cases_says_what_each_still_needs(run, shop):
    out = run("map", "--use")[1]
    # the path is the one followed from the code; one with no pointer has none yet.
    # Nothing is agreed yet: nothing is said about what is not agreed
    assert out == (
        "buy    I buy a thing.\n"
        "       entry → cli → orders → store, orders → audit (4 hops)\n"
        "look   I look at my orders.\n"
        "       (no path yet)\n"
    )
    assert run("agree", "the shop")[0] == 0
    text = (shop / BONES).read_text()
    text += '\n[parts.mail]\npurpose = "Sends"\nuses = ["post"]\n'
    text += 'keeps = { receipts = "the outbox" }\n'
    text += '\n[parts.post]\noutside = true\npurpose = "Carries the mail"\n'
    text += (
        '\n[uses.confirm]\nstory = "I get a receipt."\nsteps = ["sees: a mail"]\n'
        'through = ["orders", "mail", "post"]\n'
        'stores = ["receipts"]\n'
    )
    write(shop, BONES, text)
    # what is not agreed yet is said of a use case that is not agreed yet, and of no other
    assert run("map", "--use")[1] == (
        "buy       I buy a thing.\n"
        "          entry → cli → orders → store, orders → audit (4 hops)\n"
        "look      I look at my orders.\n"
        "          (no path yet)\n"
        "confirm   I get a receipt.\n"
        "          through orders, mail, post\n"
        "          not agreed yet: parts mail, post; data receipts\n"
    )
    data = json.loads(run("map", "--use", "--json")[1])
    by_name = {use["name"]: use for use in data["uses"]}
    assert by_name["confirm"]["not_agreed"] == {"parts": ["mail", "post"], "data": ["receipts"]}
    assert by_name["confirm"]["hops"] == []
    assert by_name["buy"]["not_agreed"] == {"parts": [], "data": []}
    assert len(by_name["buy"]["hops"]) == 4
    assert by_name["buy"]["hops"][2] == {"from": "orders", "to": "store", "stores": ["orders"]}


def test_one_use_case_is_followed_from_its_pointer(run, shop):
    assert run("map", "--use", "buy")[1] == (
        "BUY\n"
        "I buy a thing.\n"
        "\n"
        "  you       types: shop buy bread\n"
        "\n"
        "  inside    the entry point → cli\n"
        "            cli → orders\n"
        "            orders → store          ▤ orders\n"
        "            orders → audit\n"
    )
    # one with no pointer has no path: only its words
    assert run("map", "--use", "look")[1] == (
        "LOOK\nI look at my orders.\n\n  you       types: shop show\n"
    )


def test_the_parameters_of_an_entry_are_no_part_of_the_shape(run, shop):
    assert run("agree", "the shop")[0] == 0
    recorded = (shop / ".seamful/shapes/interfaces.txt").read_text()
    # what a framework calls is recorded by name; what another part calls, whole
    assert "[cli]\nbuy(…)\nhelper() -> int\nmain(…)\nshow(…)\n" in recorded
    write(shop, "src/shop/cli.py", CLI.replace("(item: str)", "(item: str, gift: bool = False)"))
    assert run("agree", "--dry-run")[1].splitlines()[-1] == "Nothing would change in the shape."
    assert run("check")[0] == 0
    # its card still shows the whole signature
    assert "buy(item: str, gift: bool = False) -> None" in run("map", "cli")[1]


def test_a_draft_before_the_use_case_is_in_the_bones_is_its_whole_block(run, shop):
    write(
        shop,
        "src/shop/cli.py",
        CLI.replace("def show() -> None:", "def show() -> None:  # seam: use peek"),
    )
    code, out, _ = run("map", "--use", "peek", "--draft")
    assert code == 0 and out == (
        "PEEK, drafted from show (src/shop/cli.py:18)\n"
        "  [uses.peek]\n"
        '  story = "…"\n'
        '  steps = ["…"]\n'
        '  stores = ["orders"]\n'
        "\n"
        "The path it follows: entry → cli → orders → store\n"
        "Not in the bones yet: paste this into .seamful/bones.toml and write the words.\n"
        + NOT_FOLLOWED
    )
    assert json.loads(run("map", "--use", "peek", "--draft", "--json")[1])["declared"] is False
    assert json.loads(run("map", "--use", "buy", "--draft", "--json")[1])["declared"] is True
    # the pointer alone agrees nothing
    code, out, _ = run("agree", "--dry-run")
    assert code == 1
    assert "pointer-unknown: seam: use peek at src/shop/cli.py:18 names no use case" in out
    # pasted, the block is a use case the bones can hold
    block = json.loads(run("map", "--use", "peek", "--draft", "--json")[1])["block"]
    write(shop, BONES, SHOP + "\n" + "\n".join(block) + "\n")
    assert run("map", "--use", "peek")[1].splitlines()[:2] == ["PEEK", "…"]
    assert "pointer-unknown" not in run("agree", "--dry-run")[1]


LATER = """
[uses.refund]
later = true
story = "I get my money back."
through = ["cli", "refunds", "bank"]
stores = ["refunds-made"]
"""


def test_a_use_case_for_later_is_the_plan_and_not_the_shape(run, shop):
    def warnings() -> list[str]:
        found = json.loads(run("map", "--json")[1])["findings"]
        return [f["message"] for f in found if f["severity"] == "warn"]

    assert run("agree", "the shop")[0] == 0
    before = warnings()
    assert "data totals is stored by no use case" in before
    assert sum(message.startswith("part bank serves no use case: ") for message in before) == 1
    write(shop, BONES, (shop / BONES).read_text() + LATER)
    # no test, no pointer, names that nothing declares; and what only it reaches serves none
    assert warnings() == before
    code, out, _ = run("agree", "--dry-run")
    assert code == 0 and out.splitlines() == [
        "Planned for later: refund. I get my money back.",
        "This change:  the same weight",
        "The app now:  5 parts  5 connections  1 outside service  9 functions  0 dependencies  "
        "50 lines  2 use cases",
        "No yes needed: only functions, fields and small details change.",
    ]
    assert run("map", "--use")[1].splitlines()[-4:] == [
        "refund   later: I get my money back.",
        "         through cli, refunds, bank",
        "         not agreed yet: parts refunds; data refunds-made",
        "2 use cases, 1 later",
    ]
    listed = json.loads(run("map", "--use", "--json")[1])["uses"]
    assert [(use["name"], use["later"]) for use in listed][-1] == ("refund", True)
    assert run("map", "--use", "refund")[1] == (
        "REFUND, later\n"
        "I get my money back.\n"
        "\n"
        "  through   cli, refunds, bank\n"
        "  stores    ▤ refunds-made\n"
    )
    assert run("agree", "a refund is planned")[0] == 0
    # a changed plan is a line; built, it is a new use case with all one requires
    write(shop, BONES, (shop / BONES).read_text().replace("my money back", "it all back"))
    out = run("agree", "--dry-run")[1]
    assert "The plan for refund changed.\n" in out and "No yes needed" in out
    write(shop, BONES, (shop / BONES).read_text().replace("later = true\n", ""))
    code, out, _ = run("agree", "--dry-run")
    assert code == 1 and "New use case: refund. I get it all back.\n" in out
    assert "use case refund: through names refunds, which is not a declared part" in out
    assert "use case refund: stores refunds-made, which no part keeps" in out
    assert "use-no-test: tests/uses/test_refund.py: use case refund has no test" in out
    write(shop, BONES, (shop / BONES).read_text().split("[uses.refund]")[0])
    out = run("agree", "--dry-run")[1]
    assert "No longer planned: refund.\n" in out and "No yes needed" in out


def test_a_use_case_for_later_is_on_no_card(run, shop):
    """It is the plan: a part it names in `through` is no part of it yet."""
    write(shop, BONES, SHOP + LATER)
    assert "refund" not in run("map", "cli")[1]
    assert json.loads(run("map", "cli", "--json")[1])["part_of"] == ["buy"]


def test_a_use_case_says_which_others_its_function_carries(run, shop):
    assert "shares" not in run("map", "--use", "buy")[1]
    write(shop, "src/shop/cli.py", APP["src/shop/cli.py"].replace("use buy", "use buy, look"))
    code, out, _ = run("map", "--use", "buy")
    assert code == 0 and out.splitlines()[-1].split() == [
        "shares",
        *"the function where it enters with look".split(),
    ]
    assert json.loads(run("map", "--use", "look", "--json")[1])["shares"] == ["buy"]
