"""Reading Swift: the package graph, its targets as parts, what they import, offer, reach
and write, what starts the app, and the commands on top of it, on a small app under
fixtures/swiftapp."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import BONES, append, write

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
        ("Package.swift", 26, "Legacy")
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


# ---------- the commands, on an adopted app ----------

PURPOSES = {"Report": "The weekly report", "Store": "Keeps the items", "Web": "Serves the shop"}
USE = """
[uses.add-item]
story = "I add an item and the shop keeps it."
steps = ["adds: an item", "sees: it kept"]
"""


def _commit(root: Path) -> None:
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "the app"], cwd=root, check=True)


def _without_legacy(root: Path) -> None:
    manifest = root / "Package.swift"
    lines = manifest.read_text().splitlines(keepends=True)
    manifest.write_text("".join(line for line in lines if '"Legacy"' not in line))


def _no_commands(root: Path) -> None:
    manifest = root / ".seamful/manifest.toml"
    manifest.write_text(manifest.read_text().replace('test = ["swift", "test"]\n', ""))


@pytest.fixture
def adopted(repo, run):
    shutil.copytree(APP, repo, dirs_exist_ok=True)
    _without_legacy(repo)
    _commit(repo)
    assert run("init")[0] == 0
    code, out, err = run("add", "swift", "--adopt")
    assert code == 0, err
    return out


@pytest.fixture
def agreed(adopted, repo, run):
    text = (repo / BONES).read_text()
    for name, purpose in PURPOSES.items():
        text = text.replace(
            f'[parts.{name}]\npurpose = ""', f'[parts.{name}]\npurpose = "{purpose}"'
        )
    (repo / BONES).write_text(text + USE)
    write(
        repo, "Tests/UseTests/AddItemTests.swift", "import Testing\n\n@Test func addsAnItem() {}\n"
    )
    _no_commands(repo)
    code, out, err = run("agree", "first shape")
    assert code == 0, out + err
    return repo


def test_dependencies_are_read_through_the_layout(app):
    # normalised, as weight.normalise does for every language
    assert weight.dependencies(weight.reader(app), LAYOUT) == ["argumentparser", "collections"]


def test_adopt_drafts_the_parts_with_their_uses(adopted, repo):
    assert "Drafted 3 parts" in adopted
    text = (repo / BONES).read_text()
    assert '[parts.Web]\npurpose = ""\nuses = ["Report", "Store"]' in text
    assert 'test = ["swift", "test"]' in (repo / ".seamful/manifest.toml").read_text()


def test_map_shows_the_parts_and_what_is_worth_a_look(agreed, run):
    code, out, _ = run("map")
    assert code == 0
    assert "Read around a parse error: Sources/Report/Report.swift line 11 (Report)." in out
    data = json.loads(run("map", "--json")[1])
    warnings = {(f["code"], f["subject"]) for f in data["findings"] if f["severity"] == "warn"}
    assert ("test-reach", "Report") in warnings
    assert ("unused-export", "Web: route") in warnings
    assert ("unused-export", "Report: weekly") not in warnings  # Web routes through it
    assert not any(code == "unused-dependency" for code, _ in warnings)


def test_map_lists_what_starts_the_app(agreed, run):
    rows = [" ".join(line.split()) for line in run("map", "--entries")[1].splitlines()[1:]]
    assert "the entry point ShopApp App/ShopApp.swift:4 @main —" in rows
    assert "the entry point main Sources/shop/main.swift:1 the shop command —" in rows
    assert any(row.startswith("the entry point AddItemIntent.perform") for row in rows)


def test_the_dry_run_says_what_changed(agreed, run):
    append(agreed, "Sources/Web/Web.swift", "\n/// Counts.\npublic func count() -> Int { 0 }\n")
    code, out, _ = run("agree", "--dry-run")
    assert code == 0
    assert "  [Web]\n  + count() -> Int" in out


def test_a_use_case_test_is_a_swift_test(agreed, run):
    assert swift.LANGUAGE.use_test("Tests/UseTests", "add-item") == (
        "Tests/UseTests/AddItemTests.swift"
    )
    assert swift.LANGUAGE.holds_test("import Testing\n\n@Test func adds() {}\n")
    assert swift.LANGUAGE.holds_test(
        "import XCTest\nfinal class A: XCTestCase {\n    func testAdds() {}\n}\n"
    )
    assert not swift.LANGUAGE.holds_test("import Testing\n\nfunc helper() {}\n")
    write(agreed, "Tests/UseTests/AddItemTests.swift", "import Testing\n")
    assert "use case add-item has no test" in run("check")[1]


def test_drafting_a_path_is_not_there_yet(agreed, run):
    code, _, err = run("map", "--use", "add-item", "--draft")
    assert code != 0 and "following calls is not available for Swift yet" in err


def test_a_new_part_joins_the_package_file(agreed, run):
    append(agreed, BONES, '\n[parts.Pay]\npurpose = "Takes the payments"\n')
    assert run("agree", "pay")[0] == 0, run("check")[1]
    assert (agreed / "Sources/Pay/Pay.swift").read_text() == "/// Takes the payments\n"
    assert '.target(name: "Pay")' in (agreed / "Package.swift").read_text()


def test_a_target_that_narrows_its_files_fails_check(repo, run):
    shutil.copytree(APP, repo, dirs_exist_ok=True)
    _commit(repo)
    assert run("init")[0] == 0
    assert run("add", "swift", "--adopt")[0] == 0
    _no_commands(repo)
    code, out, _ = run("check")
    assert code != 0
    assert (
        "Package.swift line 26: target Legacy narrows its files with `exclude:`, "
        "which seamful cannot read" in out
    )


def test_check_and_view(agreed, run):
    code, out, _ = run("check")
    assert code == 0, out
    page = agreed.parent / "view.html"
    assert run("view", "--no-open", "--out", str(page))[0] == 0
    assert "serves the shop" in page.read_text().lower()


# ---------- what the final review found ----------


def test_a_target_named_as_a_dependency_or_a_plugin_is_no_declaration():
    text = (
        'let package = Package(name: "P", targets: [\n'
        '    .target(name: "Web", plugins: [.plugin(name: "Lint", package: "lint")]),\n'
        '    .testTarget(name: "WebTests", dependencies: [.target(name: "Web")]),\n'
        "])\n"
    )
    package = swift._manifest(text, "Package.swift")
    assert [t.name for t in package.targets] == ["Web", "WebTests"]


def test_a_target_the_targets_list_does_not_write_out_is_a_problem():
    text = (
        'let core = Target.target(name: "Core")\n'
        'let package = Package(name: "P", targets: [core])\n'
    )
    package = swift._manifest(text, "Package.swift")
    assert [(t.name, t.problem) for t in package.targets] == [("", "computed target")]


def test_a_new_part_goes_into_the_targets_list_not_the_products(app):
    made = swift.LANGUAGE.new_part(Tree(app, LAYOUT), "Pay", "Takes the payments")
    text = made["Package.swift"]
    assert 'products: [.library(name: "Web", targets: ["Web"])],' in text
    assert "// targets: [ are below" in text
    package = swift._manifest(text, "Package.swift")
    assert "Pay" in [t.name for t in package.targets]
    targets = text.index("    targets: [")
    assert text.index('.target(name: "Pay")') > targets
    assert made["Sources/Pay/Pay.swift"] == "/// Takes the payments\n"


def test_a_product_of_a_local_package_is_no_dependency(app):
    kit = app / "Packages/StoreKit/Package.swift"
    kit.write_text(kit.read_text().replace('.library(name: "Store"', '.library(name: "StoreLib"'))
    root = app / "Package.swift"
    root.write_text(
        root.read_text().replace(
            '.product(name: "Store", package: "StoreKit")',
            '.product(name: "StoreLib", package: "StoreKit")',
        )
    )
    found = swift.settings("./Package.swift", weight.reader(app))
    assert found["dependencies"] == ["ArgumentParser", "Collections"]


def test_a_test_target_outside_a_tests_folder_is_a_problem(app):
    root = app / "Package.swift"
    root.write_text(
        root.read_text().replace(
            '.testTarget(name: "UseTests", dependencies: ["Web", "Report", "Store"]),',
            '.testTarget(name: "UseTests", dependencies: ["Web"], path: "Checks/Use"),',
        )
    )
    write(app, "Checks/Use/UseTests.swift", "import Testing\n@Test func uses() {}\n")
    found = swift.extract(Tree(app, LAYOUT))
    assert ("Package.swift", "UseTests") in {(u.file, u.part) for u in found.unreadable}


def test_the_app_can_sit_in_a_folder_of_the_repository(tmp_path):
    shutil.copytree(APP, tmp_path / "ios")
    layout = LAYOUT | {"module_root": "ios", "package_file": "ios/Package.swift"}
    found = swift.extract(Tree(tmp_path, layout))
    assert [m.name for m in found.modules] == ["(root)", "Report", "Store", "Web"]
    assert found.part_of("ios/App/ShopApp.swift") == "(root)"


def test_a_package_file_that_is_not_there_says_so(app):
    layout = LAYOUT | {"package_file": "./Nope/Package.swift"}
    with pytest.raises(SeamfulError, match="Nope/Package.swift"):
        swift.extract(Tree(app, layout))


def test_a_manifest_problem_says_why(mapped):
    legacy = next(u for u in mapped.unreadable if u.part == "Legacy")
    assert legacy.why == "target Legacy narrows its files with `exclude:`"


def test_a_token_missing_from_a_declaration_is_unreadable(app):
    write(app, "Sources/Web/Odd.swift", "public func f(a: Int {\n}\n\npublic var x: [Int]\n")
    found = swift.extract(Tree(app, LAYOUT))
    assert ("Sources/Web/Odd.swift", "Web") in {(u.file, u.part) for u in found.unreadable}


def test_a_part_offers_the_whole_of_its_public_types(mapped):
    store = {(s.kind, s.name, s.signature) for s in mapped.module("Store").symbols}
    assert ("class", "Item", ": Codable") in store
    assert ("class", "Rack", "<Element>: Shelf where Element: Codable") in store
    assert ("field", "Shelf.count", ": Int { get }") in store
    assert ("type", "Shelf.Element", "") in store
    assert ("method", "Shelf.item", "(at index: Int) -> Item") in store
    assert ("method", "Rack.subscript", "(index: Int) -> Item") in store
    assert ("class", "Rack.Slot", "") in store
    assert ("field", "Rack.Slot.row", ": Int") in store
    assert ("type", "Rack.Row", "") in store
    assert {("field", "Size.small", ""), ("field", "Size.large", "")} <= store
    assert ("field", "Size.custom", "(Int)") in store
    assert ("function", "stringify", "<T>(_ value: T) -> (T, String)") in store
