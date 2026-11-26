import json
import shutil
from pathlib import Path

import pytest

from seamful.errors import SeamfulError
from seamful.recipes import all_recipes, digest, find_recipe, load_recipe, substitute

FIX = Path(__file__).parent / "fixtures" / "recipes"


def test_load_recipe_fields():
    r = load_recipe(FIX / "pycli", "path")
    assert r.name == "pycli" and r.needs == ("pylang",) and r.kinds()[0] == "pycli"
    assert r.role == "interface" and r.source == "path"
    assert r.commands == {} and r.layout == {} and r.shapes == () and r.suggest == {}


def test_load_language_recipe_commands_layout_shapes():
    r = load_recipe(FIX / "pylang", "path")
    assert r.commands == {"test": ["python", "-m", "pytest", "-q"]}
    assert r.layout == {
        "language": "python",
        "module_root": "src/{package}",
        "use_tests": "tests/uses",
        "tests": "tests",
        "dependencies": "pyproject.toml:project.dependencies",
        "entry_points": "pyproject.toml:project.scripts",
        "always_used": [],
    }
    assert r.shapes == (
        {
            "name": "interfaces",
            "file": "interfaces.txt",
            "produce": "builtin:python-interfaces",
        },
    )


def test_load_suggestions():
    r = load_recipe(FIX / "pystore", "path")
    assert r.suggest == {"parts": {"store": {"purpose": "Keeps the tasks"}}}


@pytest.mark.parametrize(
    "body, message",
    [
        ('[commands]\ntest = "pytest"\n', "commands.test"),
        ('[[shape]]\nname = "x"\nfile = "x.txt"\n', "produce"),
        ('[[shape]]\nname = "x"\nfile = "x.txt"\nproduce = 1\n', "produce"),
        ('[suggest.modules.x]\npurpose = "a"\n', r"unknown section \[suggest\.modules\]"),
        ('[params]\nname = ""\n', "params.name has no default: say what it is"),
        ('[params]\nname = { what = "a" }\n', "params.name is a default, or"),
    ],
)
def test_malformed_fields_are_errors(tmp_path, body, message):
    (tmp_path / "recipe.toml").write_text('name = "x"\nrole = "capability"\n' + body)
    with pytest.raises(SeamfulError, match=message):
        load_recipe(tmp_path, "path")


def test_missing_recipe_toml_is_error(tmp_path):
    with pytest.raises(SeamfulError):
        load_recipe(tmp_path, "path")


def test_recipe_without_role_is_error(tmp_path):
    (tmp_path / "recipe.toml").write_text('name = "x"\n')
    with pytest.raises(SeamfulError, match="role"):
        load_recipe(tmp_path, "path")


def test_lookup_order_local_beats_path_beats_bank(project, monkeypatch):
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", str(FIX))
    assert find_recipe("pylang", project).source == "path"
    assert find_recipe("python", project).source == "bank"
    shutil.copytree(FIX / "pylang", project.local_recipes_dir / "pylang")
    assert find_recipe("pylang", project).source == "local"


def test_unknown_recipe_names_it(project):
    with pytest.raises(SeamfulError, match="no recipe named 'nope'"):
        find_recipe("nope", project)


def test_substitute_only_declared_params():
    assert substitute("{package} {other} {}", {"package": "todo"}) == "todo {other} {}"


def test_digest_changes_with_content(tmp_path):
    copy = tmp_path / "pylang"
    shutil.copytree(FIX / "pylang", copy)
    before = digest(load_recipe(copy, "path"))
    assert before.startswith("sha256:")
    assert before == digest(load_recipe(FIX / "pylang", "path"))
    template = copy / "templates" / ".gitignore"
    template.write_bytes(template.read_bytes() + b"x")
    assert digest(load_recipe(copy, "path")) != before


def test_bank_recipes_load(project):
    recipes = {r.name: r for r in all_recipes(project)}
    assert {"python", "cli"} <= set(recipes)
    assert recipes["python"].params == {"package": ""}
    assert recipes["python"].about == {"package": "the import name of the package"}
    assert recipes["cli"].needs == ("python",)


def test_all_recipes_first_name_wins(project, monkeypatch):
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", str(FIX))
    shutil.copytree(FIX / "pylang", project.local_recipes_dir / "pylang")
    sources = [r.source for r in all_recipes(project) if r.name == "pylang"]
    assert sources == ["local"]


def test_recipes_command_lists_and_filters(run, project, monkeypatch):
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", str(FIX))
    code, out, _ = run("recipes", "--json")
    names = {r["name"] for r in json.loads(out)["recipes"]}
    assert code == 0 and {"python", "cli", "pylang", "pycli"} <= names
    code, out, _ = run("recipes", "pyc", "--json")
    listed = json.loads(out)["recipes"]
    assert [r["name"] for r in listed] == ["pycli"]
    assert listed[0]["role"] == "interface"
    assert listed[0]["source"] == "path" and listed[0]["kinds"] == ["pycli"]
    code, out, _ = run("recipes", "language")
    assert code == 0 and "python" in out and "cli" not in out.split()
