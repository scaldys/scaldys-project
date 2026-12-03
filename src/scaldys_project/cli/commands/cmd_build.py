import platform
from pathlib import Path

import typer

from scaldys_project.cli.utils import (
    AllPackagesOption,
    PackagesOption,
    console,
    resolve_targets_or_exit,
    run_for_targets,
)
from scaldys_project.common.config import LINUX_ARCHITECTURES, load_config
from scaldys_project.platforms import host_platform
from scaldys_project.platforms.container import build_in_container
from scaldys_project.platforms.linux import LinuxBuilder, normalize_arch
from scaldys_project.windows.builder import WindowsBuilder

build_app = typer.Typer(help="Build subcommands.", no_args_is_help=True)


@build_app.command("all")
def build_all(
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable verbose output."),
    packages: PackagesOption = None,
    all_packages: AllPackagesOption = False,
) -> None:
    """Full build: documentation + the distribution of the host platform."""
    host = _host()

    def action(path: Path) -> None:
        if host == "windows":
            WindowsBuilder(path, verbose=verbose).main(console=console)
        elif host == "linux":
            LinuxBuilder(path, verbose=verbose).main()
        else:
            raise typer.BadParameter(f"No build for the host platform '{host}' yet.")

    run_for_targets(resolve_targets_or_exit(packages, all_packages), action, title="Build")


@build_app.command("docs")
def build_docs(
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable verbose output."),
    packages: PackagesOption = None,
    all_packages: AllPackagesOption = False,
) -> None:
    """Build documentation only."""

    def action(path: Path) -> None:
        builder = WindowsBuilder(path, verbose=verbose)
        builder.env.pre_flight_checks(require_sphinx=True)
        builder.build_docs()

    run_for_targets(resolve_targets_or_exit(packages, all_packages), action, title="Build docs")


@build_app.command("windows")
def build_windows(
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable verbose output."),
    packages: PackagesOption = None,
    all_packages: AllPackagesOption = False,
) -> None:
    """Build Windows distribution artifact (behaviour depends on deployment_mode in scaldys-project.toml)."""

    _require_host("windows", "build windows")

    def action(path: Path) -> None:
        WindowsBuilder(path, verbose=verbose).build_distribution(console=console)

    run_for_targets(resolve_targets_or_exit(packages, all_packages), action, title="Build windows")


def _host() -> str:
    """The host platform (a function, so that tests can pretend another host)."""
    return host_platform()


def _require_host(platform: str, command: str) -> None:
    """Exit with a clear message when the host is not *platform*."""
    host = _host()
    if host != platform:
        console.print(
            f"[bold red]'{command}' runs on {platform.capitalize()} only; "
            f"this host is {host}.[/bold red]"
        )
        raise typer.Exit(1)


def _build_linux_one(path: Path, arch: str, container: bool, verbose: bool) -> None:
    """Build one project for one Linux architecture, natively or in a container."""
    if container:
        manylinux = load_config(path, _workspace_root(path)).linux.manylinux
        build_in_container(path, arch, manylinux=manylinux, verbose=verbose)
    else:
        LinuxBuilder(path, verbose=verbose, arch=arch).build_distribution()


def _workspace_root(path: Path) -> Path | None:
    from scaldys_project.common.workspace import find_workspace

    ws = find_workspace(path)
    return ws.root if ws else None


@build_app.command("linux")
def build_linux(
    arch: str | None = typer.Option(
        None,
        "--arch",
        help="x86_64 or aarch64 (default: the host's). Another architecture than the "
        "host's needs --container (QEMU emulation).",
    ),
    container: bool | None = typer.Option(
        None,
        "--container/--native",
        help="Build in a manylinux container (Docker) or natively. Default: natively on "
        "Linux, in a container elsewhere.",
    ),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable verbose output."),
    packages: PackagesOption = None,
    all_packages: AllPackagesOption = False,
) -> None:
    """Build the Linux distribution: a .tar.gz with install.sh (or the wheel only)."""
    target_arch = normalize_arch(arch or platform.machine())
    if target_arch not in LINUX_ARCHITECTURES:
        raise typer.BadParameter(f"--arch must be x86_64 or aarch64, got {target_arch!r}.")
    in_container = container if container is not None else _host() != "linux"

    def action(path: Path) -> None:
        _build_linux_one(path, target_arch, in_container, verbose)

    run_for_targets(
        resolve_targets_or_exit(packages, all_packages),
        action,
        title=f"Build linux-{target_arch}",
    )


@build_app.command("platforms")
def build_platforms(
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable verbose output."),
    packages: PackagesOption = None,
    all_packages: AllPackagesOption = False,
) -> None:
    """
    Build every platform the host can: Windows natively on Windows, and the Linux
    architectures of [linux] architectures (natively for the host's, in containers
    for the others).
    """
    host = _host()
    host_arch = normalize_arch(platform.machine())

    def action(path: Path) -> None:
        if host == "windows":
            WindowsBuilder(path, verbose=verbose).build_distribution(console=console)
        architectures = load_config(path, _workspace_root(path)).linux.architectures
        for arch in architectures:
            native = host == "linux" and arch == host_arch
            _build_linux_one(path, arch, not native, verbose)

    run_for_targets(
        resolve_targets_or_exit(packages, all_packages), action, title="Build platforms"
    )
