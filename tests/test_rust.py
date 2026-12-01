"""Reading Rust: the modules of one crate and the crates of a workspace, what they import,
export, reach and write, what starts the app, and the commands on top of it, on two small
apps under fixtures/rustapp (one crate) and fixtures/rustws (a workspace)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import BONES, append, write

from seamful import weight
from seamful.extract import rust
from seamful.extract.contract import Tree, Use

FIXTURES = Path(__file__).parent / "fixtures"
LAYOUT = {
    "language": "rust",
    "module_root": ".",
    "unit": "auto",
    "use_tests": "tests",
    "dependencies": "./Cargo.toml:dependencies",
}
PURPOSES = {
    "cli": "The shop command",
    "report": "The weekly report",
    "store": "Keeps the items",
    "web": "The web server",
}
USE = """
[uses.add-item]
story = "I post an item and the shop keeps it."
steps = ["posts: an item", "sees: it listed"]
stores = ["items"]

[[misfit]]
kind = "second-writer"
about = "items: report"
why = "the report marks what it read"
"""


def _copy(name: str, to: Path) -> Path:
    shutil.copytree(FIXTURES / name, to, dirs_exist_ok=True)
    return to


@pytest.fixture
def app(tmp_path) -> Path:
    return _copy("rustapp", tmp_path / "app")


@pytest.fixture
def workspace(tmp_path) -> Path:
    return _copy("rustws", tmp_path / "ws")


@pytest.fixture
def mapped(app):
    return rust.extract(Tree(app, LAYOUT))


@pytest.fixture
def crates(workspace):
    return rust.extract(Tree(workspace, LAYOUT))


def _commit(root: Path) -> None:
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "the app"], cwd=root, check=True)


def _no_commands(root: Path) -> None:
    manifest = root / ".seamful/manifest.toml"
    text = manifest.read_text().replace('lint = ["cargo", "clippy", "--all-targets"]\n', "")
    manifest.write_text(text.replace('test = ["cargo", "test"]\n', ""))


@pytest.fixture
def adopted(repo, run):
    _copy("rustapp", repo)
    _commit(repo)
    assert run("init")[0] == 0
    code, out, err = run("add", "rust", "--adopt")
    assert code == 0, err
    return out


@pytest.fixture
def agreed(adopted, repo, run):
    text = (repo / BONES).read_text()
    for name, purpose in PURPOSES.items():
        text = text.replace(
            f'[parts.{name}]\npurpose = ""', f'[parts.{name}]\npurpose = "{purpose}"'
        )
    store = '[parts.store]\npurpose = "Keeps the items"\nuses = []'
    text = text.replace(store, store + '\nkeeps = { items = "the items table" }')
    (repo / BONES).write_text(text + USE)
    write(repo, "tests/add_item.rs", "#[test]\nfn adds() {}\n")
    _no_commands(repo)
    code, out, err = run("agree", "first shape")
    assert code == 0, out + err
    return repo


# ---------- one crate: the parts are its modules ----------


def test_a_part_is_a_top_level_module(mapped):
    assert [m.name for m in mapped.modules] == ["(root)", "cli", "report", "store", "web"]
    assert mapped.unreadable == ()
    root = mapped.module("(root)")
    assert root.files == ("src/bin/admin.rs", "src/lib.rs", "src/main.rs")
    store = mapped.module("store")  # `store.rs` beside `store/`
    assert store.path == "src/store" and store.files == ("src/store/disk.rs", "src/store.rs")
    assert store.doc == "Keeps the items."  # `//!` at the top of store.rs
    assert mapped.module("web").path == "src/web"  # a folder with mod.rs
    assert mapped.part_of("src/store.rs") == "store"
    assert mapped.part_of("src/main.rs") == "(root)"


def test_a_path_takes_the_name_past_the_modules_of_the_part(mapped):
    # `use crate::store::{self, Item}`, then `store::disk::write` and `store::shelf()`
    sites = {(s.target, s.line, s.names) for s in mapped.module("report").sites}
    assert sites == {("store", 2, ("Item", "write", "shelf"))}
    # through a glob of the crate root (`use crate::*`); the entry point by the crate's name
    cli = {(s.target, s.names) for s in mapped.module("cli").sites}
    assert cli == {("store", ("Store",)), ("web", ("serve",))}
    assert mapped.module("(root)").imports == ("cli", "store")


def test_a_module_offers_what_the_crate_sees(mapped):
    symbols = {(s.kind, s.name, s.signature, s.doc) for s in mapped.module("store").symbols}
    assert symbols == {
        ("class", "Item", "", "Item is one thing for sale."),  # past `#[derive]`
        ("field", "Item.name", ": String", ""),
        ("class", "Store", "", "Store keeps the items in a database."),
        ("field", "Store.path", ": String", ""),
        (
            "method",
            "Store.open",
            "(path: &str) -> rusqlite::Result<Store>",
            "Opens the store at a path.",
        ),
        ("method", "Store.add", "(&self, name: &str) -> rusqlite::Result<usize>", "Adds one item."),
        ("function", "dump", "(path: &str) -> std::io::Result<()>", ""),
        ("function", "shelf", "() -> Shelf", "Shelf holds rows."),  # pub(crate)
        ("class", "Shelf", "", "A shelf of rows."),
        ("field", "Shelf.rows", ": Vec<Row>", ""),
        ("class", "Row", "", "Row is one row of a shelf."),
        ("field", "Row.id", ": u32", ""),
        ("class", "Change", "", "What a sale changed."),
        ("class", "Receipt", "", "Receipt is what a sale leaves."),
        ("field", "Receipt.id", ": u32", ""),
    }  # not price, count, hidden nor INSERT: private; not disk::write: disk is private
    root = {(s.kind, s.name, s.signature, s.doc) for s in mapped.module("(root)").symbols}
    assert root == {
        ("value", "Store", " = store::Store", "Store keeps the items in a database."),
        ("value", "NAME", ": &str", "What a shop is called."),
    }


def test_who_mentions_what_a_part_offers(app, mapped):
    uses = rust.export_uses(Tree(app, LAYOUT), mapped)
    assert uses[("store", "dump")] == Use(False, False, True, False)  # a glob in a test
    assert uses[("store", "Row")] == Use(False, True, False, True)  # met through Shelf.rows
    assert uses[("store", "Receipt")].signature  # met through the variant of an enum
    assert uses[("store", "Store")].parts and uses[("store", "Store")].tests


def test_a_path_through_a_private_module_is_a_private_reach(app):
    reaches = rust.private_reaches(Tree(app, LAYOUT))
    assert [(r.source, r.target, r.name, r.file, r.line) for r in reaches] == [
        ("report", "store", "store::disk::write", "src/report.rs", 8)
    ]


def test_plain_writes_name_their_table(mapped):
    assert mapped.module("store").writes == (
        ("src/store.rs", 30, "items"),  # execute of a const that inserts
        ("src/store.rs", 39, ""),  # std::fs::write
        ("src/store/disk.rs", 7, ""),  # OpenOptions to write; not the one that reads
    )
    assert mapped.module("report").writes == (("src/report.rs", 7, "items"),)


def test_tests_are_test_modules_and_the_tests_folder(app):
    tests = rust.tests_importing(Tree(app, LAYOUT))
    assert tests == {"store": ["src/store.rs", "tests/dump.rs", "tests/store.rs"]}


def test_dependencies_are_the_crates_cargo_toml_needs(app):
    imported = rust.imported_packages(app, rust.source_files(app))
    assert {"rusqlite", "axum", "tempfile"} <= imported  # tempfile: tests need it
    assert "left_pad" not in imported
    assert weight.dependencies(weight.reader(app), LAYOUT) == ["axum", "left-pad", "rusqlite"]


def test_adopt_drafts_the_modules_with_their_uses(adopted, repo):
    assert "Drafted 4 parts" in adopted
    text = (repo / BONES).read_text()
    assert '[parts.report]\npurpose = ""\nuses = ["store"]' in text
    assert '[parts.cli]\npurpose = ""\nuses = ["store", "web"]' in text
    commands = (repo / ".seamful/manifest.toml").read_text()
    assert 'lint = ["cargo", "clippy", "--all-targets"]' in commands
    assert 'test = ["cargo", "test"]' in commands


def test_map_shows_the_parts_and_what_is_worth_a_look(agreed, run):
    code, out, _ = run("map")
    assert code == 0
    assert "  store    keeps the items" in out
    data = json.loads(run("map", "--json")[1])
    warnings = {(f["code"], f["subject"]) for f in data["findings"] if f["severity"] == "warn"}
    assert ("unused-dependency", "left-pad") in warnings
    assert ("private-reach", "report -> store") in warnings
    assert ("write-not-kept", "src/store/disk.rs") in warnings
    assert ("unused-export", "store: dump") in warnings
    assert ("missing-description", "store: dump") in warnings
    assert ("entry-no-use", "entries") in warnings
    assert ("unused-export", "store: Store") not in warnings  # cli opens it
    assert ("unused-export", "store: Row") not in warnings  # met through Shelf.rows
    assert ("missing-description", "(root): Store") not in warnings  # described where it is
    assert "store: dump has no doc comment" in run("check")[1]


def test_a_card(agreed, run):
    out = run("map", "store")[1]
    assert "Store.open(path: &str) -> rusqlite::Result<Store>" in out
    assert "items: the items table; also written by report" in out
    assert "tests/store.rs" in out
    assert run("map", "src/store.rs")[1].startswith("store\n")
    assert run("map", "src/store/disk.rs")[1].startswith("store\n")


def test_what_starts_the_app(agreed, run):
    rows = [" ".join(line.split()) for line in run("map", "--entries")[1].splitlines()[1:]]
    assert rows == [
        "the entry point main src/bin/admin.rs:1 the admin command —",
        "the entry point main src/main.rs:1 the shop command —",
        'web /items src/web/mod.rs:8 Router.route("/items", add_item) seam: use add-item',
    ]


def test_who_imports_whom(agreed, run):
    assert run("map", "--imports")[1].splitlines() == [
        "Who imports whom",
        "  cli      → store, web",
        "  report   → store",
        "  web      → store",
    ]


def test_pointers(agreed):
    text = (agreed / ".seamful/shapes/pointers.txt").read_text()
    assert "use add-item in web (src/web/mod.rs)" in text  # `// seam:`
    assert "writes items in report (src/report.rs), not its owner" in text  # `/* seam: */`


def test_the_dry_run_says_what_changed(agreed, run):
    append(agreed, "src/store.rs", "\n/// Counts.\npub fn count() -> usize { 0 }\n")
    code, out, _ = run("agree", "--dry-run")
    assert code == 0
    assert "  [store]\n  + count() -> usize" in out


def test_a_new_path_needs_the_yes(agreed, run):
    append(agreed, "src/web/mod.rs", "\nfn more() { crate::report::weekly; }\n")
    assert "web imports report" in run("agree", "--dry-run")[1]


def test_a_use_case_test_is_an_integration_test(agreed, run):
    assert rust.LANGUAGE.use_test("tests", "add-item") == "tests/add_item.rs"
    assert rust.LANGUAGE.holds_test("#[test]\nfn adds() {}\n")
    assert rust.LANGUAGE.holds_test("#[tokio::test]\nasync fn adds() {}\n")
    assert not rust.LANGUAGE.holds_test("fn helper() {}\n")
    write(agreed, "tests/add_item.rs", "fn helper() {}\n")
    assert "use-no-test: tests/add_item.rs: use case add-item has no test" in run("check")[1]


def test_drafting_a_path_is_not_there_yet(agreed, run):
    code, _, err = run("map", "--use", "add-item", "--draft")
    assert code != 0 and "following calls is not available for Rust yet" in err


def test_a_file_tree_sitter_cannot_read_is_unreadable(app):
    write(app, "src/store/broken.rs", "fn (\n")
    found = rust.extract(Tree(app, LAYOUT))
    assert [(u.file, u.part) for u in found.unreadable] == [("src/store/broken.rs", "store")]


def test_an_error_inside_a_body_is_read_around(app):
    write(app, "src/store/odd.rs", "pub fn odd() {\n    let x = (;\n}\n\npub fn even() {}\n")
    found = rust.extract(Tree(app, LAYOUT))
    assert found.unreadable == ()
    assert [(u.file, u.part) for u in found.read_around] == [("src/store/odd.rs", "store")]


def test_a_body_that_swallows_a_declaration_is_unreadable(app):
    write(app, "src/store/odd.rs", "pub fn start() {\n    let x = 1;\npub fn exported() {}\n")
    found = rust.extract(Tree(app, LAYOUT))
    assert [(u.file, u.part) for u in found.unreadable] == [("src/store/odd.rs", "store")]
    assert found.read_around == ()


def test_a_new_part_is_a_module(agreed, run):
    append(agreed, BONES, '\n[parts.audit]\npurpose = "Says who changed what"\n')
    assert run("agree", "audit")[0] == 0, run("check")[1]
    assert (agreed / "src/audit.rs").read_text() == "//! Says who changed what\n"


def test_check_and_view(agreed, run):
    code, out, _ = run("check")
    assert code == 0, out
    assert "report reaches into store's private names" in out
    page = agreed.parent / "view.html"
    assert run("view", "--no-open", "--out", str(page))[0] == 0
    assert "keeps the items" in page.read_text().lower()


# ---------- a workspace: the parts are its crates ----------


def test_a_part_is_a_member_crate_named_by_its_path(crates, workspace):
    # vendor/pad is left out of the workspace: no part
    assert [m.name for m in crates.modules] == ["apps/shop", "crates/report-kit", "crates/store"]
    assert crates.module("crates/store").doc == "Keeps the items."
    assert rust.source_files(workspace / "vendor") == []
    assert rust.LANGUAGE.children(workspace / "crates") == [
        ("report-kit", "report-kit"),
        ("store", "store"),
    ]


def test_a_crate_uses_another_by_its_name(crates):
    sites = {(s.target, s.file, s.names) for s in crates.module("apps/shop").sites}
    assert sites == {  # `report_kit` for report-kit; through [workspace.dependencies]
        ("crates/report-kit", "apps/shop/src/main.rs", ("weekly",)),
        ("crates/store", "apps/shop/src/main.rs", ("Store",)),
    }
    assert crates.module("crates/report-kit").imports == ("crates/store",)


def test_a_crate_offers_its_pub_items(crates):
    names = {(s.kind, s.name) for s in crates.module("crates/store").symbols}
    assert names == {
        ("class", "Item"),  # through `pub mod item`; its `pub use` adds nothing
        ("field", "Item.name"),
        ("class", "Store"),
        ("field", "Store.path"),
        ("method", "Store.open"),
        ("method", "Store.add"),
        ("function", "dump"),
    }  # not secret: pub(crate) is no export of a crate; not disk: a private mod
    # a re-export is described where its item is, through the re-export that offers it
    again = crates.module("crates/report-kit").symbols[0]
    assert (again.name, again.signature, again.doc) == (
        "Item",
        " = store::Item",
        "Item is one thing for sale.",
    )


def test_a_crate_reaches_through_a_private_module(workspace):
    reaches = rust.private_reaches(Tree(workspace, LAYOUT))
    assert [(r.source, r.target, r.name) for r in reaches] == [
        ("crates/report-kit", "crates/store", "store::disk::write")
    ]


def test_a_workspace_writes_and_tests(crates, workspace):
    assert crates.module("crates/store").writes == (
        ("crates/store/src/disk.rs", 2, ""),
        ("crates/store/src/lib.rs", 23, "items"),
    )
    tests = rust.tests_importing(Tree(workspace, LAYOUT))
    assert tests == {"crates/store": ["apps/shop/tests/flow.rs"]}


def test_a_workspace_depends_on_what_its_members_need(workspace):
    # not store: a member; not tempfile: only tests need it
    deps = weight.dependencies(weight.reader(workspace), LAYOUT)
    assert deps == ["axum", "left-pad", "rusqlite", "serde", "tokio"]
    assert "tempfile" in rust.imported_packages(workspace, rust.source_files(workspace))


def test_a_workspace_starts_at_each_command(crates, workspace, repo, run):
    assert rust.started(workspace, LAYOUT, crates) == {"apps/shop": ["the shopd command"]}
    _copy("rustws", repo)
    _commit(repo)
    run("init")
    assert run("add", "rust", "--adopt")[0] == 0
    text = (repo / BONES).read_text()
    assert '[parts."apps/shop"]\npurpose = ""\nuses = ["crates/report-kit", "crates/store"]' in text
    rows = [" ".join(line.split()) for line in run("map", "--entries")[1].splitlines()[1:]]
    assert rows == [
        "apps/shop main apps/shop/src/main.rs:5 the shopd command —",
        'apps/shop /items apps/shop/src/main.rs:10 Router.route("/items", list) '
        "seam: use list-items",
    ]


def test_the_unit_may_be_named(workspace):
    layout = LAYOUT | {"unit": "module"}
    found = rust.extract(Tree(workspace / "crates/store", layout))
    assert [m.name for m in found.modules] == ["(root)", "disk", "item"]
    with pytest.raises(Exception, match="unit is crate, module or auto, not modules"):
        rust.extract(Tree(workspace, LAYOUT | {"unit": "modules"}))


def test_a_token_missing_from_a_declaration_is_unreadable(app):
    write(app, "src/store/odd.rs", "pub fn f(a: i32 {\n}\n")
    found = rust.extract(Tree(app, LAYOUT))
    assert [(u.file, u.part) for u in found.unreadable] == [("src/store/odd.rs", "store")]
