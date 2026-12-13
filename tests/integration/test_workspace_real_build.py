"""Real ``uv build`` runs of workspace members, directly and through the CLI."""

import shutil
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from scaldys_project.cli.cli import app
from scaldys_project.platforms.windows import WindowsBuilder
from tests.helpers import PACKAGE_DATA_TOML, make_member, write_file

pytestmark = [pytest.mark.integration, pytest.mark.slow]


def _build_the_wheel(member: Path) -> Path:
    """
    Build the wheel of a workspace *member* alone, and return it.

    The member is made wheel_only, so that its build is the Cython staging and the
    wheel, without PyInstaller.
    """
    write_file(member / "scaldys-project.toml", '[app]\ndeployment_mode = "wheel_only"\n')
    WindowsBuilder(member).compiler.build()
    (wheel,) = (member / "dist").glob("*.whl")
    return wheel


@pytest.mark.slow
@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not on PATH")
def test_real_uv_build_of_workspace_members(tmp_workspace):
    """A real 'uv build' of both members works from the staged build/compiled tree."""
    (tmp_workspace.app / "LICENSE").write_text("MIT\n")
    pyproject = tmp_workspace.app / "pyproject.toml"
    pyproject.write_text(
        pyproject.read_text().replace(
            "dependencies = [", 'license-files = ["LICENSE"]\ndependencies = ['
        )
    )
    with patch("importlib.metadata.distribution"):
        wheels = WindowsBuilder(tmp_workspace.app).build_internal_deps()
        app_wheel = _build_the_wheel(tmp_workspace.app)

    assert [w.name for w in wheels] == ["wslib-0.1.0-py3-none-any.whl"]
    with zipfile.ZipFile(app_wheel) as zf:
        metadata = zf.read("wsapp-0.2.0.dist-info/METADATA").decode()
        names = zf.namelist()
    assert "Requires-Dist: wslib>=0.1" in metadata
    assert "wsapp-0.2.0.dist-info/licenses/LICENSE" in names


@pytest.mark.slow
@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not on PATH")
def test_real_uv_build_keeps_the_package_data(tmp_workspace):
    """A real 'uv build' from build/compiled ships the member's package data."""
    app = tmp_workspace.app
    pyproject = app / "pyproject.toml"
    pyproject.write_text(pyproject.read_text() + PACKAGE_DATA_TOML)
    src = app / "src" / "wsapp"
    for name in ("py.typed", "templates/report/report.typ", "templates/report/i18n/en.toml"):
        (src / name).parent.mkdir(parents=True, exist_ok=True)
        (src / name).write_text("x\n")
    (src / "golden" / "configs").mkdir(parents=True)
    (src / "golden" / "__init__.py").write_text("")
    (src / "golden" / "configs" / "a.json").write_text("{}\n")
    with patch("importlib.metadata.distribution"):
        wheel = _build_the_wheel(app)

    with zipfile.ZipFile(wheel) as zf:
        names = set(zf.namelist())
    assert {
        "wsapp/py.typed",
        "wsapp/templates/report/report.typ",
        "wsapp/templates/report/i18n/en.toml",
        "wsapp/golden/configs/a.json",
    } <= names


runner = CliRunner()


@pytest.mark.slow
@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not on PATH")
def test_cli_build_windows_all_packages_real(tmp_workspace, monkeypatch):
    """'build windows --all-packages' really builds every member's wheel in order."""
    root = tmp_workspace.root
    make_member(
        root,
        "wsplugin",
        version="0.5.0",
        mode="wheel_only",
        dependencies=["wslib>=0.1"],
        workspace_sources=["wslib"],
        extra_project='license-files = ["LICENSE"]\n',
    )
    (root / "packages" / "wsplugin" / "LICENSE").write_text("MIT\n")
    # The app is a library here too, so no PyInstaller / Inno Setup is needed.
    (tmp_workspace.app / "scaldys-project.toml").write_text(
        '[app]\ndeployment_mode = "wheel_only"\n[windows]\ndeployment_mode = "wheel_only"\n'
    )
    monkeypatch.chdir(root)
    result = runner.invoke(app, ["build", "windows", "--all-packages"])
    assert result.exit_code == 0, result.output

    plugin_wheel = root / "packages" / "wsplugin" / "dist" / "wsplugin-0.5.0-py3-none-any.whl"
    assert (tmp_workspace.lib / "dist" / "wslib-0.1.0-py3-none-any.whl").is_file()
    assert (tmp_workspace.app / "dist" / "wsapp-0.2.0-py3-none-any.whl").is_file()
    assert plugin_wheel.is_file()
    with zipfile.ZipFile(plugin_wheel) as zf:
        metadata = zf.read("wsplugin-0.5.0.dist-info/METADATA").decode()
        names = zf.namelist()
    assert "Requires-Dist: wslib>=0.1" in metadata
    assert "wsplugin-0.5.0.dist-info/licenses/LICENSE" in names
    # The staged pyproject has no workspace sources left.
    staged = (root / "packages" / "wsplugin" / "build" / "compiled" / "pyproject.toml").read_text()
    assert "workspace = true" not in staged
