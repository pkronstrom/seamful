import pytest

from seamful import bones, gitops
from seamful.bones import Bones, MisfitSpec, PartSpec, UseSpec
from seamful.errors import SeamfulError
from seamful.project import Project

# An excerpt of some bones: a part, and a service outside the app.
EXAMPLE = """
[parts.journal]
purpose = "The record of the day. The only part that stores what happened."
uses = ["clock", "turbo"]        # the parts its code may import; default []
keeps = { journal = "SQLite file, ~/.local/share/nyt/journal.db" }   # free text: where it lives
built_with = ["SQLite"]

[parts.turbo]                    # a service outside the app
outside = true
purpose = "The model server on this machine. It may be absent."   # required, like any part
uses = ["assistant"]             # optional: the parts it calls
"""


def codes(found):
    return [f.code for f in found]


def test_example_parses_with_defaults():
    parsed = bones.parse(EXAMPLE)
    assert parsed.parts == {
        "journal": PartSpec(
            "journal",
            "The record of the day. The only part that stores what happened.",
            ("clock", "turbo"),
            {"journal": "SQLite file, ~/.local/share/nyt/journal.db"},
            built_with=("SQLite",),
        ),
        "turbo": PartSpec(
            "turbo",
            "The model server on this machine. It may be absent.",
            ("assistant",),
            outside=True,
        ),
    }
    journal = parsed.parts["journal"]
    assert journal.outside is False and journal.path is None and journal.test is None
    assert parsed.parts["turbo"].keeps == {} and parsed.parts["turbo"].built_with == ()
    assert parsed.uses == {} and parsed.misfit == ()


def test_example_findings_name_each_problem():
    # the example is an excerpt: `clock` and `assistant` are not declared in it
    found = bones.findings(bones.parse(EXAMPLE))
    assert all(code == "bones-invalid" for code in codes(found))
    assert all(f.severity == "fail" for f in found)
    assert sorted(f.message for f in found) == [
        "part journal: uses names clock, which is not a declared part",
        "part turbo: uses names assistant, which is not a declared part",
    ]


MINIMAL = """
[parts.store]
purpose = "Keeps the tasks"
keeps = { tasks = "a file" }

[parts.cli]
purpose = "Commands"
uses = ["store"]
"""


def test_minimal_file_has_no_findings():
    parsed = bones.parse(MINIMAL)
    assert parsed.parts["store"].uses == () and parsed.parts["cli"].keeps == {}
    assert bones.findings(parsed) == []


@pytest.mark.parametrize(
    "extra, message",
    [
        ('[parts.x]\npurpose = ""\n', "part x has no purpose"),
        ("[parts.x]\n", "part x has no purpose"),
        (
            '[parts.x]\npurpose = "X"\nuses = ["nope"]\n',
            "part x: uses names nope, which is not a declared part",
        ),
        ("[parts.pay]\noutside = true\n", "part pay has no purpose"),
        (
            '[parts.pay]\noutside = true\npurpose = "Charges"\nuses = ["nope"]\n',
            "part pay: uses names nope, which is not a declared part",
        ),
        (
            '[parts.x]\npurpose = "X"\nkeeps = { tasks = "another file" }\n',
            "data tasks is kept by both store and x",
        ),
        (
            '[parts.pay]\noutside = true\npurpose = "Charges"\npath = "scripts"\n',
            "part pay is outside the app; it cannot have a path",
        ),
        (
            '[parts.jobs]\npurpose = "Jobs"\npath = "scripts"\n'
            '[parts.x]\npurpose = "X"\nuses = ["jobs"]\n',
            "part x: uses names jobs, which is run, not imported",
        ),
        (
            '[parts.jobs]\npurpose = "Jobs"\npath = "../scripts"\n',
            "part jobs: path ../scripts is not a path inside the project",
        ),
    ],
)
def test_each_finding(extra, message):
    found = bones.findings(bones.parse(MINIMAL + extra))
    assert codes(found) == ["bones-invalid"]
    assert found[0].message == message and found[0].path == ".seamful/bones.toml"


def test_a_part_with_no_purpose_is_about_its_purpose():
    found = bones.findings(bones.parse(MINIMAL + "[parts.x]\n"))
    assert [f.subject for f in found] == ["x: purpose"]
    other = bones.findings(bones.parse(MINIMAL + '[parts.x]\npurpose = "X"\nuses = ["nope"]\n'))
    assert [f.subject for f in other] == [".seamful/bones.toml"]


