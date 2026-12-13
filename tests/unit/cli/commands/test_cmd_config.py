"""Unit tests of ``scaldys_project.cli.commands.cmd_config``: the effective settings."""

import pytest

from scaldys_project.cli.commands import cmd_config
from scaldys_project.common.config import (
    SOURCE_APP,
    SOURCE_DEFAULT,
    SOURCE_PROJECT,
    SOURCE_ROOT,
    read_config_data,
)

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("info_logs")]


def test_effective_settings_cover_every_key(tmp_workspace):
    raw = read_config_data(tmp_workspace.app, tmp_workspace.root)
    rows = {(s, k): (v, src) for s, k, v, src in cmd_config.effective_settings(raw)}
    assert rows[("app", "deployment_mode")] == ("pyinstaller", SOURCE_PROJECT)
    assert rows[("windows", "deployment_mode")] == ("pyinstaller", SOURCE_APP)
    assert rows[("cython", "source_root")] == ("src", SOURCE_ROOT)
    assert rows[("format", "markdown_targets")] == (["README.md"], SOURCE_ROOT)
    assert rows[("linux", "manylinux")] == ("2_28", SOURCE_DEFAULT)
    assert rows[("windows", "console")] == (True, SOURCE_DEFAULT)
    assert ("linux", "console") not in rows  # Linux has no console setting
    assert rows[("ci", "typecheck_platforms")] == (None, SOURCE_DEFAULT)
    assert len(rows) == 22


def test_effective_settings_console_from_app(tmp_workspace):
    config = tmp_workspace.app / "scaldys-project.toml"
    config.write_text(config.read_text().replace("[app]\n", "[app]\nconsole = false\n", 1))
    raw = read_config_data(tmp_workspace.app, tmp_workspace.root)
    rows = {(s, k): (v, src) for s, k, v, src in cmd_config.effective_settings(raw)}
    assert rows[("app", "console")] == (False, SOURCE_PROJECT)
    assert rows[("windows", "console")] == (False, SOURCE_APP)
