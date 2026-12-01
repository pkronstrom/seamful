"""Reading Swift: the package graph, its targets as parts, what they import, offer, reach
and write, what starts the app, and the commands on top of it, on a small app under
fixtures/swiftapp."""

import shutil
from pathlib import Path

import pytest
from conftest import write

from seamful import weight
from seamful.errors import SeamfulError
from seamful.extract import swift
from seamful.extract.contract import Tree

APP = Path(__file__).parent / "fixtures" / "swiftapp"
LAYOUT = {
    "language": "swift",
    "module_root": ".",
    "package_file": "./Package.swift",
    "use_tests": "Tests/UseTests",
    "dependencies": "./Package.swift:dependencies",
}


@pytest.fixture
def app(tmp_path) -> Path:
    root = tmp_path / "app"
    shutil.copytree(APP, root)
    return root


def test_the_graph_is_the_package_file_and_the_local_packages_it_leads_to(app):
    packages = swift._packages("./Package.swift", weight.reader(app))
    # Packages/Gone has no manifest: skipped; Packages/Orphan is not depended on: not read
    assert [p.file for p in packages] == ["Package.swift", "Packages/StoreKit/Package.swift"]
    targets = {t.name: (t.kind, t.problem) for p in packages for t in p.targets}
    assert targets["Legacy"] == ("target", "exclude")
    assert targets["CZlib"] == ("systemLibrary", "")
    assert targets["Store"] == ("target", "")
    assert targets["ReportChecks"] == ("testTarget", "")
    web = next(t for t in packages[0].targets if t.name == "Web")
    assert web.locals == ("Store", "Report")
    assert web.products == ("swift-collections:Collections",)


def test_dependencies_are_the_remote_products_of_non_test_targets(app):
    found = swift.settings("./Package.swift", weight.reader(app))
    # not SnapshotTesting (tests only), not Store (a target of the graph)
    assert found["dependencies"] == ["ArgumentParser", "Collections"]
    assert "Store" in found["targets"] and "Orphan" not in found["targets"]


def test_a_computed_target_name_is_a_problem_not_a_guess():
    text = (
        'let p = "X"\n'
        'let package = Package(name: "P", targets: [.target(name: "\\(p)Core"), '
        '.target(name: "Ok", path: "Lib")])\n'
    )
    package = swift._manifest(text, "Package.swift")
    assert [(t.name, t.problem) for t in package.targets] == [("", "computed name"), ("Ok", "")]
    assert package.targets[1].path == "Lib"


def test_only_a_package_manifest_has_settings(app):
    assert swift.settings("./go.mod", weight.reader(app)) is None
    assert swift.settings("./Nope/Package.swift", weight.reader(app)) is None


@pytest.fixture
def mapped(app):
    return swift.extract(Tree(app, LAYOUT))


def test_a_part_is_a_swift_target_named_by_its_module(mapped):
    assert [m.name for m in mapped.modules] == ["(root)", "Report", "Store", "Web"]
    root = mapped.module("(root)")
    assert root.files == ("App/Intents.swift", "App/ShopApp.swift", "Sources/shop/main.swift")
    assert mapped.part_of("Packages/StoreKit/Sources/Item.swift") == "Store"
    assert mapped.part_of("App/ShopApp.swift") == "(root)"
    assert mapped.part_of("Packages/Orphan/Sources/Orphan/Orphan.swift") is None
    assert mapped.part_of("AppUITests/SmokeTests.swift") is None
    assert mapped.part_of("Sources/Legacy/Legacy.swift") is None
    assert mapped.module("Web").doc == "Serves the shop over HTTP."
    assert mapped.module("Store").doc == "Keeps the items."


def test_a_target_that_narrows_its_files_is_unreadable_on_its_manifest_line(mapped):
    assert [(u.file, u.line, u.part) for u in mapped.unreadable] == [
        ("Package.swift", 24, "Legacy")
    ]


def test_report_is_read_around_its_multi_pattern_catch(mapped):
    assert [(u.file, u.part) for u in mapped.read_around] == [
        ("Sources/Report/Report.swift", "Report")
    ]
    assert "weekly" in {s.name for s in mapped.module("Report").symbols}


def test_a_part_offers_its_public_names(mapped):
    store = {(s.kind, s.name, s.signature, s.doc) for s in mapped.module("Store").symbols}
    assert ("class", "Store", "", "Keeps the items in a database.") in store
    assert ("method", "Store.add", "(_ item: Item) throws", "Adds an item.") in store
    assert ("method", "Store.init", "(path: String)", "") in store
    assert ("field", "Item.name", ": String", "") in store
    assert ("method", "String.shouted", "() -> String", "") in store
    assert not {"Database", "Store.url", "Store.db"} & {name for _, name, _, _ in store}
    web = {(s.kind, s.name, s.signature) for s in mapped.module("Web").symbols}
    assert ("function", "serve", "(store: Store) -> Bool") in web
    assert ("field", "Page.hits", "") in web
    assert ("field", "Page.label", ": String { get }") in web
    assert "helper" not in {name for _, name, _ in web}


def test_tests_are_told_by_their_folder(app):
    parts = swift._Parts(Tree(app, LAYOUT))
    tests = [p.relative_to(app).as_posix() for p in parts.tests()]
    assert "AppUITests/SmokeTests.swift" in tests
    assert "Packages/StoreKit/Tests/StoreTests/StoreTests.swift" in tests
    assert "Tests/WebTests/CrossTests.swift" in tests
    assert parts.owns == {"WebTests": "Web", "ReportChecks": "Report", "StoreTests": "Store"}


