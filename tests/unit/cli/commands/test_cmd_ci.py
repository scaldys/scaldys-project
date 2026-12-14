"""Unit tests of ``scaldys_project.cli.commands.cmd_ci``: the commands its steps run."""

import logging
import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from scaldys_project.cli.commands import cmd_ci
from tests.helpers import completed_ok, logged_commands, write_config, write_file

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("info_logs")]


@pytest.mark.parametrize(
    ("command", "shown"),
    [
        (cmd_ci.ci_lint, "uv run ruff check ."),
        (cmd_ci.ci_format, "uv run ruff format --diff ."),
        (cmd_ci.ci_audit, "uv audit --locked --preview-features audit-command"),
    ],
    ids=["ci lint", "ci format", "ci audit"],
)
def test_ci_steps_show_their_commands(tmp_path, monkeypatch, caplog, command, shown):
    write_file(tmp_path / "pyproject.toml", '[project]\nname = "solo"\nversion = "1"\n')
    write_config(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(subprocess, "run", MagicMock(side_effect=completed_ok))
    command()
    assert logged_commands(caplog) == [f"Command: {shown}"]


@pytest.fixture
def docs_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A standalone project with a [format] config and two Markdown files, at the working directory."""
    write_file(tmp_path / "pyproject.toml", '[project]\nname = "solo"\nversion = "1"\n')
    write_file(tmp_path / "README.md", "# solo\n")
    write_file(tmp_path / "docs" / "site" / "index.md", "# site\n")
    write_config(tmp_path, '[format]\nmarkdown_targets = ["README.md", "docs/site"]\n')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_ci_markdown_checks_the_configured_files(docs_project, monkeypatch):
    run = MagicMock(side_effect=completed_ok)
    monkeypatch.setattr(subprocess, "run", run)

    cmd_ci.ci_markdown()

    run.assert_called_once()
    assert run.call_args.args[0] == [
        "uv",
        "run",
        "mdformat",
        "--check",
        "README.md",
        str(Path("docs/site/index.md")),
    ]


def test_ci_markdown_without_files_runs_nothing(docs_project, monkeypatch, caplog):
    write_config(docs_project, "[format]\nmarkdown_targets = []\n")
    run = MagicMock(side_effect=completed_ok)
    monkeypatch.setattr(subprocess, "run", run)

    cmd_ci.ci_markdown()

    run.assert_not_called()
    assert "No markdown files to check" in caplog.text


@pytest.mark.parametrize(
    ("workflow_targets", "warned"),
    [("README.md docs/site", False), ("README.md", True)],
    ids=["in sync", "drift"],
)
def test_ci_markdown_warns_when_the_ci_workflow_checks_other_files(
    docs_project, monkeypatch, caplog, workflow_targets, warned
):
    write_file(
        docs_project / ".github" / "workflows" / "ci.yml",
        f"jobs:\n  quality:\n    steps:\n      - run: uv run mdformat --check {workflow_targets}\n",
    )
    monkeypatch.setattr(subprocess, "run", MagicMock(side_effect=completed_ok))

    cmd_ci.ci_markdown()

    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert bool(warnings) is warned
    assert all("differ from configured targets" in w for w in warnings)


def test_ci_all_leaves_the_audit_out_and_says_so(docs_project, monkeypatch, caplog):
    run = MagicMock(side_effect=completed_ok)
    monkeypatch.setattr(subprocess, "run", run)

    cmd_ci.ci_all()

    assert all(c.args[0][:2] != ["uv", "audit"] for c in run.call_args_list)
    assert cmd_ci.AUDIT_NOTE in caplog.text
