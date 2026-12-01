"""Reading Swift: the package graph, its targets as parts, what they import, offer, reach
and write, what starts the app, and the commands on top of it, on a small app under
fixtures/swiftapp."""

import shutil
from pathlib import Path

import pytest

from seamful import weight
from seamful.extract import swift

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
