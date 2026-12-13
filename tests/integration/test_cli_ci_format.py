"""The ``ci`` and ``format`` commands, in a standalone project and a workspace."""

import logging
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from scaldys_project.cli.cli import app
from scaldys_project.cli.commands.cmd_ci import ci_app
from scaldys_project.cli.commands.cmd_format import format_app
from tests.helpers import completed_ok, write_config

pytestmark = pytest.mark.integration


runner = CliRunner()


def test_ci_markdown_no_files():
    """ci markdown exits cleanly when no markdown files match."""
    with (
        patch("scaldys_project.cli.commands.cmd_ci.get_markdown_target_files", return_value=[]),
        patch("scaldys_project.cli.commands.cmd_ci.subprocess.run") as mock_run,
    ):
        result = runner.invoke(ci_app, ["markdown"])
        assert result.exit_code == 0
        mock_run.assert_not_called()


def test_ci_markdown_with_files():
    """ci markdown calls mdformat --check on target files."""
    targets = [Path("README.md"), Path("docs/site/index.md")]
    with (
        patch(
            "scaldys_project.cli.commands.cmd_ci.get_markdown_target_files", return_value=targets
        ),
        patch("scaldys_project.cli.commands.cmd_ci.subprocess.run") as mock_run,
    ):
        mock_run.side_effect = completed_ok
        result = runner.invoke(ci_app, ["markdown"])
        assert result.exit_code == 0
        mock_run.assert_called_once()
        assert mock_run.call_args.args[0] == [
            "uv",
            "run",
            "mdformat",
            "--check",
            "README.md",
            str(Path("docs/site/index.md")),
        ]


def test_format_markdown_no_files():
    """format markdown exits cleanly when no markdown files match."""
    with (
        patch("scaldys_project.cli.commands.cmd_format.get_markdown_target_files", return_value=[]),
        patch("scaldys_project.cli.commands.cmd_format.subprocess.run") as mock_run,
    ):
        result = runner.invoke(format_app, ["markdown"])
        assert result.exit_code == 0
        mock_run.assert_not_called()


def test_format_markdown_with_files():
    """format markdown calls mdformat on target files."""
    targets = [Path("README.md"), Path("docs/site/index.md")]
    with (
        patch(
            "scaldys_project.cli.commands.cmd_format.get_markdown_target_files",
            return_value=targets,
        ),
        patch("scaldys_project.cli.commands.cmd_format.subprocess.run") as mock_run,
    ):
        mock_run.side_effect = completed_ok
        result = runner.invoke(format_app, ["markdown"])
        assert result.exit_code == 0
        mock_run.assert_called_once()
        assert mock_run.call_args.args[0] == [
            "uv",
            "run",
            "mdformat",
            "README.md",
            str(Path("docs/site/index.md")),
        ]


def test_ci_markdown_logs_drift_warning(caplog):
    """ci markdown logs a warning when CI workflow drift is detected."""
    with (
        patch(
            "scaldys_project.cli.commands.cmd_ci.check_ci_markdown_drift",
            return_value="Workflow drift warning",
        ),
        patch(
            "scaldys_project.cli.commands.cmd_ci.get_markdown_target_files",
            return_value=[Path("README.md")],
        ),
        patch("scaldys_project.cli.commands.cmd_ci.subprocess.run", side_effect=completed_ok),
        caplog.at_level(logging.WARNING),
    ):
        result = runner.invoke(ci_app, ["markdown"])
        assert result.exit_code == 0
        assert any("Workflow drift warning" in r.message for r in caplog.records)


def _ok_process(run):
    run.return_value.returncode = 0
    run.return_value.stdout = ""
    run.return_value.stderr = ""


def test_format_python_runs_at_workspace_root(tmp_workspace, monkeypatch):
    """format python started inside a member runs ruff at the workspace root."""
    monkeypatch.chdir(tmp_workspace.app / "src")
    with patch("scaldys_project.cli.commands.cmd_format.subprocess.run") as run:
        _ok_process(run)
        result = runner.invoke(app, ["format", "python"])
    assert result.exit_code == 0, result.output
    assert run.call_args.kwargs["cwd"] == tmp_workspace.root


