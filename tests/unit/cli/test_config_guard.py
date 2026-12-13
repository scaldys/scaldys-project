"""Unit tests of ``scaldys_project.cli.config_guard``: which commands need the config file."""

from unittest.mock import MagicMock

import pytest
import typer

from scaldys_project.cli.cli import app
from scaldys_project.cli.config_guard import config_targets, needs_config

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("info_logs")]


def test_needs_config():
    group = typer.main.get_command(app)
    ctx = MagicMock()
    assert needs_config(group, ctx, ["check"])
    assert needs_config(group, ctx, ["build", "windows", "-v"])
    assert not needs_config(group, ctx, ["build", "windows", "--help"])
    assert not needs_config(group, ctx, ["build"])  # the help of the group
    assert not needs_config(group, ctx, ["init", "--local", "x"])
    assert not needs_config(group, ctx, ["config"])
    assert not needs_config(group, ctx, ["config", "new"])
    assert not needs_config(group, ctx, [])


@pytest.mark.parametrize(
    "selection",
    [
        ["-p", "wsapp", "--package", "wslib"],
        ["--package=wsapp", "-pwslib"],
    ],
    ids=["separate values", "attached values"],
)
def test_config_targets_reads_the_package_options(tmp_workspace, monkeypatch, selection):
    """Every spelling of --package selects the member, libraries first."""
    monkeypatch.chdir(tmp_workspace.root)
    targets = config_targets(["build", "all", *selection])
    assert targets == [tmp_workspace.lib, tmp_workspace.app]


def test_config_targets_reads_all_packages(tmp_workspace, monkeypatch):
    monkeypatch.chdir(tmp_workspace.root)
    assert config_targets(["clean", "all", "--all-packages"]) == [
        tmp_workspace.lib,
        tmp_workspace.app,
    ]


def test_config_targets_without_a_selection_is_the_project_here(tmp_workspace, monkeypatch):
    monkeypatch.chdir(tmp_workspace.lib / "src")
    assert config_targets(["check"]) == [tmp_workspace.lib]