def test_outside_with_all_fields():
    text = (
        MINIMAL + '[parts.stripe]\noutside = true\npurpose = "Charges cards."\n'
        'uses = ["store"]\nbuilt_with = ["HTTP"]\ntest = "tests/test_stripe.py"\n'
    )
    parsed = bones.parse(text)
    stripe = PartSpec(
        "stripe",
        "Charges cards.",
        ("store",),
        outside=True,
        built_with=("HTTP",),
        test="tests/test_stripe.py",
    )
    assert parsed.parts["stripe"] == stripe
    assert bones.findings(parsed) == []
    # an outside part is a part: it is told from those with code by `outside`
    assert parsed.outside == {"stripe": stripe}
    assert set(parsed.code) == {"store", "cli"}
    assert bones.with_own_test(parsed) == [stripe]


def test_what_the_bones_answer():
    parsed = bones.parse(
        MINIMAL + '[parts."shop/orders"]\npurpose = "Order rules"\nuses = ["store"]\n'
        'keeps = { orders = "a table" }\n'
        '[[misfit]]\nkind = "import-not-allowed"\nabout = "store -> cli"\nwhy = "for now"\n'
        '[[misfit]]\nkind = "cycle"\nabout = "a, b"\n'
    )
    # a nested part is named by where it lives under the package
    assert parsed.parts["shop/orders"].name == "shop/orders"
    assert parsed.keepers == {"tasks": "store", "orders": "shop/orders"}
    assert parsed.users("store") == ["cli", "shop/orders"] and parsed.users("cli") == []
    assert parsed.misfit == (
        MisfitSpec("import-not-allowed", "store -> cli", "for now"),
        MisfitSpec("cycle", "a, b", ""),
    )
    assert parsed.accepts("import-not-allowed", "store -> cli")
    assert not parsed.accepts("import-not-allowed", "cli -> store")
    assert not parsed.accepts("private-reach", "store -> cli")
    # an entry with no reason accepts nothing
    assert not parsed.accepts("cycle", "a, b")


def test_ends():
    assert bones.ends("orders -> web") == ("orders", "web")
    assert bones.ends("shop/orders->web") == ("shop/orders", "web")
    assert bones.ends("orders web") is None and bones.ends("orders -> ") is None
    assert bones.ends("a -> b -> c") is None
    assert bones.ends("orders: web", ":") == ("orders", "web")
    assert bones.ends("orders", ":") is None


@pytest.mark.parametrize(
    "text",
    [
        "[parts\n",
        'parts = "store"\n',
        "[parts]\nstore = 1\n",
        "[parts.x]\nuses = 'cli'\n",
        "[parts.x]\noutside = 'yes'\n",
        "[parts.x]\noutside = 1\n",
        "[parts.x]\nuses = [1]\n",
        "[parts.x]\npurpose = 3\n",
        "[parts.x]\ntest = 3\n",
        "[parts.x]\npath = []\n",
        '[parts.x]\nkeeps = "tasks"\n',
        "[parts.x]\nkeeps = { tasks = 1 }\n",
        "[parts.x]\nbuilt_with = 'SQLite'\n",
        'uses = "x"\n',
        "[uses.x]\nstory = 3\n",
        "[uses.x]\nsteps = 'a'\n",
        "[uses.x]\nlater = 'yes'\n",
        "[uses.x]\nthrough = 'cli'\n",
        "misfit = 3\n",
        "[misfit]\nkind = 'cycle'\n",
        "[[misfit]]\nkind = 3\n",
    ],
)
def test_malformed_is_an_error(text):
    with pytest.raises(SeamfulError, match=r"^\.seamful/bones\.toml: "):
        bones.parse(text)


@pytest.mark.parametrize(
    "text, message",
    [
        ('[part.x]\npurpose = "p"\n', "unknown section [part]; expected parts, uses or misfit"),
        ('[modules.x]\npurpose = "p"\n', "unknown section [modules]"),
        ('[parts.x]\npurpose = "p"\n[outside.y]\n', "unknown section [outside]"),
        ('[data.d]\nowner = "p"\n', "unknown section [data]"),
        ('[areas.a]\npurpose = "p"\n', "unknown section [areas]"),
        ('[parts.x]\npurpose = "p"\npurpos = "q"\n', "parts.x: unknown field `purpos`"),
        ('[parts.x]\npurpose = "p"\nused_by = []\n', "parts.x: unknown field `used_by`"),
        ('[parts.x]\npurpose = "p"\ncontract = "c"\n', "parts.x: unknown field `contract`"),
        ('[uses.x]\nstory = "s"\nflow = []\n', "uses.x: unknown field `flow`"),
        ('[[misfit]]\nfinding = "cycle"\n', "misfit entry 1: unknown field `finding`"),
    ],
)
def test_unknown_sections_and_fields_are_errors(text, message):
    with pytest.raises(SeamfulError) as error:
        bones.parse(text)
    assert message in str(error.value)


