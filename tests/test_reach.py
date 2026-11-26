"""One part reading another's private names: a warning."""

import json

import pytest
from conftest import BONES, append, write

from seamful import check
from seamful.extract import python

FACTORY = "_cache = {}\n\n\ndef _build():\n    return 1\n"


def _tree(root, files: dict[str, str]) -> None:
    base = {
        "src/pkg/__init__.py": "",
        "src/pkg/b/__init__.py": "_secret = 1\n",
        "src/pkg/b/factory.py": FACTORY,
    }
    for relative, text in {**base, **files}.items():
        write(root, relative, text)


def _reaches(root, nested=()) -> list[tuple]:
    found = python.private_reaches(root, "src/pkg", nested)
    return [(r.source, r.target, r.name, r.file, r.line) for r in found]


@pytest.mark.parametrize(
    "source, expected",
    [
        ("from pkg.b import _secret\n", [("_secret", 1)]),
        ("from pkg.b.factory import _build, _cache as c\n", [("_build", 1), ("_cache", 1)]),
        ("from .b.factory import _build\n", [("_build", 1)]),
        (
            "import pkg.b.factory as pf\n\nx = pf._build()\npf._cache = {}\n",
            [("_build", 3), ("_cache", 4)],
        ),
        ("from pkg.b import factory\n\nx = factory._build\n", [("_build", 3)]),
        (
            "from pkg import b\n\nx = b._secret\ny = b.factory._cache\n",
            [("_secret", 3), ("_cache", 4)],
        ),
        ("from . import b as other\n\nx = other._secret\n", [("_secret", 3)]),
        ("from .b import factory as f\n\n\ndef go():\n    return f._build()\n", [("_build", 5)]),
        ("import pkg.b.factory\n\nx = pkg.b.factory._build()\n", [("_build", 3)]),
        ("import pkg.b\n\nx = pkg.b._secret\n", [("_secret", 3)]),
    ],
)
def test_every_way_of_reaching_in(tmp_path, source, expected):
    _tree(tmp_path, {"src/pkg/a.py": source})
    assert _reaches(tmp_path) == [("a", "b", name, "src/pkg/a.py", line) for name, line in expected]


@pytest.mark.parametrize(
    "source",
    [
        "from pkg.b import factory\n\n\nclass A:\n    def go(self):\n        return self._x\n",
        "from pkg.b import factory\n\nx = factory.__doc__\ny = factory.build\n",
        "from pkg.b.factory import __version__, build\n",
        "import os\n\nx = os._exit\n",
        # an object, in a file that imports nothing of b
        "factory = object()\nx = factory._build\n",
        # a name b does not define, and one this part defines too
        "from pkg.b.factory import build\n\nx = build()._other\n",
        "from pkg.b.factory import build\n\n_cache = 1\nx = build()._cache\n",
        "from pkg.b.factory import build\n\n\nclass A:\n    def go(self):\n"
        "        self._cache = cls._build\n",
    ],
)
def test_what_is_not_reaching_in(tmp_path, source):
    _tree(tmp_path, {"src/pkg/a.py": source})
    assert _reaches(tmp_path) == []


def test_a_private_name_reached_through_an_object(tmp_path):
    """Whatever the object is: the name is private in one part the file imports from."""
    source = "from pkg.b.factory import build\n\nthing = build()\nx = thing._cache\n"
    source += "y = thing.inner._build()\nz = thing._held\n"
    files = {"src/pkg/a.py": source, "src/pkg/b/held.py": "class H:\n    def go(self):\n"}
    files["src/pkg/b/held.py"] += "        self._held = 1\n"
    _tree(tmp_path, files)
    expected = [("_cache", 4), ("_build", 5), ("_held", 6)]
    assert _reaches(tmp_path) == [("a", "b", name, "src/pkg/a.py", line) for name, line in expected]
    # two parts the file imports define the name: nothing says whose it is
    write(tmp_path, "src/pkg/c.py", "_cache = _held = 1\n")
    write(tmp_path, "src/pkg/a.py", "from pkg import c\n" + source)
    assert [r[2] for r in _reaches(tmp_path)] == ["_build"]


def test_a_test_that_reaches_past_what_a_part_offers(run, todo_project):
    root = todo_project.root
    append(root, "src/todo/store.py", "\n_rows = []\n\n\ndef _open():\n    return 1\n")
    write(root, "tests/test_one.py", "from todo.store import _open, add_task\n")
    write(root, "tests/test_two.py", "from todo import store\n\nx = store._rows\ny = store._rows\n")
    found = check.run_checks(todo_project, commands=False).findings
    assert [(f.severity, f.subject, f.message) for f in found if f.code == "test-reach"] == [
        (
            "warn",
            "store",
            "2 test files reach into store's private names 3 times: _open, _rows "
            "(first at tests/test_one.py:1)",
        )
    ]
    assert not [f for f in found if f.code == "private-reach"]
    assert "  - test-reach: 2 test files reach into store's private names" in run("map")[1]
    # several parts reached into are one line of the map
    write(root, "src/todo/more.py", '"""More."""\n_x = 1\n')
    append(root, BONES, '\n[parts.more]\npurpose = "More"\n')
    write(root, "tests/test_more.py", "from todo.more import _x\n")
    assert (
        "  - test-reach: tests reach into the private names of 2 parts, in more, store; "
        "`seamful check` lists each" in run("map")[1]
    )
    (root / "tests/test_more.py").unlink()
    (root / "tests/test_two.py").unlink()
    found = check.run_checks(todo_project, commands=False).findings
    assert [f.message for f in found if f.code == "test-reach"] == [
        "1 test file reaches into store's private names 1 time: _open "
        "(first at tests/test_one.py:1)"
    ]
    append(root, BONES, '\n[[misfit]]\nkind = "test-reach"\nabout = "store"\nwhy = "soon"\n')
    checked = check.run_checks(todo_project, commands=False)
    assert not [f for f in checked.findings if f.code == "test-reach"]
    assert [(m.part, m.text, m.why) for m in checked.misfits if m.kind == "test-reach"] == [
        ("store", "1 test file reaches into store's private names 1 time", "soon")
    ]


