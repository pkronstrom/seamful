import pytest

from {package}.__main__ import main


def test_help_exits_zero():
    with pytest.raises(SystemExit) as exit_:
        main(["--help"])
    assert exit_.value.code == 0
