"""A scaldys-project.toml is required; 'config' shows it and 'config new' creates it."""

import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from scaldys_project.cli.cli import app
from scaldys_project.common.config import (
    SOURCE_APP,
    SOURCE_DEFAULT,
    SOURCE_PROJECT,
    SOURCE_ROOT,
    is_virtual_root,
    load_config,
)
from scaldys_project.common.workspace import WorkspaceError
from tests.helpers import answer_lines, init_answers, write_config

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("info_logs")]


runner = CliRunner()


NOT_FOUND = "No scaldys-project.toml found"


def _out(result, caplog) -> str:
    """What the command printed and logged."""
    return result.output + caplog.text


def _project(root: Path, name: str = "solo") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "1.0.0"\n', encoding="utf-8"
    )
    return root


@pytest.fixture
def solo(tmp_path, monkeypatch) -> Path:
    """A standalone project without scaldys-project.toml, at the cwd."""
    path = _project(tmp_path / "solo")
    monkeypatch.chdir(path)
    return path


COMMANDS = [
    ["check"],
    ["build", "all"],
    ["build", "docs"],
    ["build", "windows"],
    ["build", "linux"],
    ["build", "platforms"],
    ["clean", "all"],
    ["clean", "windows"],
    ["ci", "lint"],
    ["ci", "all"],
    ["format", "python"],
    ["test"],
    ["publish"],
]


@pytest.mark.parametrize("args", COMMANDS, ids=" ".join)
def test_every_command_stops_without_the_file(solo, args, caplog):
    with patch("subprocess.run") as run:
        result = runner.invoke(app, args)
    assert result.exit_code == 1, _out(result, caplog)
    assert NOT_FOUND in _out(result, caplog)
    assert "scaldys-project config new" in _out(result, caplog)
    run.assert_not_called()


def test_a_build_without_the_file_builds_nothing(solo):
    with patch("scaldys_project.cli.commands.cmd_build.WindowsBuilder") as builder:
        result = runner.invoke(app, ["build", "windows"])
    assert result.exit_code == 1
    builder.assert_not_called()


@pytest.mark.parametrize("args", COMMANDS, ids=" ".join)
def test_help_works_without_the_file(solo, args, caplog):
    result = runner.invoke(app, [*args, "--help"])
    assert result.exit_code == 0, result.output
    assert NOT_FOUND not in _out(result, caplog)
    assert "Usage" in _out(result, caplog)


@pytest.mark.parametrize("group", ["build", "clean", "ci", "format"])
def test_a_group_alone_shows_its_help(solo, group, caplog):
    result = runner.invoke(app, [group])
    assert NOT_FOUND not in _out(result, caplog)
    assert "Usage" in _out(result, caplog)


def test_init_runs_without_the_file(solo, caplog):
    result = runner.invoke(app, ["init"], input=init_answers("wheel_only", proceed=False))
    assert result.exit_code == 0, result.output
    assert NOT_FOUND not in _out(result, caplog)
    assert "Aborted" in _out(result, caplog)


def test_an_invalid_file_stops_with_what_is_wrong(solo, caplog):
    (solo / "scaldys-project.toml").write_text('[windows]\nscript_dir = "w"\n', encoding="utf-8")
    result = runner.invoke(app, ["check"])
    assert result.exit_code == 1
    assert "Invalid scaldys-project.toml" in _out(result, caplog)
    assert "deployment_mode is required" in _out(result, caplog)


def test_a_valid_file_lets_the_command_run(solo):
    write_config(solo)
    with patch("scaldys_project.cli.commands.cmd_clean.WindowsBuilder") as builder:
        result = runner.invoke(app, ["clean", "all"])
    assert result.exit_code == 0, result.output
    builder.return_value.clean_all.assert_called_once()


def test_a_member_may_rely_on_the_root_file(tmp_workspace, monkeypatch):
    (tmp_workspace.lib / "scaldys-project.toml").unlink()
    (tmp_workspace.root / "scaldys-project.toml").write_text(
        '[app]\ndeployment_mode = "wheel_only"\n', encoding="utf-8"
    )
    monkeypatch.chdir(tmp_workspace.lib)
    with patch("scaldys_project.cli.commands.cmd_clean.WindowsBuilder"):
        result = runner.invoke(app, ["clean", "all"])
    assert result.exit_code == 0, result.output


def test_a_member_without_any_file_stops(tmp_workspace, monkeypatch, caplog):
    (tmp_workspace.lib / "scaldys-project.toml").unlink()
    (tmp_workspace.root / "scaldys-project.toml").unlink()
    monkeypatch.chdir(tmp_workspace.lib)
    result = runner.invoke(app, ["check"])
    assert result.exit_code == 1
    assert NOT_FOUND in _out(result, caplog)
    assert "workspace root" in _out(result, caplog)


def test_all_packages_stops_before_any_member_when_one_is_invalid(
    tmp_workspace, monkeypatch, caplog
):
    (tmp_workspace.app / "scaldys-project.toml").write_text("", encoding="utf-8")
    monkeypatch.chdir(tmp_workspace.root)
    with patch("scaldys_project.cli.commands.cmd_clean.WindowsBuilder") as builder:
        result = runner.invoke(app, ["clean", "all", "--all-packages"])
    assert result.exit_code == 1
    assert "deployment_mode is required" in _out(result, caplog)
    builder.assert_not_called()


