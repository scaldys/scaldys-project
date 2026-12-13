"""Linux builds in a manylinux container: the docker command, and one real build."""

import platform
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

from scaldys_project.platforms import container
from scaldys_project.platforms.container import ContainerError, docker_command, image
from scaldys_project.platforms.linux import normalize_arch
from tests.helpers import make_member


def _write(path: Path, text: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def _standalone(root: Path) -> Path:
    _write(root / "pyproject.toml", '[project]\nname = "demo-app"\nversion = "1.0.0"\n')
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
    _write(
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


# --- a real container build --------------------------------------------------------


def _docker_runs() -> bool:
    try:
        container.check_docker()
    except ContainerError:
        return False
    return True


SCALDYS_PROJECT = Path(__file__).resolve().parents[1]


@pytest.mark.docker
@pytest.mark.skipif(not _docker_runs(), reason="needs a running Docker engine")
def test_a_frozen_sample_built_in_a_container(tmp_path):
    # This checkout of scaldys-project next to the sample, as its path source.
    copy = tmp_path / "scaldys-project"
    copy.mkdir()
    for name in ("pyproject.toml", "README.md", "LICENSE"):
        if (SCALDYS_PROJECT / name).exists():
            shutil.copy(SCALDYS_PROJECT / name, copy / name)
    shutil.copytree(
        SCALDYS_PROJECT / "src", copy / "src", ignore=shutil.ignore_patterns("__pycache__")
    )

    app = tmp_path / "demo-app"
    _write(
        app / "pyproject.toml",
        "[project]\n"
        'name = "demo-app"\n'
        'version = "1.0.0"\n'
        'requires-python = ">=3.13"\n'
        "dependencies = []\n"
        "[dependency-groups]\n"
        'dev = ["scaldys-project[windows]"]\n'
        "[tool.uv.sources]\n"
        'scaldys-project = { path = "../scaldys-project" }\n'
        "[build-system]\n"
        'requires = ["setuptools"]\n'
        'build-backend = "setuptools.build_meta"\n',
    )
    _write(app / ".python-version", "3.13\n")
    _write(app / "src" / "demo_app" / "__init__.py")
    _write(app / "src" / "demo_app" / "__main__.py", "import sys\nprint('frozen', *sys.argv[1:])\n")
    _write(app / "tests" / "test_x.py", "def test_x():\n    pass\n")
    _write(
        app / "scaldys-project.toml", '[app]\ndeployment_mode = "pyinstaller"\nexe_name = "demo"\n'
    )

    # The host's own architecture: a CI runner has no QEMU for the other one.
    arch = normalize_arch(platform.machine())
    container.build_in_container(app, arch)

    archive = app / "artifacts" / f"linux-{arch}" / f"demo-app-1.0.0-linux-{arch}.tar.gz"
    with tarfile.open(archive) as tar:
        names = tar.getnames()
    assert "demo-app-1.0.0/bin/demo" in names
    assert "demo-app-1.0.0/install.sh" in names

    # Install and run it in a plain container.
    result = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--volume",
            f"{archive.parent}:/a:ro",
            image(arch),
            "sh",
            "-c",
            "cd /tmp && tar xzf /a/" + archive.name + " && demo-app-1.0.0/install.sh --user"
            " && $HOME/.local/bin/demo ok",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "frozen ok"