def test_load_missing_file_is_empty(tmp_path):
    assert bones.load(Project(tmp_path)) == Bones() == Bones({}, {}, ())


def test_load_reads_the_file(tmp_path):
    (tmp_path / ".seamful").mkdir()
    (tmp_path / ".seamful/bones.toml").write_text(MINIMAL)
    assert set(bones.load(Project(tmp_path)).parts) == {"store", "cli"}


SUGGEST = {
    "parts": {
        "store": {"purpose": "Keeps the tasks", "uses": []},
        "mail": {"outside": True, "purpose": "Sends mail.", "uses": ["store"]},
    },
}


@pytest.fixture
def bare(tmp_path) -> Project:
    (tmp_path / ".seamful").mkdir()
    return Project(tmp_path)


def test_draft_creates_the_file_with_the_header(bare):
    assert bones.draft(bare, SUGGEST) is True
    text = bare.bones_path.read_text()
    assert text.startswith(bones.HEADER)
    parsed = bones.parse(text)
    assert parsed.parts["store"].purpose == "Keeps the tasks"
    assert parsed.outside["mail"].purpose == "Sends mail."
    assert bones.findings(parsed) == []


def test_draft_keeps_existing_entries_and_comments(bare):
    bare.bones_path.write_text(
        bones.HEADER + "\n# hand-written: why store is separate\n"
        '[parts.store]\npurpose = "Mine"  # keep this\n'
    )
    assert bones.draft(bare, SUGGEST) is True
    text = bare.bones_path.read_text()
    assert "# hand-written: why store is separate" in text
    assert 'purpose = "Mine"  # keep this' in text
    assert "Keeps the tasks" not in text
    assert bones.parse(text).outside["mail"].uses == ("store",)
    before = bare.bones_path.read_bytes()
    assert bones.draft(bare, SUGGEST) is False
    assert bare.bones_path.read_bytes() == before


def test_draft_with_nothing_to_suggest_changes_nothing(bare):
    bare.bones_path.write_text(bones.HEADER)
    assert bones.draft(bare, {}) is False


def test_the_header_is_comments_only_and_parses_empty():
    assert all(line.startswith("#") or not line for line in bones.HEADER.splitlines())
    assert bones.parse(bones.HEADER) == Bones()
    uncommented = "\n".join(
        line.removeprefix("# ").split("  #")[0]
        for line in bones.HEADER.splitlines()
        if line.startswith("# [") or line.startswith("# ") and " = " in line
    )
    example = bones.parse(uncommented)
    assert set(example.code) == {"orders", "plugins"} and set(example.outside) == {"stripe"}
    assert example.parts["plugins"].each == bones.Each(("api",), "plugins")
    assert example.parts["plugins"].members == ("menu",)
    assert example.parts["orders"].uses == ("store", "stripe")
    assert example.keepers == {"orders": "orders"}
    assert example.uses["check-in"] == UseSpec(
        "check-in",
        "I type what I'm starting and it records the time.",
        ("types: nyt fixing the login bug", "sees: the time"),
        stores=("orders",),
    )
    assert example.misfit == (
        MisfitSpec(
            "import-not-allowed",
            "orders -> web",
            "web still formats the total; moving it is planned",
        ),
    )
    # every kind the header says an entry can have is one the bones can hold
    assert {"import-not-allowed", "private-reach", "second-writer", "twin", "fused"} <= set(
        bones.IN_BONES
    )


def test_only_what_names_a_test_has_one_of_its_own():
    store = PartSpec("task-store", "Keeps tasks")
    named = PartSpec("mail", "Sends mail", ("task-store",), outside=True, test="tests/t.py")
    declared = bones.Bones({"task-store": store, "mail": named})
    assert bones.with_own_test(declared) == [named]


def test_agreed_text_is_what_the_last_agree_commit_holds(repo):
    project = Project(repo)
    (repo / ".seamful").mkdir()
    assert bones.agreed_text(project) is None
    project.bones_path.write_text(MINIMAL)
    assert bones.agreed_text(project) is None
    gitops.commit(repo, [".seamful/bones.toml"], "chore: by hand")
    assert bones.agreed_text(project) is None
    gitops.commit_all(repo, "agree: x")
    project.bones_path.write_text("changed\n")
    gitops.commit(repo, [".seamful/bones.toml"], "chore: by hand again")
    assert bones.agreed_text(project) == MINIMAL
