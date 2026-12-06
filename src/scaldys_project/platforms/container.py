"""
Linux builds in a manylinux container, from Windows, macOS or another architecture.

PyInstaller does not cross-compile, and a portable Linux wheel is built against an
old glibc. ``build linux --container`` therefore runs the native Linux build inside
``quay.io/pypa/manylinux_<baseline>_<arch>`` (Docker):

- the **parent** of the workspace (or project) root is mounted at ``/src``, so that
  a ``path`` source next to the project (``../scaldys-project``) resolves inside
  the container as on the host;
- uv is installed in the container (``pipx``, which the manylinux images have),
  its cache and its Pythons are kept in a Docker volume per architecture
  (``scaldys-project-uv-<arch>``), so a second build downloads nothing;
- the environment is created in the container (``UV_PROJECT_ENVIRONMENT``), never
  in the project's ``.venv`` of the host, with ``uv sync`` and the project's lock,
  and with a Python managed by uv (``UV_PYTHON_PREFERENCE=only-managed``): the
  Pythons of the image have no shared ``libpython``, which PyInstaller needs;
- ``scaldys-project build linux --native --arch <arch>`` runs in the project's
  directory, with the project's own scaldys-project (a dev dependency).

The other architecture runs under QEMU emulation (``--platform linux/arm64`` on an
x86_64 host): Docker Desktop has it; on Linux it is installed once with
``docker run --privileged --rm tonistiigi/binfmt --install arm64``. Emulated builds
are several times slower.

The artifacts are written into the mounted project as by a native build:
``artifacts/linux-<arch>/`` and ``dist/``.
"""

import logging
import shutil
import subprocess
from pathlib import Path

from scaldys_project.common.utils import log_command
from scaldys_project.common.workspace import find_workspace
from scaldys_project.platforms.linux import normalize_arch

logger = logging.getLogger(__name__)

#: Docker's platform name of each Linux architecture.
DOCKER_PLATFORMS = {"x86_64": "linux/amd64", "aarch64": "linux/arm64"}

#: Where the parent of the project root is mounted in the container.
MOUNT = "/src"


class ContainerError(RuntimeError):
    """Docker is missing or not running, or the container build failed."""


def image(arch: str, manylinux: str = "2_28") -> str:
    """
    Return the manylinux image of an architecture.

    Parameters
    ----------
    arch : str
        ``x86_64`` or ``aarch64``.
    manylinux : str, default "2_28"
        The glibc baseline (``[linux] manylinux``).
    """
    return f"quay.io/pypa/manylinux_{manylinux}_{normalize_arch(arch)}"


def inner_script(arch: str, workspace: bool, verbose: bool = False) -> str:
    """
    Return the shell script run in the container.

    Parameters
    ----------
    arch : str
        The architecture built for.
    workspace : bool
        The project is a member of a uv workspace (``uv sync --all-packages``).
    verbose : bool, default False
        Pass ``--verbose`` to the build.
    """
    sync = "uv sync --all-packages" if workspace else "uv sync"
    build = f"uv run --no-sync scaldys-project build linux --native --arch {arch}"
    if verbose:
        build += " --verbose"
    steps = [
        "set -e",
        "export PATH=/usr/local/bin:$PATH PIPX_BIN_DIR=/usr/local/bin",
        "(command -v uv >/dev/null || pipx install --quiet uv)",
        sync,
        build,
    ]
    return " && ".join(steps)


def docker_command(
    project_path: Path,
    arch: str,
    manylinux: str = "2_28",
    verbose: bool = False,
) -> list[str]:
    """
    Return the ``docker run`` command that builds a project for Linux.

    Parameters
    ----------
    project_path : Path
        The project (or workspace member) to build.
    arch : str
        ``x86_64`` or ``aarch64``.
    manylinux : str, default "2_28"
        The glibc baseline of the image.
    verbose : bool, default False
        Pass ``--verbose`` to the build in the container.

    Returns
    -------
    list of str
        The command, ready for ``subprocess.run``.
    """
    arch = normalize_arch(arch)
    if arch not in DOCKER_PLATFORMS:
        raise ContainerError(f"No container build for the architecture {arch!r}.")
    project_path = project_path.resolve()
    ws = find_workspace(project_path)
    root = ws.root.resolve() if ws else project_path
    host_mount = root.parent
    workdir = f"{MOUNT}/{project_path.relative_to(host_mount).as_posix()}"
    volume = f"scaldys-project-uv-{arch}"
    return [
        "docker",
        "run",
        "--rm",
        "--platform",
        DOCKER_PLATFORMS[arch],
        "--volume",
        f"{host_mount}:{MOUNT}",
        "--volume",
        f"{volume}:/root/.cache/uv",
        "--env",
        "UV_PROJECT_ENVIRONMENT=/opt/scaldys-venv",
        "--env",
        "UV_PYTHON_INSTALL_DIR=/root/.cache/uv/python",
        "--env",
        "UV_LINK_MODE=copy",
        # The Pythons of the manylinux image (/opt/python) have no shared
        # libpython, which PyInstaller needs: use uv's own Pythons.
        "--env",
        "UV_PYTHON_PREFERENCE=only-managed",
        "--workdir",
        workdir,
        image(arch, manylinux),
        "sh",
        "-c",
        inner_script(arch, workspace=ws is not None, verbose=verbose),
    ]


def check_docker() -> str:
    """
    Verify that Docker is installed and its engine runs Linux containers.

    Returns
    -------
    str
        The path of the ``docker`` command.

    Raises
    ------
    ContainerError
        If Docker is missing, not running, or set to Windows containers.
    """
    docker = shutil.which("docker")
    if docker is None:
        raise ContainerError(
            "Docker is needed for 'build linux --container' (Docker Desktop on Windows "
            "and macOS); it is not in PATH."
        )
    result = subprocess.run(
        [docker, "info", "--format", "{{.OSType}}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise ContainerError(
            "The Docker engine is not running: start Docker Desktop (or the docker "
            f"service) and retry. ({result.stderr.strip().splitlines()[-1:] or ''})"
        )
    os_type = result.stdout.strip()
    if os_type != "linux":
        raise ContainerError(
            f"The Docker engine runs {os_type or 'unknown'} containers; a Linux build needs "
            "Linux containers (in Docker Desktop: 'Switch to Linux containers')."
        )
    return docker


def build_in_container(
    project_path: Path,
    arch: str,
    manylinux: str = "2_28",
    verbose: bool = False,
) -> None:
    """
    Build a project for Linux in a manylinux container.

    Parameters
    ----------
    project_path : Path
        The project (or workspace member) to build.
    arch : str
        ``x86_64`` or ``aarch64``.
    manylinux : str, default "2_28"
        The glibc baseline of the image.
    verbose : bool, default False
        Pass ``--verbose`` to the build in the container.

    Raises
    ------
    ContainerError
        If Docker is not available or the build in the container fails.
    """
    check_docker()
    cmd = docker_command(project_path, arch, manylinux, verbose)
    logger.info(f"[bold]Building for linux-{normalize_arch(arch)} in {cmd[-4]}...[/bold]")
    log_command(cmd)
    result = subprocess.run(cmd, check=False)
    if result.returncode != 0:
        raise ContainerError(
            f"The container build for linux-{normalize_arch(arch)} failed "
            f"(exit code {result.returncode})."
        )
