from typer.testing import CliRunner

from {package}.__main__ import app


def test_help_exits_zero():
    result = CliRunner().invoke(app, ["--help"])
    assert result.exit_code == 0
