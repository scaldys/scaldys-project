"""Unit tests of ``scaldys_project.cli.commands.cmd_clean``: what each clean removes."""

from unittest.mock import MagicMock

import pytest

from scaldys_project.cli.commands import cmd_clean

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("command", "method"),
    [
        (cmd_clean.clean_all, "clean_all"),
        (cmd_clean.clean_docs, "clean_docs"),
        (cmd_clean.clean_windows, "clean_windows"),
    ],
    ids=["all", "docs", "windows"],
)
def test_clean_runs_the_matching_clean_of_the_project(demo_app, monkeypatch, command, method):
    builder = MagicMock()
    monkeypatch.setattr(cmd_clean, "WindowsBuilder", builder)

    command(verbose=True, packages=None, all_packages=False)

    builder.assert_called_once_with(demo_app, verbose=True)
    assert [c[0] for c in builder.return_value.method_calls] == [method]


@pytest.mark.parametrize(
    ("arch", "cleaned"),
    [(None, ["x86_64", "aarch64"]), ("aarch64", ["aarch64"])],
    ids=["every configured architecture", "--arch"],
)
def test_clean_linux_cleans_the_architectures(demo_app, monkeypatch, arch, cleaned):
    builder = MagicMock()
    monkeypatch.setattr(cmd_clean, "LinuxBuilder", builder)

    cmd_clean.clean_linux(arch=arch, verbose=False, packages=None, all_packages=False)

    assert [c.kwargs["arch"] for c in builder.call_args_list] == cleaned
    assert builder.return_value.clean_linux.call_count == len(cleaned)
