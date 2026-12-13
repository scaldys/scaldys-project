"""Unit tests of ``scaldys_project.cli.commands.cmd_publish``: checks and the uv publish command."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest
import typer

from scaldys_project.cli.commands import cmd_publish
from scaldys_project.common.utils import format_command
from tests.helpers import completed_ok, logged_commands, write_config, write_file

pytestmark = pytest.mark.unit


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A standalone project ``x`` at the working directory."""
    write_file(tmp_path / "pyproject.toml", '[project]\nname = "x"\nversion = "1.0"\n')
    write_config(tmp_path)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _publish(test: bool = False) -> None:
    cmd_publish.publish(test=test, packages=None, all_packages=False)


def test_publish_checks_the_wheels_in_dist(project, monkeypatch):
    """publish keeps its per-project safety checks before it runs uv publish."""
    run = MagicMock(side_effect=completed_ok)
    monkeypatch.setattr(cmd_publish.subprocess, "run", run)
    with pytest.raises(typer.Exit):
        _publish()  # no dist/
    dist = project / "dist"
    dist.mkdir()
    with pytest.raises(typer.Exit):
        _publish()  # no wheel
    (dist / "x-1.0-py3-none-any.whl").write_bytes(b"")
    with pytest.raises(typer.Exit):
        _publish()  # pure wheel only
    (dist / "x-1.0-cp313-cp313-win_amd64.whl").write_bytes(b"")
    (dist / "x-1.1-cp313-cp313-win_amd64.whl").write_bytes(b"")
    with pytest.raises(typer.Exit):
        _publish()  # several binary wheels
    run.assert_not_called()

    (dist / "x-1.1-cp313-cp313-win_amd64.whl").unlink()
    _publish(test=True)
    cmd = run.call_args.args[0]
    assert cmd[:2] == ["uv", "publish"]
    assert cmd[-2:] == ["--index", "testpypi"]
    assert run.call_args.kwargs["cwd"] == project


@pytest.mark.usefixtures("info_logs")
@pytest.mark.parametrize("test_index", [False, True])
def test_publish_shows_the_uv_publish_command(project, monkeypatch, caplog, test_index):
    wheel = write_file(project / "dist" / "demo-1.0-cp313-cp313-win_amd64.whl")
    run = MagicMock(side_effect=completed_ok)
    monkeypatch.setattr(cmd_publish.subprocess, "run", run)
    _publish(test=test_index)
    cmd = run.call_args.args[0]
    assert cmd[:3] == ["uv", "publish", str(wheel)]
    assert ("testpypi" in cmd) is test_index
    assert logged_commands(caplog) == [f"Command: {format_command(cmd)}"]
