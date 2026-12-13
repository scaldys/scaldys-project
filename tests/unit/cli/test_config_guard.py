"""Unit tests of ``scaldys_project.cli.config_guard``: which commands need the config file."""

from unittest.mock import MagicMock

import pytest
import typer

from scaldys_project.cli.cli import app
from scaldys_project.cli.config_guard import _selection, needs_config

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


def test_selection_reads_the_package_options():
    assert _selection(["build", "all", "-p", "a", "--package", "b", "--package=c", "-pd"]) == (
        ["a", "b", "c", "d"],
        False,
    )
    assert _selection(["clean", "all", "--all-packages"]) == ([], True)