def test_a_stray_file_is_nobodys_in_sources_and_the_entry_points_elsewhere(app):
    write(app, "Sources/gen.swift", "print(1)\n")
    write(app, "Scripts/gen.swift", "print(1)\n")
    found = swift.extract(Tree(app, LAYOUT))
    assert found.part_of("Sources/gen.swift") is None
    assert found.part_of("Scripts/gen.swift") == "(root)"


def test_two_targets_of_one_name_in_the_graph_fail(app):
    # bring the orphan package into the graph, its target renamed Web
    root = app / "Package.swift"
    root.write_text(
        root.read_text().replace(
            '.package(path: "Packages/StoreKit"),',
            '.package(path: "Packages/StoreKit"), .package(path: "Packages/Orphan"),',
        )
    )
    orphan = app / "Packages/Orphan/Package.swift"
    orphan.write_text(orphan.read_text().replace('"Orphan"', '"Web"'))
    (app / "Packages/Orphan/Sources/Orphan").rename(app / "Packages/Orphan/Sources/Web")
    with pytest.raises(SeamfulError, match="two parts are named Web"):
        swift.extract(Tree(app, LAYOUT))


def test_an_import_takes_the_offered_names_the_file_uses(mapped):
    web = {(s.target, s.file, s.names) for s in mapped.module("Web").sites}
    assert ("Store", "Sources/Web/Web.swift", ("Store",)) in web
    assert ("Report", "Sources/Web/Routes.swift", ("weekly",)) in web
    assert ("Store", "Sources/Web/Routes.swift", ("Item", "Store")) in web
    assert mapped.module("Web").imports == ("Report", "Store")
    assert mapped.module("(root)").imports == ("Store", "Web")


def test_a_name_two_imported_parts_offer_is_taken_from_each(app):
    write(app, "Sources/Report/Item.swift", "public struct Item {}\n")
    write(app, "Sources/Web/Both.swift", "import Store\nimport Report\nlet x: Item? = nil\n")
    found = swift.extract(Tree(app, LAYOUT))
    both = {s.target: s.names for s in found.module("Web").sites if s.file.endswith("Both.swift")}
    assert both == {"Store": ("Item",), "Report": ("Item",)}


def test_testable_reaches_are_private_only_from_outside_the_owning_test_target(app):
    found = swift.private_reaches(Tree(app, LAYOUT))
    reaches = {(r.source, r.target, r.name, r.file, r.line) for r in found}
    assert reaches == {(None, "Report", "tally", "Tests/WebTests/CrossTests.swift", 2)}


def test_a_testable_import_in_source_is_a_private_reach(app):
    write(app, "Sources/Web/Peek.swift", "@testable import Report\n\nlet n = tally()\n")
    found = swift.private_reaches(Tree(app, LAYOUT))
    assert ("Web", "Report", "tally", "Sources/Web/Peek.swift") in {
        (r.source, r.target, r.name, r.file) for r in found
    }


def test_who_uses_an_export(app, mapped):
    uses = swift.export_uses(Tree(app, LAYOUT), mapped)
    assert uses[("Report", "weekly")].parts
    assert uses[("Store", "Item")].signature  # Store.add's signature shows Item
    assert not uses[("Web", "route")].parts
    assert uses[("Web", "serve")].parts  # the shop command serves
    assert uses[("Store", "Store")].tests is False


def test_the_tests_that_import_a_part(app):
    found = swift.tests_importing(Tree(app, LAYOUT))
    assert found["Report"] == [
        "Tests/ReportChecks/ReportTests.swift",
        "Tests/WebTests/CrossTests.swift",
    ]
    assert found["Store"] == ["Packages/StoreKit/Tests/StoreTests/StoreTests.swift"]


def test_the_modules_a_file_imports(app):
    found = swift.imported_packages(app, [app / "Sources/shop/main.swift"])
    assert found == {"ArgumentParser", "Store", "Web"}


def test_plain_writes_name_their_table(mapped):
    writes = mapped.module("Store").writes
    assert {file for file, _, _ in writes} == {"Packages/StoreKit/Sources/Store.swift"}
    assert sorted(table for _, _, table in writes) == ["", "items"]


def test_a_write_through_a_file_handle_or_file_manager(app):
    write(
        app,
        "Sources/Web/Save.swift",
        "import Foundation\n\nfunc save(u: URL) throws {\n"
        "    let h = try FileHandle(forWritingTo: u)\n"
        '    FileManager.default.createFile(atPath: "x", contents: nil)\n'
        "    let s = try String(contentsOf: u)\n    _ = h\n    _ = s\n}\n",
    )
    found = swift.extract(Tree(app, LAYOUT))
    saves = [(line, table) for file, line, table in found.module("Web").writes if "Save" in file]
    assert saves == [(4, ""), (5, "")]


def test_what_starts_the_app(app):
    found = swift._entries(Tree(app, LAYOUT), [])
    assert {(e["part"], e["name"], e["file"], e["how"]) for e in found} == {
        ("entry", "ShopApp", "App/ShopApp.swift", "@main"),
        ("entry", "AddItemIntent.perform", "App/Intents.swift", "AppIntent"),
        ("entry", "ShopShortcuts.appShortcuts", "App/Intents.swift", "AppShortcutsProvider"),
        ("entry", "Shop.run", "Sources/shop/main.swift", "ParsableCommand"),
        ("entry", "main", "Sources/shop/main.swift", "the shop command"),
    }
    assert swift.started(app, LAYOUT, swift.extract(Tree(app, LAYOUT))) == {
        "(root)": ["the shop command", "the ShopApp app"]
    }


def test_definitions_are_the_functions_and_types_of_a_file(app):
    spans = swift.definitions(app / "Packages/StoreKit/Sources/Store.swift")
    assert {first for first, _, _ in spans} >= {6, 10, 15}