def test_ci_lint_runs_at_project_root_outside_workspace(tmp_path, monkeypatch):
    """Outside a workspace, ci runs at the project root, also from a subfolder."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "solo"\nversion = "1"\n')
    write_config(tmp_path)
    (tmp_path / "src").mkdir()
    monkeypatch.chdir(tmp_path / "src")
    with patch("scaldys_project.cli.commands.cmd_ci.subprocess.run") as run:
        _ok_process(run)
        assert runner.invoke(app, ["ci", "lint"]).exit_code == 0
        assert runner.invoke(app, ["ci", "doclint"]).exit_code == 0
        assert runner.invoke(app, ["ci", "typecheck"]).exit_code == 0
    cmds = [c.args[0] for c in run.call_args_list]
    assert cmds == [
        ["uv", "run", "ruff", "check", "."],
        ["uv", "run", "sphinx-lint", "docs/"],
        ["uv", "sync"],
        ["uv", "run", "pyright", "./src", "./tests"],
    ]
    assert {c.kwargs["cwd"] for c in run.call_args_list} == {tmp_path}


def test_ci_markdown_from_member_uses_root_config_and_workflow(tmp_workspace, monkeypatch, caplog):
    """ci markdown in a member reads the root [format] and the root ci.yml (drift check)."""
    root = tmp_workspace.root
    (root / "README.md").write_text("# ws\n")
    wf = root / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "ci.yml").write_text("steps:\n  - run: uv run mdformat --check README.md docs\n")
    monkeypatch.chdir(tmp_workspace.lib)
    with (
        patch("scaldys_project.cli.commands.cmd_ci.subprocess.run") as run,
        caplog.at_level(logging.WARNING),
    ):
        _ok_process(run)
        result = runner.invoke(app, ["ci", "markdown"])
    assert result.exit_code == 0, result.output
    assert run.call_args.args[0] == ["uv", "run", "mdformat", "--check", "README.md"]
    assert run.call_args.kwargs["cwd"] == root
    assert any("differ from configured targets" in r.message for r in caplog.records)


def test_ci_doclint_without_docs_in_workspace(tmp_workspace, monkeypatch):
    """ci doclint in a workspace without any docs/ folder does nothing and succeeds."""
    monkeypatch.chdir(tmp_workspace.root)
    with patch("scaldys_project.cli.commands.cmd_ci.subprocess.run") as run:
        result = runner.invoke(app, ["ci", "doclint"])
    assert result.exit_code == 0, result.output
    run.assert_not_called()


def test_ci_typecheck_in_workspace(tmp_workspace, monkeypatch):
    """ci typecheck syncs all packages and lets the root [tool.pyright] pick the paths."""
    root_pyproject = tmp_workspace.root / "pyproject.toml"
    root_pyproject.write_text(
        root_pyproject.read_text() + '\n[tool.pyright]\ninclude = ["packages"]\n'
    )
    monkeypatch.chdir(tmp_workspace.lib)
    with patch("scaldys_project.cli.commands.cmd_ci.subprocess.run") as run:
        run.return_value.returncode = 0
        run.return_value.stdout = ""
        run.return_value.stderr = ""
        result = runner.invoke(app, ["ci", "typecheck"])
    assert result.exit_code == 0, result.output
    cmds = [c.args[0] for c in run.call_args_list]
    assert cmds == [["uv", "sync", "--all-packages"], ["uv", "run", "pyright"]]
    assert {c.kwargs["cwd"] for c in run.call_args_list} == {tmp_workspace.root}


def test_ci_doclint_lints_every_member_docs(tmp_workspace, monkeypatch):
    """ci doclint passes the root and every member docs/ folder to sphinx-lint."""
    (tmp_workspace.root / "docs").mkdir()
    (tmp_workspace.app / "docs").mkdir()
    monkeypatch.chdir(tmp_workspace.root)
    with patch("scaldys_project.cli.commands.cmd_ci.subprocess.run") as run:
        run.return_value.returncode = 0
        run.return_value.stdout = ""
        run.return_value.stderr = ""
        result = runner.invoke(app, ["ci", "doclint"])
    assert result.exit_code == 0, result.output
    assert run.call_args.args[0] == ["uv", "run", "sphinx-lint", "docs/", "packages/wsapp/docs/"]


def test_ci_typecheck_without_root_pyright_config(tmp_workspace, monkeypatch):
    """Without a root [tool.pyright], every member's source root and tests/ are checked."""
    monkeypatch.chdir(tmp_workspace.root)
    with patch("scaldys_project.cli.commands.cmd_ci.subprocess.run") as run:
        run.return_value.returncode = 0
        run.return_value.stdout = ""
        run.return_value.stderr = ""
        result = runner.invoke(app, ["ci", "typecheck"])
    assert result.exit_code == 0, result.output
    assert run.call_args.args[0] == [
        "uv",
        "run",
        "pyright",
        "packages/wsapp/src",
        "packages/wsapp/tests",
        "packages/wslib/src",
        "packages/wslib/tests",
    ]


