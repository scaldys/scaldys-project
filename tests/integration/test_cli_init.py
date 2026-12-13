"""The ``init`` command: where it refuses to run, and the project it creates."""

import pytest
from typer.testing import CliRunner

from scaldys_project.cli.cli import app
from scaldys_project.common.config import load_config
from tests.helpers import init_answers, make_template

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