def test_a_virtual_root_needs_its_file_but_no_deployment_mode(tmp_workspace, monkeypatch, caplog):
    monkeypatch.chdir(tmp_workspace.root)
    with patch("scaldys_project.cli.commands.cmd_ci.subprocess.run") as run:
        run.return_value = subprocess.CompletedProcess([], 0, "", "")
        assert runner.invoke(app, ["ci", "lint"]).exit_code == 0
        (tmp_workspace.root / "scaldys-project.toml").unlink()
        result = runner.invoke(app, ["ci", "lint"])
    assert result.exit_code == 1
    assert NOT_FOUND in _out(result, caplog)


def test_config_shows_the_settings_and_where_they_come_from(solo):
    write_config(solo, '[linux]\narchitectures = ["x86_64"]\n', mode="pyinstaller")
    result = runner.invoke(app, ["config"])
    assert result.exit_code == 0, result.output
    out = result.output
    for text in ("solo 1.0.0", "valid", "[app]", "[linux]", "[format]", "[ci]", "architectures"):
        assert text in out, text
    assert "pyinstaller" in out
    for source in (SOURCE_PROJECT, SOURCE_DEFAULT, SOURCE_APP):
        assert source in out


def test_config_without_the_file_explains(solo, caplog):
    result = runner.invoke(app, ["config"])
    assert result.exit_code == 1
    assert NOT_FOUND in _out(result, caplog)


def test_config_shows_a_missing_deployment_mode(solo, caplog):
    (solo / "scaldys-project.toml").write_text("[docs]\npublic_doc_dirs = []\n", encoding="utf-8")
    result = runner.invoke(app, ["config"])
    assert result.exit_code == 1
    assert "not set (required)" in _out(result, caplog)
    assert "deployment_mode is required" in _out(result, caplog)


def test_config_of_members_and_the_virtual_root(tmp_workspace, monkeypatch, caplog):
    monkeypatch.chdir(tmp_workspace.root)
    result = runner.invoke(app, ["config"])  # the root's own file
    assert result.exit_code == 0, result.output
    assert "virtual workspace root" in _out(result, caplog)
    assert "[cython]" not in _out(result, caplog)

    result = runner.invoke(app, ["config", "--all-packages"])
    assert result.exit_code == 0, result.output
    assert "wslib 0.1.0" in _out(result, caplog)
    assert "wsapp 0.2.0" in _out(result, caplog)
    assert SOURCE_ROOT in _out(result, caplog)  # [cython] source_root and [docs] of the root

    result = runner.invoke(app, ["config", "-p", "nope"])
    assert result.exit_code == 2


def test_config_new_writes_what_was_answered(solo, caplog):
    (solo / "src" / "solo" / "core").mkdir(parents=True)
    (solo / "src" / "solo" / "core" / "engine.py").write_text("", encoding="utf-8")
    (solo / "docs" / "manual" / "source").mkdir(parents=True)
    answers = answer_lines(
        "frozen",  # not a mode: asked again
        "pyinstaller",
        "solo-cli",  # executable name
        "",  # source root: src
        "solo.missing",  # no such module: asked again
        "solo.core.engine",
        "",  # documentation: the one found
        "x86_64",
        "README.md, notes",
        "y",
    )
    result = runner.invoke(app, ["config", "new"], input=answers)
    assert result.exit_code == 0, result.output
    assert "Invalid mode" in _out(result, caplog)
    assert "No module" in _out(result, caplog)
    assert "Found: manual" in _out(result, caplog)
    cfg = load_config(solo)
    assert cfg.app.deployment_mode == "pyinstaller"
    assert cfg.windows.deployment_mode == cfg.linux.deployment_mode == "pyinstaller"
    assert cfg.windows.exe_name == "solo-cli"
    assert cfg.cython.compiled_modules == ["solo.core.engine"]
    assert cfg.docs.public_doc_dirs == ["manual"]
    assert cfg.linux.architectures == ["x86_64"]
    assert cfg.format.markdown_targets == ["README.md", "notes"]
    # The commands work now.
    with patch("scaldys_project.cli.commands.cmd_clean.WindowsBuilder"):
        assert runner.invoke(app, ["clean", "all"]).exit_code == 0


def test_config_new_pyruntime_asks_for_an_offline_installer(solo):
    answers = answer_lines("pyruntime", "y", "", "", "", "", "", "", "y")
    result = runner.invoke(app, ["config", "new"], input=answers)
    assert result.exit_code == 0, result.output
    cfg = load_config(solo)
    assert cfg.app.deployment_mode == "pyruntime"
    assert cfg.app.bundle_pyruntime is True
    assert cfg.app.exe_name is None  # the project name: not written


