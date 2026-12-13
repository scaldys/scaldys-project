"""The ``init`` command: where it refuses to run, the project it creates, git and uv sync."""

import io
import subprocess
import tomllib
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from typer.testing import CliRunner

from scaldys_project.cli.cli import app
from scaldys_project.cli.commands import cmd_init
from scaldys_project.common.config import load_config
from scaldys_project.common.utils import format_command
from tests.helpers import completed_ok, init_answers, logged_commands, make_template

pytestmark = pytest.mark.integration


runner = CliRunner()


@pytest.mark.usefixtures("info_logs")
@pytest.mark.parametrize("mode", ["wheel_only", "pyinstaller", "pyruntime"])
def test_init_creates_a_project_with_a_valid_configuration(tmp_path, monkeypatch, mode):
    template = make_template(tmp_path / "template")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    answers = init_answers(mode)
    result = runner.invoke(
        app, ["init", "--local", str(template), "--no-git", "--no-sync"], input=answers
    )
    assert result.exit_code == 0, result.output
    project = work / "demo-app"
    cfg = load_config(project)
    assert cfg.app.deployment_mode == mode
    assert cfg.windows.deployment_mode == cfg.linux.deployment_mode == mode

    # The commands accept the new project at once.
    monkeypatch.chdir(project)
    result = runner.invoke(app, ["config"])
    assert result.exit_code == 0, result.output
    assert "demo-app 0.1.0" in result.output


@pytest.mark.usefixtures("info_logs")
def test_init_refuses_inside_workspace(tmp_workspace, monkeypatch, caplog):
    """init refuses to run inside an existing uv workspace, before it asks anything."""
    monkeypatch.chdir(tmp_workspace.lib)
    result = runner.invoke(app, ["init"], input=init_answers("wheel_only"))
    assert result.exit_code == 1
    assert "Refusing to create a project inside the uv workspace" in caplog.text
    assert "Project name" not in result.output
    assert not (tmp_workspace.lib / "demo-app").exists()


def _init(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answers: str, template: Path | None = None
) -> Path:
    """Run ``init --local`` in tmp_path/work with *answers* on stdin; return the new project."""
    template = template or make_template(tmp_path / "template")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setattr("sys.stdin", io.StringIO(answers))
    cmd_init.init(local=template, template_ref="main", force=False, no_git=False, no_sync=False)
    return (work / "demo-app").resolve()


@pytest.mark.usefixtures("info_logs")
def test_init_shows_the_git_and_uv_sync_commands(tmp_path, monkeypatch, caplog):
    run = MagicMock(side_effect=completed_ok)
    monkeypatch.setattr(cmd_init.subprocess, "run", run)
    project = _init(tmp_path, monkeypatch, init_answers("wheel_only", git=True, sync=True))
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
        assert f"(in {project})" in line
    # The commit message has spaces: it is quoted, so the line can be pasted.
    assert format_command(["chore: initial project scaffolded from scaldys-template"]) in lines[2]


@pytest.mark.usefixtures("info_logs")
def test_init_stops_git_at_the_first_failure(tmp_path, monkeypatch, caplog):
    run = MagicMock(return_value=subprocess.CompletedProcess([], 128))
    monkeypatch.setattr(cmd_init.subprocess, "run", run)
    _init(tmp_path, monkeypatch, init_answers("wheel_only", git=True))
    assert run.call_count == 1
    assert len(logged_commands(caplog)) == 1
    assert "git initialisation failed" in caplog.text


@pytest.mark.usefixtures("info_logs")
@pytest.mark.parametrize(
    "template_config",
    [
        "",  # the template has an empty file
        '[windows]\ndeployment_mode = "pyinstaller"\nscript_dir = "w"\n',
        '# comment\n[cython]\ncompiled_modules = []\n\n[app]\nexe_name = "x"\n',
        '[app]\ndeployment_mode = "pyinstaller"\n',
    ],
)
def test_init_sets_the_chosen_deployment_mode(tmp_path, monkeypatch, template_config):
    template = make_template(tmp_path / "template", template_config)
    project = _init(tmp_path, monkeypatch, init_answers("pyruntime"), template)
    data = tomllib.loads((project / "scaldys-project.toml").read_text(encoding="utf-8"))
    assert data["app"]["deployment_mode"] == "pyruntime"
    for section in ("windows", "linux"):
        assert data.get(section, {}).get("deployment_mode", "pyruntime") == "pyruntime"
    assert load_config(project).windows.deployment_mode == "pyruntime"


@pytest.mark.usefixtures("info_logs")
def test_init_writes_the_file_a_template_lacks(tmp_path, monkeypatch):
    template = make_template(tmp_path / "template")
    (template / "scaldys-project.toml").unlink()
    project = _init(tmp_path, monkeypatch, init_answers("pyruntime"), template)
    assert load_config(project).app.deployment_mode == "pyruntime"
