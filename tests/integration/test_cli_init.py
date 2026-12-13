"""The ``init`` command: where it refuses to run, and the project it creates."""

from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from scaldys_project.cli.cli import app
from scaldys_project.common.config import load_config
from tests.helpers import answer_lines

pytestmark = pytest.mark.integration


runner = CliRunner()


def _template(root: Path) -> Path:
    """A minimal scaldys-template whose file sets the mode in [windows] only."""
    (root / "src" / "scaldys_template").mkdir(parents=True)
    (root / "src" / "scaldys_template" / "__init__.py").write_text("", encoding="utf-8")
    (root / "pyproject.toml").write_text(
        '[project]\nname = "scaldys-template"\nversion = "0.9.0"\n', encoding="utf-8"
    )
    (root / "scaldys-project.toml").write_text(
        '[windows]\nscript_dir = "packaging/windows"\ndeployment_mode = "pyinstaller"\n',
        encoding="utf-8",
    )
    return root


@pytest.mark.usefixtures("info_logs")
@pytest.mark.parametrize("mode", ["wheel_only", "pyinstaller", "pyruntime"])
def test_init_creates_a_project_with_a_valid_configuration(tmp_path, monkeypatch, mode):
    template = _template(tmp_path / "template")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    answers = answer_lines(
        "demo-app",  # project name
        "",  # package name
        "",  # slug
        "",  # organisation
        "",  # author
        "",  # email
        "",  # description
        "",  # version
        "",  # GitHub
        mode,
        "",  # target directory
        "n",  # git
        "n",  # uv sync
        "y",  # proceed
    )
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


def test_init_refuses_inside_workspace(tmp_workspace, monkeypatch):
    """init refuses to run inside an existing uv workspace."""
    monkeypatch.chdir(tmp_workspace.lib)
    with patch("scaldys_project.cli.commands.cmd_init._collect_params") as collect:
        result = runner.invoke(app, ["init"])
    assert result.exit_code == 1
    collect.assert_not_called()
