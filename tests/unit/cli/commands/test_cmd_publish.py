"""Unit tests of ``scaldys_project.cli.commands.cmd_publish``: checks and the uv publish command."""

from unittest.mock import MagicMock, patch

import pytest
import typer

from scaldys_project.cli.commands import cmd_publish
from scaldys_project.cli.commands.cmd_publish import _publish_one
from scaldys_project.common.utils import format_command
from tests.helpers import completed_ok, logged_commands, write_file

pytestmark = pytest.mark.unit


def test_publish_one_checks(tmp_path):
    """_publish_one keeps its per-project safety checks."""
    with pytest.raises(typer.Exit):
        _publish_one(tmp_path, test=False)  # no dist/
    dist = tmp_path / "dist"
    dist.mkdir()
    with pytest.raises(typer.Exit):
        _publish_one(tmp_path, test=False)  # no wheel
    (dist / "x-1.0-py3-none-any.whl").write_bytes(b"")
    with pytest.raises(typer.Exit):
        _publish_one(tmp_path, test=False)  # pure wheel only
    (dist / "x-1.0-cp313-cp313-win_amd64.whl").write_bytes(b"")
    (dist / "x-1.1-cp313-cp313-win_amd64.whl").write_bytes(b"")
    with pytest.raises(typer.Exit):
        _publish_one(tmp_path, test=False)  # several binary wheels
    (dist / "x-1.1-cp313-cp313-win_amd64.whl").unlink()
    with patch("scaldys_project.cli.commands.cmd_publish.subprocess.run") as run:
        run.return_value.returncode = 0
        _publish_one(tmp_path, test=True)
    cmd = run.call_args.args[0]
    assert cmd[:2] == ["uv", "publish"]
    assert cmd[-2:] == ["--index", "testpypi"]
    assert run.call_args.kwargs["cwd"] == tmp_path


@pytest.mark.usefixtures("info_logs")
@pytest.mark.parametrize("test_index", [False, True])
def test_publish_shows_the_uv_publish_command(tmp_path, monkeypatch, caplog, test_index):
    wheel = write_file(tmp_path / "dist" / "demo-1.0-cp313-cp313-win_amd64.whl")
    run = MagicMock(side_effect=completed_ok)
    monkeypatch.setattr(cmd_publish.subprocess, "run", run)
    cmd_publish._publish_one(tmp_path, test=test_index)
    cmd = run.call_args.args[0]
    assert cmd[:3] == ["uv", "publish", str(wheel)]
    assert ("testpypi" in cmd) is test_index
    assert logged_commands(caplog) == [f"Command: {format_command(cmd)}"]
