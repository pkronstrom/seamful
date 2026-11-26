from seamful import pointers
from seamful.appmap import ROOT, AppMap, Module, Site, Symbol, structure_findings
from seamful.bones import Bones, PartSpec


def sym(name, signature="()", doc="Does a thing.", stub=False, line=1, kind="function"):
    return Symbol(name, kind, signature, doc, stub, "src/todo/store.py", line)


def mod(name, symbols=(), imports=()):
    path = "src/todo" if name == ROOT else f"src/todo/{name}.py"
    sites = tuple(Site(target, path, 1) for target in imports)
    return Module(name, path, tuple(symbols), tuple(imports), sites=sites)


def import_findings(app_map, bones):
    standing = pointers.breaks(app_map, bones, [])
    return pointers.import_findings(pointers.Settled([], standing), bones)


def declared(*names, uses=None, outside=()):
    """Parts with these names; `uses` maps a name to the parts its code may import, and
    those in `outside` are services outside the app."""
    uses = uses or {}
    return Bones(
        {n: PartSpec(n, f"The {n}", tuple(uses.get(n, ())), outside=n in outside) for n in names}
    )


def codes(findings):
    return sorted(f.code for f in findings)


def test_matching_code_and_bones_is_clean():
    m = AppMap((mod(ROOT), mod("cli", imports=["store"]), mod("store")))
    assert structure_findings(m, declared("cli", "store", uses={"cli": ["store"]})) == []


def test_undeclared_module():
    m = AppMap((mod("store"), mod("report")))
    findings = structure_findings(m, declared("store"))
    assert codes(findings) == ["undeclared-module"]
    assert findings[0].severity == "fail" and findings[0].path == "src/todo/report.py"
    assert "report" in findings[0].message


def test_root_is_never_undeclared():
    assert structure_findings(AppMap((mod(ROOT),)), declared()) == []


def test_declared_module_without_code():
    findings = structure_findings(AppMap((mod("store"),)), declared("store", "notes"))
    assert codes(findings) == ["module-missing"]
    assert "notes" in findings[0].message and findings[0].severity == "fail"


def test_declared_part_without_code():
    """A service outside the app has no code, and is not missing; a part at a path that
    does not exist says where."""
    bones = declared("store", "stripe", outside=["stripe"])
    assert structure_findings(AppMap((mod("store"),)), bones) == []
    bones = Bones({"jobs": PartSpec("jobs", "Runs", path="scripts")})
    findings = structure_findings(AppMap(()), bones, {"module_root": "src/todo"})
    assert [(f.code, f.message, f.subject) for f in findings] == [
        ("module-missing", "jobs is declared at scripts, which does not exist", "jobs")
    ]


def test_import_needs_the_target_in_the_uses_of_the_importer():
    m = AppMap((mod("cli", imports=["store"]), mod("store")))
    findings = import_findings(m, declared("cli", "store"))
    assert codes(findings) == ["import-not-allowed"]
    assert findings[0].severity == "fail" and findings[0].path == "src/todo/cli.py"
    assert findings[0].subject == "cli -> store"
    assert findings[0].message == (
        "cli imports store, and cli's uses does not name store (src/todo/cli.py:1)"
    )
    something_else = declared("cli", "store", "other", uses={"cli": ["other"]})
    assert codes(import_findings(m, something_else)) == ["import-not-allowed"]
    the_other_way = declared("cli", "store", uses={"store": ["cli"]})
    assert codes(import_findings(m, the_other_way)) == ["import-not-allowed"]
    assert import_findings(m, declared("cli", "store", uses={"cli": ["store"]})) == []


def test_one_finding_for_each_pair_of_parts_names_every_line():
    sites = (
        Site("store", "src/todo/cli/a.py", 3),
        Site("store", "src/todo/cli/a.py", 9),
        Site("store", "src/todo/cli/b.py", 1),
        Site("plugins", "src/todo/cli/b.py", 2, named=True),
    )
    cli = Module("cli", "src/todo/cli", (), ("plugins", "store"), sites=sites)
    findings = import_findings(AppMap((cli, mod("store"), mod("plugins"))), declared("cli"))
    assert [(f.subject, f.message) for f in findings] == [
        (
            "cli -> store",
            "cli imports store, and cli's uses does not name store "
            "(src/todo/cli/a.py:3, 9; src/todo/cli/b.py:1)",
        ),
        (
            "cli -> plugins",
            "cli loads plugins by name, and cli's uses does not name plugins (src/todo/cli/b.py:2)",
        ),
    ]


def test_import_of_an_undeclared_module_is_not_allowed():
    m = AppMap((mod("cli", imports=["report"]), mod("report")))
    assert codes(import_findings(m, declared("cli"))) == ["import-not-allowed"]
    assert codes(structure_findings(m, declared("cli"))) == ["undeclared-module"]


def test_root_may_import_anything():
    m = AppMap((mod(ROOT, imports=["cli", "store"]), mod("cli"), mod("store")))
    assert structure_findings(m, declared("cli", "store")) == []


def test_cycle_reported_once():
    m = AppMap((mod("a", imports=["b"]), mod("b", imports=["a"])))
    bones = declared("a", "b", uses={"a": ["b"], "b": ["a"]})
    findings = structure_findings(m, bones)
    assert codes(findings) == ["cycle"]
    assert "a, b" in findings[0].message


def test_missing_description_but_not_for_fields():
    m = AppMap(
        (
            mod(
                "store",
                [
                    sym("a"),
                    sym("b", doc=""),
                    sym("Task", "", doc="", kind="class"),
                    sym("Task.get", doc="", kind="method"),
                    sym("Task.title", ": str", doc="", kind="field"),
                ],
            ),
        )
    )
    findings = structure_findings(m, declared("store"))
    assert codes(findings) == ["missing-description"] * 3
    assert {f.severity for f in findings} == {"warn"}
    named = " ".join(f.message for f in findings)
    assert "store: b " in named and "Task " in named and "Task.get" in named
    assert "Task.title" not in named
    assert findings[0].path == "src/todo/store.py"


def test_a_file_is_in_the_deepest_part_that_holds_it():
    plugins = Module("plugins", "src/todo/plugins", (), ())
    sync = Module("plugins/sync", "src/todo/plugins/sync", (), ())
    mail = Module("plugins/mail", "src/todo/plugins/mail.py", (), ())
    m = AppMap((mod(ROOT), plugins, mail, sync, mod("store")))
    assert m.part_of("src/todo/plugins/sync/run.py") == "plugins/sync"
    assert m.part_of("src/todo/plugins/mail.py") == "plugins/mail"
    assert m.part_of("src/todo/plugins/__init__.py") == "plugins"
    assert m.part_of("src/todo/plugins/loose.py") == "plugins"
    assert m.part_of("src/todo/store.py") == "store"
    assert m.part_of("src/todo/__main__.py") == ROOT
    assert m.part_of("src/todo/schema.sql") is None and m.part_of("scripts/x.py") is None
    assert m.module("plugins/sync") is sync and m.module("nope") is None