def test_config_new_keeps_an_existing_file(solo, caplog):
    write_config(solo, mode="pyinstaller")
    result = runner.invoke(app, ["config", "new"])
    assert result.exit_code == 1
    assert "already exists" in _out(result, caplog)
    assert load_config(solo).app.deployment_mode == "pyinstaller"

    answers = answer_lines("wheel_only", "", "", "", "", "", "", "y")
    result = runner.invoke(app, ["config", "new", "--force"], input=answers)
    assert result.exit_code == 0, result.output
    assert load_config(solo).app.deployment_mode == "wheel_only"


def test_config_new_writes_nothing_when_declined(solo):
    answers = answer_lines("wheel_only", "", "", "", "", "", "", "n")
    result = runner.invoke(app, ["config", "new"], input=answers)
    assert result.exit_code == 0
    assert not (solo / "scaldys-project.toml").exists()


def test_config_new_needs_a_python_project(tmp_path, monkeypatch, caplog):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["config", "new"])
    assert result.exit_code == 1
    assert "No pyproject.toml" in _out(result, caplog)


def test_config_new_in_a_member_offers_the_root_mode(tmp_workspace, monkeypatch, caplog):
    (tmp_workspace.lib / "scaldys-project.toml").unlink()
    (tmp_workspace.root / "scaldys-project.toml").write_text(
        '[app]\ndeployment_mode = "pyruntime"\n', encoding="utf-8"
    )
    monkeypatch.chdir(tmp_workspace.lib)
    # Enter accepts the root's mode; no [format] question for a member.
    answers = answer_lines("", "n", "", "", "", "", "", "y")
    result = runner.invoke(app, ["config", "new"], input=answers)
    assert result.exit_code == 0, result.output
    assert "The workspace root sets pyruntime" in _out(result, caplog)
    data = tomllib.loads((tmp_workspace.lib / "scaldys-project.toml").read_text(encoding="utf-8"))
    assert data["app"]["deployment_mode"] == "pyruntime"
    assert "format" not in data


def test_config_new_at_a_virtual_root(tmp_workspace, monkeypatch):
    (tmp_workspace.root / "scaldys-project.toml").unlink()
    monkeypatch.chdir(tmp_workspace.root)
    answers = answer_lines("wheel_only", "aarch64", "", "y")
    result = runner.invoke(app, ["config", "new"], input=answers)
    assert result.exit_code == 0, result.output
    data = tomllib.loads((tmp_workspace.root / "scaldys-project.toml").read_text(encoding="utf-8"))
    assert data["app"] == {"deployment_mode": "wheel_only"}
    assert data["linux"]["architectures"] == ["aarch64"]
    assert "cython" not in data
    assert "docs" not in data


def _cli(cwd: Path, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "COLUMNS": "200"}
    return subprocess.run(
        [sys.executable, "-m", "scaldys_project", *args],
        cwd=cwd,
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )


def test_the_real_cli_stops_then_works_once_configured(tmp_path):
    project = _project(tmp_path / "demo", name="demo")
    result = _cli(project, "check")
    assert result.returncode == 1
    assert NOT_FOUND in result.stdout + result.stderr

    result = _cli(
        project, "config", "new", stdin=answer_lines("wheel_only", "", "", "", "", "", "", "y")
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (project / "scaldys-project.toml").is_file()

    result = _cli(project, "config")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "wheel_only" in result.stdout

    result = _cli(project, "check", "--help")
    assert result.returncode == 0


def test_the_guard_leaves_an_inconsistent_workspace_to_the_command(solo, caplog):
    with (
        patch("scaldys_project.cli.config_guard.find_workspace", side_effect=WorkspaceError("bad")),
        patch("scaldys_project.cli.commands.cmd_clean.WindowsBuilder"),
    ):
        result = runner.invoke(app, ["clean", "all"])
    assert NOT_FOUND not in _out(result, caplog)


def test_config_new_asks_again_for_an_unknown_architecture(solo, caplog):
    answers = answer_lines("wheel_only", "", "", "", "", "riscv64", "x86_64", "", "y")
    result = runner.invoke(app, ["config", "new"], input=answers)
    assert result.exit_code == 0, _out(result, caplog)
    assert "Choose among" in _out(result, caplog)
    assert load_config(solo).linux.architectures == ["x86_64"]


def test_a_malformed_root_file_offers_no_mode(tmp_workspace, monkeypatch, caplog):
    (tmp_workspace.lib / "scaldys-project.toml").unlink()
    (tmp_workspace.root / "scaldys-project.toml").write_text("[app\n", encoding="utf-8")
    monkeypatch.chdir(tmp_workspace.lib)
    answers = answer_lines("pyinstaller", "", "", "", "", "", "", "y")
    result = runner.invoke(app, ["config", "new"], input=answers)
    assert "The workspace root sets" not in _out(result, caplog)
    data = tomllib.loads((tmp_workspace.lib / "scaldys-project.toml").read_text(encoding="utf-8"))
    assert data["app"]["deployment_mode"] == "pyinstaller"


def test_config_names_a_project_with_a_malformed_pyproject(tmp_path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text("[project\n", encoding="utf-8")
    write_config(tmp_path)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["config"])
    assert result.exit_code == 0, result.output
    assert re.search(rf"Project\s+.*{re.escape(tmp_path.name)}", result.output)
    assert not is_virtual_root(tmp_path)
