"""Reading TypeScript: the parts, what they import, export, reach and write, what starts
the app, and the commands on top of it, on a small app under fixtures/tsapp."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import BONES, append, write

from seamful.extract import typescript
from seamful.extract.contract import Tree

APP = Path(__file__).parent / "fixtures" / "tsapp"
LAYOUT = {
    "language": "typescript",
    "module_root": "src",
    "use_tests": "tests/uses",
    "tests": "tests",
    "dependencies": "package.json:dependencies",
    "entry_points": "package.json:bin",
}
PURPOSES = {
    "cli": "The shop command",
    "plugins": "Finds the plugins",
    "report": "The weekly report",
    "setup": "Sets the process up",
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


@pytest.fixture
def app(tmp_path) -> Path:
    root = tmp_path / "app"
    shutil.copytree(APP, root)
    return root


@pytest.fixture
def mapped(app):
    return typescript.extract_typescript(Tree(app, LAYOUT))


def _commit(root: Path) -> None:
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "the app"], cwd=root, check=True)


@pytest.fixture
def adopted(repo, run):
    shutil.copytree(APP, repo, dirs_exist_ok=True)
    _commit(repo)
    assert run("init")[0] == 0
    code, out, err = run("add", "typescript", "--adopt")
    assert code == 0, err
    return out


@pytest.fixture
def agreed(adopted, repo, run):
    text = (repo / BONES).read_text()
    for name, purpose in PURPOSES.items():
        text = text.replace(
            f'[parts.{name}]\npurpose = ""', f'[parts.{name}]\npurpose = "{purpose}"'
        )
    keeps = '\nkeeps = { items = "the items table" }'
    store = '[parts.store]\npurpose = "Keeps the items"\nuses = []'
    text = text.replace(store, store + keeps)
    (repo / BONES).write_text(text + USE)
    write(repo, "tests/uses/add-item.test.ts", 'test("adds an item", () => {});\n')
    code, out, err = run("agree", "first shape")
    assert code == 0, out + err
    return repo


def test_a_part_is_a_file_or_folder_under_src_and_index_is_its_face(mapped):
    names = [m.name for m in mapped.modules]
    # the module root's own index.ts is the entry point; a .d.ts and the tests are no part
    assert names == ["(root)", "cli", "plugins", "report", "setup", "store", "web"]
    assert mapped.unreadable == ()
    web = mapped.module("web")
    assert (
        web.path == "src/web" and web.doc == "The web server: routes and the app that serves them."
    )
    assert mapped.part_of("src/web/app.test.ts") == "web"  # a file of the folder, not a part
    assert mapped.part_of("src/index.ts") == "(root)"


def test_every_kind_of_import_is_a_use(mapped):
    sites = {(s.target, s.line, s.named, s.names) for s in mapped.module("report").sites}
    assert sites == {
        ("store", 2, False, ("Item",)),  # `import type`, through a tsconfig paths alias
        ("store", 3, False, ("secret",)),
        ("setup", 5, False, ()),  # require("./setup")
        ("plugins", 8, True, ("./plugins/",)),  # import(`./plugins/${kind}`): a load by name
    }
    cli = {(s.target, s.names) for s in mapped.module("cli").sites}
    assert cli == {("web", ("createApp",)), ("setup", ())}  # `import "./setup"` too
    assert mapped.module("(root)").imports == ("web",)  # export { … } from "./web"


def test_a_part_offers_what_its_face_exports(mapped):
    symbols = {(s.kind, s.name, s.signature, s.doc) for s in mapped.module("web").symbols}
    assert symbols == {
        ("function", "createApp", "(): typeof app", "Makes the app that serves the shop."),
        ("value", "routes", ": string[]", "The paths the app serves."),
    }
    store = {(s.kind, s.name, s.signature) for s in mapped.module("store").symbols}
    assert ("method", "Store.add", "(name: string): Item") in store
    assert ("type", "Item", "") in store
    assert not any(name.endswith("hidden") for _, name, _ in store)  # private
    report = mapped.module("report").symbols[0]
    assert report.signature == "async (kind: string): Promise<Item[]>"


def test_reaching_past_a_face_is_private(app):
    reaches = typescript.private_reaches(Tree(app, LAYOUT))
    assert [(r.source, r.target, r.name, r.file) for r in reaches] == [
        ("report", "store", "./store/internal", "src/report.ts"),
        (None, "store", "../src/store/internal", "tests/store.test.ts"),
    ]  # src/web/app.test.ts imports ./app: a test in the part's own folder


def test_plain_writes_name_their_table(mapped):
    assert mapped.module("store").writes == (
        ("src/store/index.ts", 14, "items"),
        ("src/store/index.ts", 29, ""),
    )


def test_the_tests_that_import_a_part(app):
    assert typescript.tests_importing(Tree(app, LAYOUT)) == {
        "store": ["tests/store.test.ts"],
        "web": ["src/web/app.test.ts"],
    }


def test_packages_imported_by_name(app):
    files = typescript.source_files(app / "src")
    assert "express" in typescript.imported_packages(app, files)
    assert not any(p.startswith(("@/", ".")) for p in typescript.imported_packages(app, files))


def test_adopt_drafts_the_parts_with_their_uses(adopted, repo):
    assert "Drafted 6 parts" in adopted
    text = (repo / BONES).read_text()
    assert '[parts.report]\npurpose = ""\nuses = ["plugins", "setup", "store"]' in text
    commands = (repo / ".seamful/manifest.toml").read_text()
    assert 'lint = ["npx", "tsc", "--noEmit"]' in commands
    assert 'test = ["npm", "test"]' in commands  # package.json has a test script


def test_npm_test_only_when_package_json_has_a_test_script(repo, run):
    shutil.copytree(APP, repo, dirs_exist_ok=True)
    data = json.loads((repo / "package.json").read_text())
    del data["scripts"]
    (repo / "package.json").write_text(json.dumps(data))
    _commit(repo)
    assert run("init")[0] == 0
    assert run("add", "typescript", "--adopt")[0] == 0
    commands = (repo / ".seamful/manifest.toml").read_text()
    assert "lint = " in commands and '"npm"' not in commands


def test_map_shows_the_parts_and_what_is_worth_a_look(agreed, run):
    code, out, _ = run("map")
    assert code == 0
    assert "  store     keeps the items          30   42%" in out
    data = json.loads(run("map", "--json")[1])
    warnings = {(f["code"], f["subject"]) for f in data["findings"] if f["severity"] == "warn"}
    assert ("unused-dependency", "left-pad") in warnings
    assert ("private-reach", "report -> store") in warnings
    assert ("test-reach", "store") in warnings
    assert ("write-not-kept", "src/store/index.ts") in warnings
    assert ("unused-export", "store: dump") in warnings
    assert ("missing-description", "store: dump") in warnings
    assert ("entry-no-use", "entries") in warnings
    assert "(as left-pad)" in out and "with no doc comment" in out


def test_a_card(agreed, run):
    out = run("map", "store")[1]
    assert "  OFFERS        type Item                        One thing for sale." in out
    assert "  KEEPS         items: the items table; also written by report" in out
    assert "tests/store.test.ts (imports it)" in out
    assert run("map", "src/store/internal.ts")[1].startswith("store\n")


def test_what_starts_the_app(agreed, run):
    rows = [" ".join(line.split()) for line in run("map", "--entries")[1].splitlines()[1:]]
    assert rows == [
        "cli (the file) src/cli.ts:1 the shop command",
        "the entry point (the file) src/index.ts:1 the main of shop",
        'web /items src/web/app.ts:12 app.get("/items", …) —',
        'web addItem src/web/app.ts:16 app.post("/items", addItem) seam: use add-item',
    ]


def test_who_imports_whom(agreed, run):
    assert run("map", "--imports")[1].splitlines() == [
        "Who imports whom",
        "  cli      → setup, web",
        "  report   → plugins, setup, store",
        "  web      → store",
    ]


def test_pointers_in_both_kinds_of_comment(agreed):
    text = (agreed / ".seamful/shapes/pointers.txt").read_text()
    assert "use add-item in web (src/web/app.ts)" in text  # `// seam:`
    assert "writes items in report (src/report.ts), not its owner" in text  # `/* seam: */`
    assert "writes items in store (src/store/index.ts)" in text  # a plain INSERT


def test_the_dry_run_says_what_changed(agreed, run):
    append(
        agreed,
        "src/web/routes.ts",
        "\n/** One path. */\nexport function path(n: number): string {\n  return routes[n];\n}\n",
    )
    write(
        agreed,
        "src/web/index.ts",
        'export * from "./routes";\nexport { createApp } from "./app";\n',
    )
    code, out, _ = run("agree", "--dry-run")
    assert code == 0
    assert "  [web]\n  + path(n: number): string" in out


def test_a_new_import_needs_the_yes(agreed, run):
    append(agreed, "src/setup.ts", 'import { names } from "./plugins";\nconsole.log(names);\n')
    out = run("agree", "--dry-run")[1]
    assert "setup imports plugins, and setup's uses does not name plugins (src/setup.ts:3)" in out


def test_drafting_a_path_is_not_there_yet(agreed, run):
    code, _, err = run("map", "--use", "add-item", "--draft")
    assert code != 0 and "following calls is not available for TypeScript yet" in err
    out = run("map", "--use")[1]
    assert "following calls is not available for TypeScript yet" in out


def test_a_workspace_package_and_an_alias_are_parts_of_the_app(tmp_path):
    root = tmp_path / "mono"
    write(root, "package.json", '{"name": "mono", "workspaces": ["packages/*"]}')
    write(root, "packages/core/package.json", '{"name": "@m/core", "main": "dist/index.js"}')
    write(
        root,
        "packages/core/tsconfig.json",
        '{"compilerOptions": {"outDir": "dist", "rootDir": "src"}}',
    )
    write(root, "packages/core/src/index.ts", "export function core(): void {}\n")
    write(root, "packages/core/src/deep.ts", "export const deep = 1;\n")
    write(
        root,
        "packages/web/src/index.ts",
        'import { core } from "@m/core";\nimport { deep } from "@m/core/src/deep";\n',
    )
    layout = LAYOUT | {"module_root": "packages"}
    found = typescript.extract_typescript(Tree(root, layout))
    assert found.module("web").imports == ("core",)
    assert [s.name for s in found.module("core").symbols] == ["core"]  # its face, from package.json
    reaches = typescript.private_reaches(Tree(root, layout))
    assert [(r.source, r.target, r.name) for r in reaches] == [("web", "core", "@m/core/src/deep")]


def test_a_file_tree_sitter_cannot_read_is_unreadable(app):
    write(app, "src/broken.ts", "export function (\n")
    found = typescript.extract_typescript(Tree(app, LAYOUT))
    assert [(u.file, u.part) for u in found.unreadable] == [("src/broken.ts", "broken")]


def test_an_error_inside_a_body_is_read_around(app):
    odd = "export function odd() {\n  const x = (;\n}\n\nexport function even() {}\n"
    write(app, "src/odd.ts", odd)
    found = typescript.extract_typescript(Tree(app, LAYOUT))
    assert found.unreadable == ()
    assert [(u.file, u.part) for u in found.read_around] == [("src/odd.ts", "odd")]
    assert {"odd", "even"} <= {s.name for s in found.module("odd").symbols}


def test_a_body_that_swallows_a_declaration_is_unreadable(app):
    odd = "export function start() {\n  const x = 1;\nexport function later() {}\n"
    write(app, "src/odd.ts", odd)
    found = typescript.extract_typescript(Tree(app, LAYOUT))
    assert [(u.file, u.part) for u in found.unreadable] == [("src/odd.ts", "odd")]
    assert found.read_around == ()


def test_check_and_view(agreed, run):
    manifest = agreed / ".seamful/manifest.toml"
    text = manifest.read_text()
    text = text.replace('lint = ["npx", "tsc", "--noEmit"]\n', "").replace(
        'test = ["npm", "test"]\n', ""
    )
    manifest.write_text(text)
    code, out, _ = run("check")
    assert code == 0, out
    assert "report reaches into store's private names" in out
    page = agreed.parent / "view.html"
    assert run("view", "--no-open", "--out", str(page))[0] == 0
    assert "keeps the items" in page.read_text().lower()


def test_a_signature_is_on_one_line_and_a_folder_with_no_face_offers_nothing(app):
    write(app, "src/multi.ts", "export function f(\n  a: number,\n  b: string,\n): void {}\n")
    write(app, "src/loose/one.ts", "export function one(): void {}\n")
    found = typescript.extract_typescript(Tree(app, LAYOUT))
    assert found.module("multi").symbols[0].signature == "(a: number, b: string): void"
    assert found.module("loose").symbols == ()


def test_line_comments_directly_above_describe_a_declaration(app):
    write(
        app,
        "src/notes.ts",
        "// Says hello.\n// More about it.\nexport function hello(): void {}\n\n"
        "// Not this one: a blank line follows.\n\nexport function bare(): void {}\n\n"
        "// seam: use add-item\n// Adds one.\nexport type Added = number;\n\n"
        "// A line comment.\n/** The doc comment wins. */\nexport const both = 1;\n",
    )
    found = typescript.extract_typescript(Tree(app, LAYOUT))
    docs = {s.name: s.doc for s in found.module("notes").symbols}
    assert docs == {
        "hello": "Says hello.",
        "bare": "",
        "Added": "Adds one.",
        "both": "The doc comment wins.",
    }


def test_an_error_in_a_namespace_is_no_error_in_a_body(app):
    odd = "export namespace N {\n  export function f( { }\n  export function g() {}\n}\n"
    write(app, "src/odd.ts", odd)
    found = typescript.extract_typescript(Tree(app, LAYOUT))
    assert [(u.file, u.part) for u in found.unreadable] == [("src/odd.ts", "odd")]