def _typecheck(tmp_workspace, monkeypatch, host: str, returncodes=None):
    """Run 'ci typecheck' at the root as if on *host*; return (result, pyright commands)."""
    monkeypatch.chdir(tmp_workspace.root)
    codes = iter(returncodes or [])
    with (
        patch("scaldys_project.cli.commands.cmd_ci.host_platform", return_value=host),
        patch("scaldys_project.cli.commands.cmd_ci.subprocess.run") as run,
    ):

        def process(cmd, **_kwargs):
            done = MagicMock(stdout="", stderr="")
            done.returncode = next(codes, 0) if "pyright" in cmd else 0
            return done

        run.side_effect = process
        result = runner.invoke(app, ["ci", "typecheck"])
    pyright = [c.args[0][3:] for c in run.call_args_list if "pyright" in c.args[0]]
    return result, pyright


_PATHS = [
    "packages/wsapp/src",
    "packages/wsapp/tests",
    "packages/wslib/src",
    "packages/wslib/tests",
]


def test_ci_typecheck_checks_every_declared_platform(tmp_workspace, monkeypatch, caplog):
    """A member's [windows] and [linux] sections: pyright for this computer, then Linux."""
    caplog.set_level(logging.INFO)
    config = tmp_workspace.app / "scaldys-project.toml"
    config.write_text(config.read_text() + "\n[windows]\n\n[linux]\n", encoding="utf-8")
    result, pyright = _typecheck(tmp_workspace, monkeypatch, host="windows")
    assert result.exit_code == 0, result.output
    assert pyright == [_PATHS, ["--pythonplatform", "Linux", *_PATHS]]
    assert "Platform: windows" in caplog.text
    assert "Platform: linux" in caplog.text


def test_ci_typecheck_on_linux_checks_windows(tmp_workspace, monkeypatch):
    """The other way round: on Linux, the Windows run gets --pythonplatform Windows."""
    root_config = tmp_workspace.root / "scaldys-project.toml"
    root_config.write_text(root_config.read_text() + "\n[windows]\n", encoding="utf-8")
    result, pyright = _typecheck(tmp_workspace, monkeypatch, host="linux")
    assert result.exit_code == 0, result.output
    assert pyright == [_PATHS, ["--pythonplatform", "Windows", *_PATHS]]


def test_ci_typecheck_platforms_from_the_root_ci(tmp_workspace, monkeypatch):
    """[ci] typecheck_platforms of the root replaces the declared platforms, macOS included."""
    root_config = tmp_workspace.root / "scaldys-project.toml"
    root_config.write_text(
        root_config.read_text() + '\n[ci]\ntypecheck_platforms = ["windows", "linux", "macos"]\n',
        encoding="utf-8",
    )
    result, pyright = _typecheck(tmp_workspace, monkeypatch, host="windows")
    assert result.exit_code == 0, result.output
    assert pyright == [
        _PATHS,
        ["--pythonplatform", "Linux", *_PATHS],
        ["--pythonplatform", "Darwin", *_PATHS],
    ]


def test_ci_typecheck_runs_every_platform_and_names_the_failed_ones(
    tmp_workspace, monkeypatch, caplog
):
    """A failing platform does not stop the others; the step fails and names it."""
    caplog.set_level(logging.INFO)
    root_config = tmp_workspace.root / "scaldys-project.toml"
    root_config.write_text(
        root_config.read_text() + '\n[ci]\ntypecheck_platforms = ["windows", "linux", "macos"]\n',
        encoding="utf-8",
    )
    result, pyright = _typecheck(tmp_workspace, monkeypatch, host="windows", returncodes=[0, 1, 0])
    assert result.exit_code == 1
    assert len(pyright) == 3
    assert "Type check failed for: linux" in caplog.text


def test_ci_typecheck_without_a_root_file(tmp_workspace, monkeypatch):
    """A workspace root without scaldys-project.toml: no [ci], the declared platforms apply."""
    (tmp_workspace.root / "scaldys-project.toml").unlink()
    config = tmp_workspace.app / "scaldys-project.toml"
    config.write_text(config.read_text() + "\n[linux]\n", encoding="utf-8")
    monkeypatch.chdir(tmp_workspace.app)
    with (
        patch("scaldys_project.cli.commands.cmd_ci.host_platform", return_value="windows"),
        patch("scaldys_project.cli.commands.cmd_ci.subprocess.run") as run,
    ):
        run.return_value.returncode = 0
        run.return_value.stdout = ""
        run.return_value.stderr = ""
        result = runner.invoke(app, ["ci", "typecheck"])
    assert result.exit_code == 0, result.output
    pyright = [c.args[0][3:] for c in run.call_args_list if "pyright" in c.args[0]]
    assert [args[:2] for args in pyright] == [
        ["packages/wsapp/src", "packages/wsapp/tests"],
        ["--pythonplatform", "Linux"],
    ]
