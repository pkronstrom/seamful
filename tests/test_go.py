"""Reading Go: the packages, what they import, export, reach and write, what starts the app,
and the commands on top of it, on a small app under fixtures/goapp."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import BONES, append, write

from seamful import weight
from seamful.extract import go
from seamful.extract.contract import Tree

APP = Path(__file__).parent / "fixtures" / "goapp"
LAYOUT = {
    "language": "go",
    "module_root": ".",
    "use_tests": "tests/uses",
    "dependencies": "./go.mod:require",
}
PURPOSES = {
    "internal/cli": "The shop command",
    "internal/web": "The web server",
    "report": "The weekly report",
    "store": "Keeps the items",
    "store/internal/disk": "Writes the store's files",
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


@pytest.fixture
def app(tmp_path) -> Path:
    root = tmp_path / "app"
    shutil.copytree(APP, root)
    return root


@pytest.fixture
def mapped(app):
    return go.extract(Tree(app, LAYOUT))


def _commit(root: Path) -> None:
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "the app"], cwd=root, check=True)


@pytest.fixture
def adopted(repo, run):
    shutil.copytree(APP, repo, dirs_exist_ok=True)
    _commit(repo)
    assert run("init")[0] == 0
    code, out, err = run("add", "go", "--adopt")
    assert code == 0, err
    return out


@pytest.fixture
def agreed(adopted, repo, run):
    text = (repo / BONES).read_text()
    for name, purpose in PURPOSES.items():
        head = f'[parts."{name}"]' if "/" in name else f"[parts.{name}]"
        text = text.replace(f'{head}\npurpose = ""', f'{head}\npurpose = "{purpose}"')
    keeps = '\nkeeps = { items = "the items table" }'
    store = '[parts.store]\npurpose = "Keeps the items"\nuses = []'
    text = text.replace(store, store + keeps)
    (repo / BONES).write_text(text + USE)
    write(repo, "tests/uses/add_item_test.go", "package uses\n\nfunc TestAddItem(t *T) {}\n")
    code, out, err = run("agree", "first shape")
    assert code == 0, out + err
    return repo


def test_a_part_is_a_package_named_by_its_path(mapped):
    names = [m.name for m in mapped.modules]
    # the package main folder is the entry point; a folder holding only packages is no part
    assert names == [
        "(root)",
        "internal/cli",
        "internal/web",
        "report",
        "store",
        "store/internal/disk",
    ]
    assert mapped.unreadable == ()
    root = mapped.module("(root)")
    assert root.path == "cmd/shop" and root.files == ("cmd/shop/main.go",)
    assert mapped.module("store").doc == "Package store keeps the items."
    assert mapped.part_of("cmd/shop/main.go") == "(root)"
    assert mapped.part_of("store/internal/disk/disk.go") == "store/internal/disk"


def test_an_import_takes_the_names_the_file_selects(mapped):
    sites = {(s.target, s.line, s.names) for s in mapped.module("internal/cli").sites}
    assert sites == {("internal/web", 10, ("Serve",)), ("store", 11, ("Open",))}
    # through an alias, and as a type
    web = {(s.target, s.names) for s in mapped.module("internal/web").sites}
    assert web == {("store", ("Store",))}
    assert mapped.module("(root)").imports == ("internal/cli",)


def test_a_part_offers_its_capitalised_names(mapped):
    symbols = {(s.kind, s.name, s.signature, s.doc) for s in mapped.module("store").symbols}
    assert symbols == {
        ("class", "Item", "", "Item is one thing for sale."),  # a // line above it
        ("field", "Item.Name", " string", ""),
        ("class", "Store", "", "Store keeps the items in a database."),
        ("field", "Store.Path", " string", ""),
        ("function", "Open", "(path string) (*Store, error)", "Open opens the store at a path."),
        ("method", "Store.Add", "(name string) error", "Add keeps one item."),
        ("function", "Dump", "(path string) error", ""),
        ("type", "Kind", "", "Kind says what an item is."),
        ("value", "KindPen", " Kind", "a pen"),  # the comment at the end of its line
        ("value", "KindInk", "", "ink"),
        ("class", "Shelf", "", "Shelf holds rows."),
        ("field", "Shelf.Rows", " []Row", ""),
        ("class", "Row", "", "Row is one row of a shelf."),
        ("field", "Row.ID", " int", ""),
        ("value", "Stock", "", "Stock is what the shop holds."),
    }  # not price, db, insert nor count: lowercase
    # a doc comment's first sentence, over its lines; not a directive
    write_ = mapped.module("store/internal/disk").symbols[0]
    assert write_.doc == "Write writes a file of the store, creating it when it is missing."


def test_an_internal_package_imported_from_outside_its_parent_is_private(app):
    reaches = go.private_reaches(Tree(app, LAYOUT))
    assert [(r.source, r.target, r.name, r.file) for r in reaches] == [
        (
            "report",
            "store/internal/disk",
            "example.com/shop/store/internal/disk",
            "report/report.go",
        )
    ]
    assert not go._private("example.com/shop/store/internal/disk", "example.com/shop/store/x")


def test_plain_writes_name_their_table(mapped):
    assert mapped.module("store").writes == (
        ("store/store.go", 31, "items"),  # Exec of a const that inserts
        ("store/store.go", 36, ""),  # os.WriteFile
    )
    assert mapped.module("store/internal/disk").writes == (
        ("store/internal/disk/disk.go", 10, ""),  # OpenFile to write; not the one that reads
    )
    assert mapped.module("report").writes == (("report/report.go", 16, "items"),)


def test_the_tests_of_a_package_are_beside_it(app):
    assert go.tests_importing(Tree(app, LAYOUT)) == {"store": ["store/store_test.go"]}


def test_dependencies_are_the_modules_go_mod_requires(app):
    files = go.source_files(app)
    assert go.imported_packages(app, files) == {"github.com/spf13/cobra"}
    read = weight.reader(app)
    # those marked indirect apart; a module path is kept as written
    assert weight.dependencies(read, LAYOUT) == ["github.com/left/pad", "github.com/spf13/cobra"]


def test_adopt_drafts_the_parts_with_their_uses(adopted, repo):
    assert "Drafted 5 parts" in adopted
    text = (repo / BONES).read_text()
    assert '[parts.report]\npurpose = ""\nuses = ["store", "store/internal/disk"]' in text
    commands = (repo / ".seamful/manifest.toml").read_text()
    assert 'lint = ["go", "vet", "./..."]' in commands
    assert 'test = ["go", "test", "./..."]' in commands


def test_map_shows_the_parts_and_what_is_worth_a_look(agreed, run):
    code, out, _ = run("map")
    assert code == 0
    assert "  store                 keeps the items" in out
    data = json.loads(run("map", "--json")[1])
    warnings = {(f["code"], f["subject"]) for f in data["findings"] if f["severity"] == "warn"}
    assert ("unused-dependency", "github.com/left/pad") in warnings
    assert ("private-reach", "report -> store/internal/disk") in warnings
    assert ("write-not-kept", "store/internal/disk/disk.go") in warnings
    assert ("unused-export", "store: Dump") in warnings
    assert ("missing-description", "store: Dump") in warnings
    assert ("entry-no-use", "entries") in warnings
    assert ("unused-export", "store: Open") not in warnings  # cli opens it
    assert ("unused-export", "store: Row") not in warnings  # met through Shelf.Rows
    assert "store: Dump has no doc comment" in out


def test_a_card(agreed, run):
    out = run("map", "store")[1]
    assert "Open(path string) (*Store, error)" in out
    assert "items: the items table; also written by report" in out
    assert "store/store_test.go" in out
    assert run("map", "store/store.go")[1].startswith("store\n")
    code, _, err = run("map", "cmd/shop/main.go")
    assert code != 0 and "cmd/shop/main.go is the entry point, which is no part" in err


def test_what_starts_the_app(agreed, run):
    rows = [" ".join(line.split()) for line in run("map", "--entries")[1].splitlines()[1:]]
    assert rows == [
        "the entry point main cmd/shop/main.go:5 the shop command —",
        "internal/cli list internal/cli/cli.go:16 cobra.Command{Run: list} —",
        "internal/cli shop internal/cli/cli.go:24 cobra.Command{RunE: …} —",
        'internal/web /items internal/web/web.go:16 http.HandleFunc("/items", addItem) '
        "seam: use add-item",
    ]


def test_who_imports_whom(agreed, run):
    assert run("map", "--imports")[1].splitlines() == [
        "Who imports whom",
        "  internal/cli   → internal/web, store",
        "  internal/web   → store",
        "  report         → store, store/internal/disk",
    ]


def test_pointers_in_both_kinds_of_comment(agreed):
    text = (agreed / ".seamful/shapes/pointers.txt").read_text()
    assert "use add-item in internal/web (internal/web/web.go)" in text  # `// seam:`
    assert "writes items in report (report/report.go), not its owner" in text  # `/* seam: */`
    assert "writes items in store (store/store.go)" in text  # a plain INSERT


def test_the_dry_run_says_what_changed(agreed, run):
    append(agreed, "store/store.go", "\n// Count counts.\nfunc Count() int { return 0 }\n")
    code, out, _ = run("agree", "--dry-run")
    assert code == 0
    assert "  [store]\n  + Count() int" in out


def test_a_new_import_needs_the_yes(agreed, run):
    write(
        agreed,
        "internal/web/more.go",
        'package web\n\nimport "example.com/shop/report"\n\nvar _ = report.Weekly\n',
    )
    out = run("agree", "--dry-run")[1]
    assert "internal/web imports report" in out


def test_a_use_case_test_is_a_go_test(agreed, run):
    assert go.LANGUAGE.use_test("tests/uses", "add-item") == "tests/uses/add_item_test.go"
    assert go.LANGUAGE.holds_test("package uses\n\nfunc TestAddItem(t *testing.T) {}\n")
    assert not go.LANGUAGE.holds_test("package uses\n\nfunc helper() {}\n")
    _no_commands(agreed)
    write(agreed, "tests/uses/add_item_test.go", "package uses\n")
    assert (
        "use-no-test: tests/uses/add_item_test.go: use case add-item has no test" in run("check")[1]
    )


def _no_commands(root: Path) -> None:
    manifest = root / ".seamful/manifest.toml"
    text = manifest.read_text()
    text = text.replace('lint = ["go", "vet", "./..."]\n', "")
    manifest.write_text(text.replace('test = ["go", "test", "./..."]\n', ""))


def test_drafting_a_path_is_not_there_yet(agreed, run):
    code, _, err = run("map", "--use", "add-item", "--draft")
    assert code != 0 and "following calls is not available for Go yet" in err


def test_a_file_tree_sitter_cannot_read_is_unreadable(app):
    write(app, "store/broken.go", "package store\n\nfunc (\n")
    found = go.extract(Tree(app, LAYOUT))
    assert [(u.file, u.part) for u in found.unreadable] == [("store/broken.go", "store")]


def test_an_error_inside_a_body_is_read_around(app):
    write(app, "store/odd.go", "package store\n\nfunc Odd() {\n\tx := (\n}\n\nfunc Even() {}\n")
    found = go.extract(Tree(app, LAYOUT))
    assert found.unreadable == ()
    assert [(u.file, u.line, u.part) for u in found.read_around] == [("store/odd.go", 4, "store")]
    assert {"Odd", "Even"} <= {s.name for s in found.module("store").symbols}


def test_a_body_that_swallows_a_declaration_is_unreadable(app):
    write(app, "store/odd.go", "package store\n\nfunc Start() {\nfunc Exported(x int) {}\n")
    found = go.extract(Tree(app, LAYOUT))
    assert [(u.file, u.part) for u in found.unreadable] == [("store/odd.go", "store")]
    assert found.read_around == ()


def test_map_says_what_was_read_around_a_parse_error(agreed, run):
    write(agreed, "store/odd.go", "package store\n\nfunc Odd() {\n\tx := (\n}\n")
    code, out, err = run("map")
    assert "Read around a parse error: store/odd.go line 4 (store)." in out, out + err


def test_several_commands_are_one_entry_point(app):
    write(app, "cmd/admin/main.go", "package main\n\nfunc main() {}\n")
    found = go.extract(Tree(app, LAYOUT))
    root = found.module("(root)")
    assert root.path == "." and root.files == ("cmd/admin/main.go", "cmd/shop/main.go")
    assert go.started(app, LAYOUT, found) == {"(root)": ["the admin command", "the shop command"]}


def test_check_and_view(agreed, run):
    _no_commands(agreed)
    code, out, _ = run("check")
    assert code == 0, out
    assert "report reaches into store/internal/disk's private names" in out
    page = agreed.parent / "view.html"
    assert run("view", "--no-open", "--out", str(page))[0] == 0
    assert "keeps the items" in page.read_text().lower()


def test_a_token_missing_from_a_declaration_is_unreadable(app):
    write(app, "store/odd.go", "package store\n\nfunc F(a int {\n}\n")
    found = go.extract(Tree(app, LAYOUT))
    assert [(u.file, u.part) for u in found.unreadable] == [("store/odd.go", "store")]
