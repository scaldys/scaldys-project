"""A real Linux build in a manylinux container (needs a running Docker engine)."""

import platform
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

from scaldys_project.platforms import container
from scaldys_project.platforms.container import ContainerError, image
from scaldys_project.platforms.linux import normalize_arch
from tests.helpers import write_file

pytestmark = [pytest.mark.integration, pytest.mark.slow, pytest.mark.docker]


@pytest.fixture
def docker_engine() -> None:
    """Skip the test unless a Docker engine runs Linux containers (checked when it runs)."""
    try:
        container.check_docker()
    except ContainerError as exc:
        pytest.skip(f"needs a running Docker engine: {exc}")


SCALDYS_PROJECT = Path(__file__).resolve().parents[2]


@pytest.mark.usefixtures("docker_engine")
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
    write_file(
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
    write_file(app / ".python-version", "3.13\n")
    write_file(app / "src" / "demo_app" / "__init__.py")
    write_file(
        app / "src" / "demo_app" / "__main__.py", "import sys\nprint('frozen', *sys.argv[1:])\n"
    )
    write_file(app / "tests" / "test_x.py", "def test_x():\n    pass\n")
    write_file(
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
