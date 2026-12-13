"""Unit tests of ``scaldys_project.cli.commands.cmd_init``: git, uv sync and deployment_mode."""

import subprocess
import tomllib
from unittest.mock import MagicMock

import pytest

from scaldys_project.cli.commands import cmd_init
from scaldys_project.common.config import load_config
from scaldys_project.common.utils import format_command
from tests.helpers import completed_ok, logged_commands

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("info_logs")]


def test_init_shows_the_git_and_uv_sync_commands(tmp_path, monkeypatch, caplog):
    run = MagicMock(side_effect=completed_ok)
    monkeypatch.setattr(cmd_init.subprocess, "run", run)
    cmd_init._run_post_init(tmp_path, init_git=True, run_sync=True)
    ran = [c.args[0] for c in run.call_args_list]
    assert [c[:2] for c in ran] == [
        ["git", "init"],
        ["git", "add"],
        ["git", "commit"],
        ["uv", "sync"],
    ]
    lines = logged_commands(caplog)
    assert len(lines) == 4
    for cmd, line in zip(ran, lines, strict=True):
        assert line.startswith(f"Command: {format_command(cmd)}")
        assert f"(in {tmp_path})" in line
    # The commit message has spaces: it is quoted, so the line can be pasted.
    assert format_command(["chore: initial project scaffolded from scaldys-template"]) in lines[2]


def test_init_stops_git_at_the_first_failure(tmp_path, monkeypatch, caplog):
    run = MagicMock(return_value=subprocess.CompletedProcess([], 128))
    monkeypatch.setattr(cmd_init.subprocess, "run", run)
    cmd_init._run_post_init(tmp_path, init_git=True, run_sync=False)
    assert run.call_count == 1
    assert len(logged_commands(caplog)) == 1
    assert "git initialisation failed" in caplog.text


@pytest.mark.parametrize(
    "template",
    [
        None,  # the template has no file
        '[windows]\ndeployment_mode = "pyinstaller"\nscript_dir = "w"\n',
        '# comment\n[cython]\ncompiled_modules = []\n\n[app]\nexe_name = "x"\n',
        '[app]\ndeployment_mode = "pyinstaller"\n',
    ],
)
def test_init_sets_the_chosen_deployment_mode(tmp_path, template):
    target = tmp_path / "scaldys-project.toml"
    if template is not None:
        target.write_text(template, encoding="utf-8")
    cmd_init._set_deployment_mode(target, "pyruntime")
    data = tomllib.loads(target.read_text(encoding="utf-8"))
    assert data["app"]["deployment_mode"] == "pyruntime"
    for section in ("windows", "linux"):
        assert data.get(section, {}).get("deployment_mode", "pyruntime") == "pyruntime"
    assert load_config(tmp_path).windows.deployment_mode == "pyruntime"
