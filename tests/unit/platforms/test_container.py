"""Unit tests of ``scaldys_project.platforms.container``: the docker command and its checks."""

import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from scaldys_project.common.utils import format_command
from scaldys_project.platforms import container
from scaldys_project.platforms.container import ContainerError, docker_command, image
from tests.helpers import completed_ok, logged_commands, make_member, write_file

pytestmark = pytest.mark.unit


def _standalone(root: Path) -> Path:
    write_file(root / "pyproject.toml", '[project]\nname = "demo-app"\nversion = "1.0.0"\n')
    return root


def test_image():
    assert image("x86_64") == "quay.io/pypa/manylinux_2_28_x86_64"
    assert image("arm64", "2_34") == "quay.io/pypa/manylinux_2_34_aarch64"


def test_the_command_of_a_standalone_project(tmp_path):
    project = _standalone(tmp_path / "demo-app")
    cmd = docker_command(project, "x86_64")
    assert cmd[:5] == ["docker", "run", "--rm", "--platform", "linux/amd64"]
    assert f"{tmp_path.resolve()}:/src" in cmd
    assert "scaldys-project-uv-x86_64:/root/.cache/uv" in cmd
    assert cmd[cmd.index("--workdir") + 1] == "/src/demo-app"
    assert "UV_PROJECT_ENVIRONMENT=/opt/scaldys-venv" in cmd
    assert "UV_PYTHON_PREFERENCE=only-managed" in cmd
    assert cmd[-4:-1] == ["quay.io/pypa/manylinux_2_28_x86_64", "sh", "-c"]
    script = cmd[-1]
    assert "uv sync &&" in script
    assert script.endswith("scaldys-project build linux --native --arch x86_64")


def test_the_command_of_a_workspace_member_under_qemu(tmp_path):
    root = tmp_path / "ws"
    write_file(
        root / "pyproject.toml",
        '[project]\nname = "ws"\nversion = "1.0.0"\n'
        '[tool.uv.workspace]\nmembers = ["packages/*"]\n',
    )
    app = make_member(root, "demo-app", version="1.0.0", mode="pyinstaller", main=True)
    cmd = docker_command(app, "aarch64", manylinux="2_34", verbose=True)
    assert cmd[cmd.index("--platform") + 1] == "linux/arm64"
    assert f"{tmp_path.resolve()}:/src" in cmd  # the parent of the workspace root
    assert cmd[cmd.index("--workdir") + 1] == "/src/ws/packages/demo-app"
    assert "quay.io/pypa/manylinux_2_34_aarch64" in cmd
    assert "uv sync --all-packages" in cmd[-1]
    assert cmd[-1].endswith("--arch aarch64 --verbose")


def test_an_unknown_architecture(tmp_path):
    with pytest.raises(ContainerError, match="riscv64"):
        docker_command(_standalone(tmp_path / "a"), "riscv64")


def test_docker_missing(monkeypatch):
    monkeypatch.setattr(container.shutil, "which", lambda name: None)
    with pytest.raises(ContainerError, match="not in PATH"):
        container.check_docker()


def test_docker_not_running(monkeypatch):
    monkeypatch.setattr(container.shutil, "which", lambda name: "docker")
    monkeypatch.setattr(
        container.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "cannot connect"),
    )
    with pytest.raises(ContainerError, match="not running"):
        container.check_docker()


def test_docker_with_windows_containers(monkeypatch):
    monkeypatch.setattr(container.shutil, "which", lambda name: "docker")
    monkeypatch.setattr(
        container.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a, 0, "windows\n", ""),
    )
    with pytest.raises(ContainerError, match="Linux containers"):
        container.check_docker()


def test_a_failed_container_build(tmp_path, monkeypatch):
    monkeypatch.setattr(container, "check_docker", lambda: "docker")
    monkeypatch.setattr(
        container.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 3)
    )
    with pytest.raises(ContainerError, match="exit code 3"):
        container.build_in_container(_standalone(tmp_path / "a"), "x86_64")


@pytest.mark.usefixtures("info_logs")
def test_container_build_shows_the_docker_command(tmp_path, monkeypatch, caplog):
    project = write_file(
        tmp_path / "demo-app" / "pyproject.toml",
        '[project]\nname = "demo-app"\nversion = "1.0.0"\n',
    ).parent
    run = MagicMock(side_effect=completed_ok)
    monkeypatch.setattr(container, "check_docker", lambda: "docker")
    monkeypatch.setattr(container.subprocess, "run", run)
    container.build_in_container(project, "x86_64")
    cmd = run.call_args.args[0]
    assert cmd[:2] == ["docker", "run"]
    assert logged_commands(caplog) == [f"Command: {format_command(cmd)}"]