def test_a_part_may_reach_into_its_own_files(tmp_path):
    own = "from pkg.b.factory import _build\nfrom . import factory\n\nx = factory._cache\n"
    _tree(tmp_path, {"src/pkg/b/user.py": own})
    assert _reaches(tmp_path) == []


def test_the_entry_point_nested_parts_and_files_deeper_in_a_part(tmp_path):
    _tree(
        tmp_path,
        {
            "src/pkg/__main__.py": "from pkg.b import _secret\n",
            "src/pkg/shop/__init__.py": "_open = True\n",
            "src/pkg/shop/web/__init__.py": "",
            "src/pkg/shop/web/pages.py": "from ...b import factory\nfrom pkg.shop import cart\n"
            "from pkg import shop\n\nx = factory._build()\ny = cart._items\nz = shop._open\n",
            "src/pkg/shop/cart.py": "_items = []\n",
            "tests/test_b.py": "from pkg.b import _secret\n",
        },
    )
    # with no nested part declared, all of the folder is one part: it reaches into its own
    assert _reaches(tmp_path) == [
        ("(root)", "b", "_secret", "src/pkg/__main__.py", 1),
        ("shop", "b", "_build", "src/pkg/shop/web/pages.py", 5),
    ]
    # a nested part is a part: the one it is inside, and one beside it, are others
    assert _reaches(tmp_path, ["shop/web", "shop/cart"]) == [
        ("(root)", "b", "_secret", "src/pkg/__main__.py", 1),
        ("shop/web", "b", "_build", "src/pkg/shop/web/pages.py", 5),
        ("shop/web", "shop/cart", "_items", "src/pkg/shop/web/pages.py", 6),
        ("shop/web", "shop", "_open", "src/pkg/shop/web/pages.py", 7),
    ]
    assert _reaches(tmp_path, ["shop/web"])[2:] == [
        ("shop/web", "shop", "_items", "src/pkg/shop/web/pages.py", 6),
        ("shop/web", "shop", "_open", "src/pkg/shop/web/pages.py", 7),
    ]


def test_one_warning_for_each_pair_of_parts(run, todo_project):
    root = todo_project.root
    append(root, BONES, '\n[parts.api]\npurpose = "The routes"\n')
    names = ["_credit_stt", "_llm_client", "_llm_provider", "_a", "_b", "_c"]
    write(root, "src/todo/store.py", "".join(f"{name} = 1\n" for name in names))
    write(
        root,
        "src/todo/api/__init__.py",
        "from todo import store\nfrom todo.store import _llm_client\n\n"
        "x = store._llm_provider\ny = store._llm_provider\n",
    )
    write(root, "src/todo/api/routes.py", "from todo import store\n\nz = store._credit_stt\n")
    write(root, "src/todo/__main__.py", "from todo.store import _a\n")

    def warnings() -> list[tuple]:
        found = check.run_checks(todo_project, commands=False).findings
        return [(f.severity, f.message, f.path) for f in found if f.code == "private-reach"]

    assert warnings() == [
        (
            "warn",
            "the entry point reaches into store's private names 1 time: _a "
            "(first at src/todo/__main__.py:1)",
            "src/todo/__main__.py",
        ),
        (
            "warn",
            "api reaches into store's private names 4 times: _credit_stt, _llm_client, "
            "_llm_provider (first at src/todo/api/__init__.py:2)",
            "src/todo/api/__init__.py",
        ),
    ]
    out = run("map")[1]
    worth = out[out.index("Worth a look") :]
    assert "  - private-reach: api reaches into store's private names 4 times: " in worth
    assert run("check", "--json")[0] == 1  # the undeclared import fails; the warning does not
    data = json.loads(run("check", "--json")[1])
    assert [f["severity"] for f in data["findings"] if f["code"] == "private-reach"] == ["warn"] * 2
    # more than five names end with an ellipsis; a name ending in s takes a bare apostrophe
    write(root, "src/todo/__main__.py", "")
    write(
        root,
        "src/todo/pipelines.py",
        "from todo import store as s\n\n"
        + "".join(f"v{i} = s.{name}\n" for i, name in enumerate(names))
        + "_own = 1\n",
    )
    write(root, "src/todo/api/__init__.py", "from todo.pipelines import _own\n")
    write(root, "src/todo/api/routes.py", "from todo import pipelines\n\nx = pipelines._own\n")
    assert [message for _, message, _ in warnings()] == [
        "api reaches into pipelines' private names 2 times: _own "
        "(first at src/todo/api/__init__.py:1)",
        "pipelines reaches into store's private names 6 times: _a, _b, _c, _credit_stt, "
        "_llm_client, … (first at src/todo/pipelines.py:3)",
    ]
