"""Unit tests of ``scaldys_project.cli.utils``: target resolution and the per-target summary."""

from pathlib import Path
from unittest.mock import patch

import pytest
import typer

from scaldys_project.cli.utils import TargetError, resolve_targets, run_for_targets, workspace_root
from tests.helpers import make_member, write_config

pytestmark = pytest.mark.unit


def test_virtual_root_without_selection_lists_members(tmp_workspace, monkeypatch):
    """At a virtual root, no selection is an error that lists the members."""
    monkeypatch.chdir(tmp_workspace.root)
    with pytest.raises(TargetError, match="wsapp, wslib"):
        resolve_targets(None, False)


def test_all_packages_in_topological_order(tmp_workspace, monkeypatch):
    """--all-packages returns every member, libraries first."""
    monkeypatch.chdir(tmp_workspace.root)
    assert resolve_targets(None, True) == [tmp_workspace.lib, tmp_workspace.app]


def test_package_selection_is_reordered(tmp_workspace, monkeypatch):
    """--package values are validated and put in topological order."""
    monkeypatch.chdir(tmp_workspace.root)
    assert resolve_targets(["wsapp", "WSLib"], False) == [tmp_workspace.lib, tmp_workspace.app]


def test_unknown_package_is_an_error(tmp_workspace, monkeypatch):
    """An unknown --package name raises TargetError."""
    monkeypatch.chdir(tmp_workspace.root)
    with pytest.raises(TargetError, match="not a workspace member"):
        resolve_targets(["nope"], False)


def test_cwd_in_member_and_subfolder(tmp_workspace, monkeypatch):
    """Inside a member (or a subfolder of it), the member is the target."""
    monkeypatch.chdir(tmp_workspace.app)
    assert resolve_targets(None, False) == [tmp_workspace.app]
    monkeypatch.chdir(tmp_workspace.app / "src" / "wsapp")
    assert resolve_targets(None, False) == [tmp_workspace.app]
    # --package from a member still selects by name.
    assert resolve_targets(["wslib"], False) == [tmp_workspace.lib]


def test_no_workspace(tmp_path, monkeypatch):
    """Outside a workspace the project root is the target; --package is an error."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "1"\n')
    (tmp_path / "sub").mkdir()
    monkeypatch.chdir(tmp_path / "sub")
    assert resolve_targets(None, False) == [tmp_path]
    assert workspace_root() == tmp_path
    with pytest.raises(TargetError):
        resolve_targets(["x"], False)
    with pytest.raises(TargetError):
        resolve_targets(None, True)


def test_workspace_root_from_member(tmp_workspace, monkeypatch):
    """workspace_root() is the workspace root, also from inside a member."""
    monkeypatch.chdir(tmp_workspace.lib)
    assert workspace_root() == tmp_workspace.root


def test_excluded_project_is_standalone(tmp_workspace, monkeypatch):
    """A project excluded from the workspace resolves as a standalone project."""
    root = tmp_workspace.root
    skip = make_member(root, "skip-me", version="1.0", mode="wheel_only")
    (root / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["packages/*"]\nexclude = ["packages/skip*"]\n'
    )
    monkeypatch.chdir(skip)
    assert resolve_targets(None, False) == [skip]


def test_non_virtual_root_is_default_target(tmp_workspace, monkeypatch):
    """At a non-virtual root, the root project itself is the default target."""
    root = tmp_workspace.root
    (root / "pyproject.toml").write_text(
        '[project]\nname = "ws-root"\nversion = "1.0"\n\n'
        '[tool.uv.workspace]\nmembers = ["packages/*"]\n'
    )
    monkeypatch.chdir(root)
    assert resolve_targets(None, False) == [root]
    # The root has no internal dependencies and is discovered first.
    assert resolve_targets(None, True) == [root, tmp_workspace.lib, tmp_workspace.app]


def test_run_for_targets_single_target_has_summary_no_header(tmp_path):
    """One target: no header, but the summary table is still printed."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "solo"\nversion = "0.1.0"\n')
    write_config(tmp_path)
    calls = []
    with patch("scaldys_project.cli.utils.console.print") as printed:
        run_for_targets([tmp_path], calls.append, title="Build")
    assert calls == [tmp_path]
    assert len(printed.call_args_list) == 1  # the table only, no Rule header
    table = printed.call_args_list[0].args[0]
    cells = [list(col.cells) for col in table.columns]
    assert cells == [[tmp_path.name], ["0.1.0"], ["[green]ok[/green]"]]


def test_run_for_targets_summary_and_failure(tmp_path):
    """Several targets: stop at the failure, report 'not run', re-raise the error."""
    a, b, c = (tmp_path / n for n in ("alpha", "beta", "gamma"))
    a.mkdir()
    (a / "pyproject.toml").write_text('[project]\nname = "alpha"\nversion = "1.2.3"\n')
    calls = []

    def action(path: Path) -> None:
        calls.append(path)
        if path == b:
            raise SystemExit(1)

    with (
        patch("scaldys_project.cli.utils.console.print") as printed,
        pytest.raises(SystemExit),
    ):
        run_for_targets([a, b, c], action, title="Build")
    assert calls == [a, b]
    table = printed.call_args_list[-1].args[0]
    cells = [list(col.cells) for col in table.columns]
    assert cells[0] == ["alpha", "beta", "gamma"]
    assert cells[1] == ["1.2.3", "-", "-"]
    assert cells[2] == ["[green]ok[/green]", "[red]failed[/red]", "[dim]not run[/dim]"]


def test_the_summary_shows_no_version_it_cannot_read(tmp_path):
    """Version is '-' without pyproject.toml, with a dynamic version, or invalid TOML."""
    texts = {
        "none": None,
        "dynamic": '[project]\nname = "x"\ndynamic = ["version"]\n',
        "invalid": "not = [valid",
        "static": '[project]\nname = "x"\nversion = "2.0"\n',
    }
    targets = []
    for name, text in texts.items():
        path = tmp_path / name
        path.mkdir()
        if text is not None:
            (path / "pyproject.toml").write_text(text)
        targets.append(path)

    with patch("scaldys_project.cli.utils.console.print") as printed:
        run_for_targets(targets, lambda path: None, title="Build")

    table = printed.call_args_list[-1].args[0]
    cells = [list(col.cells) for col in table.columns]
    assert cells[0] == list(texts)
    assert cells[1] == ["-", "-", "-", "2.0"]


def test_run_for_targets_single_target_failure_still_summarises(tmp_path):
    """One failing target: the summary shows 'failed' and the error is re-raised."""

    def action(_: Path) -> None:
        raise RuntimeError("boom")

    with (
        patch("scaldys_project.cli.utils.console.print") as printed,
        pytest.raises(RuntimeError),
    ):
        run_for_targets([tmp_path], action, title="Build")
    table = printed.call_args_list[-1].args[0]
    assert [list(col.cells) for col in table.columns][2] == ["[red]failed[/red]"]


def test_run_for_targets_exit_zero_counts_as_success(tmp_path):
    """typer.Exit(0) from an action is a success, not a failure."""
    a, b = tmp_path / "a", tmp_path / "b"
    calls = []

    def action(path: Path) -> None:
        calls.append(path)
        raise typer.Exit(0)

    with patch("scaldys_project.cli.utils.console.print"):
        run_for_targets([a, b], action, title="Check")
    assert calls == [a, b]
