"""The ``test`` and ``publish`` commands, in a standalone project and a workspace."""

from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from scaldys_project.cli.cli import app
from tests.helpers import make_member, write_config, write_file

pytestmark = pytest.mark.integration


runner = CliRunner()


def test_test_outside_workspace(tmp_path, monkeypatch):
    """Outside a workspace, test runs plain pytest in the cwd; --package is an error."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "solo"\nversion = "1"\n')
    write_config(tmp_path)
    monkeypatch.chdir(tmp_path)
    with patch("scaldys_project.cli.commands.cmd_test.subprocess.run") as run:
        run.return_value.returncode = 0
        assert runner.invoke(app, ["test"]).exit_code == 0
        assert run.call_args.args[0][:3] == ["uv", "run", "pytest"]
        run.reset_mock()
        assert runner.invoke(app, ["test", "-p", "solo"]).exit_code == 2
        run.assert_not_called()


def test_test_in_member_and_failure_code(tmp_workspace, monkeypatch):
    """test inside a member runs only that member and propagates pytest's exit code."""
    monkeypatch.chdir(tmp_workspace.lib)
    with patch("scaldys_project.cli.commands.cmd_test.subprocess.run") as run:
        run.return_value.returncode = 3
        result = runner.invoke(app, ["test"])
    assert result.exit_code == 3
    assert run.call_args.args[0][:4] == ["uv", "run", "--package", "wslib"]


def test_publish_outside_workspace(tmp_path, monkeypatch):
    """Outside a workspace, publish acts on the project root."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "solo"\nversion = "1"\n')
    write_config(tmp_path)
    monkeypatch.chdir(tmp_path)
    wheel = write_file(tmp_path / "dist" / "solo-1-cp313-cp313-win_amd64.whl")
    with patch("scaldys_project.cli.commands.cmd_publish.subprocess.run") as run:
        run.return_value.returncode = 0
        assert runner.invoke(app, ["publish"]).exit_code == 0
    assert run.call_args.args[0] == ["uv", "publish", str(wheel)]
    assert run.call_args.kwargs["cwd"] == tmp_path


def test_test_per_member_and_virtual_root(tmp_workspace, monkeypatch):
    """test runs 'uv run --package' per member, or plain pytest at a virtual root."""
    monkeypatch.chdir(tmp_workspace.root)
    with patch("scaldys_project.cli.commands.cmd_test.subprocess.run") as run:
        run.return_value.returncode = 0
        result = runner.invoke(app, ["test", "--all-packages"])
        assert result.exit_code == 0, result.output
        cmds = [c.args[0] for c in run.call_args_list]
        cwds = {c.kwargs["cwd"] for c in run.call_args_list}
        assert cmds[0][:6] == ["uv", "run", "--package", "wslib", "pytest", "packages/wslib/tests"]
        assert cmds[1][:6] == ["uv", "run", "--package", "wsapp", "pytest", "packages/wsapp/tests"]
        assert cwds == {tmp_workspace.root}

        run.reset_mock()
        result = runner.invoke(app, ["test"])
        assert result.exit_code == 0, result.output
        assert run.call_args.args[0][:3] == ["uv", "run", "pytest"]
        assert run.call_args.kwargs["cwd"] == tmp_workspace.root


def test_publish_skips_private_members(tmp_workspace, monkeypatch):
    """publish --all-packages skips members with the Private classifier."""
    make_member(
        tmp_workspace.root,
        "wsprivate",
        version="1.0",
        mode="pyinstaller",
        extra_project='classifiers = ["Private :: Do Not Upload"]\n',
    )
    for member in ("wslib", "wsapp", "wsprivate"):
        write_file(
            tmp_workspace.root
            / "packages"
            / member
            / "dist"
            / f"{member}-1-cp313-cp313-win_amd64.whl"
        )
    monkeypatch.chdir(tmp_workspace.root)
    with patch("scaldys_project.cli.commands.cmd_publish.subprocess.run") as run:
        run.return_value.returncode = 0
        result = runner.invoke(app, ["publish", "--all-packages"])
    assert result.exit_code == 0, result.output
    published = [c.kwargs["cwd"] for c in run.call_args_list]
    assert published == [tmp_workspace.lib, tmp_workspace.app]
