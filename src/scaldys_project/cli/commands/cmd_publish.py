import logging
import subprocess
from pathlib import Path

import typer

from scaldys_project.cli.utils import (
    AllPackagesOption,
    PackagesOption,
    current_workspace,
    resolve_targets_or_exit,
    run_for_targets,
)
from scaldys_project.common.utils import log_command

logger = logging.getLogger(__name__)

_PURE_PYTHON_SUFFIX = "-none-any.whl"


def _publish_one(project_root: Path, test: bool) -> None:
    """Publish the single binary wheel in *project_root*/dist/."""
    dist_dir = project_root / "dist"

    if not dist_dir.exists():
        logger.error(
            "[bold red]\u2717 dist/ directory not found.[/bold red] "
            "Run 'scaldys-project build all' first."
        )
        raise typer.Exit(1)

    wheels = list(dist_dir.glob("*.whl"))
    if not wheels:
        logger.error(
            "[bold red]\u2717 No wheel found in dist/.[/bold red] Run 'scaldys-project build all' first."
        )
        raise typer.Exit(1)

    binary_wheels = [w for w in wheels if not w.name.endswith(_PURE_PYTHON_SUFFIX)]
    if not binary_wheels:
        names = [w.name for w in wheels]
        logger.error(
            f"[bold red]\u2717 Only pure-Python wheels found in dist/:[/bold red] {names}\n"
            "  Publishing a pure wheel would expose Cython source code on PyPI.\n"
            "  Run 'scaldys-project build all' to produce a binary wheel first."
        )
        raise typer.Exit(1)

    if len(binary_wheels) > 1:
        names = [w.name for w in binary_wheels]
        logger.error(
            f"[bold red]\u2717 Multiple binary wheels found in dist/:[/bold red] {names}\n"
            "  Run 'scaldys-project clean all' then 'scaldys-project build all' "
            "to get a clean build."
        )
        raise typer.Exit(1)

    wheel = binary_wheels[0]
    target = "TestPyPI" if test else "PyPI"
    logger.info(f"[bold]Publishing[/bold] {wheel.name} [bold]\u2192[/bold] {target}")

    cmd: list[str] = ["uv", "publish", str(wheel)]
    if test:
        cmd += ["--index", "testpypi"]

    log_command(cmd)
    result = subprocess.run(cmd, cwd=project_root, check=False)  # Verified fix for PLW1510
    if result.returncode != 0:
        raise typer.Exit(result.returncode)

    logger.info("[bold green]\u2713 Published successfully.[/bold green]")


def publish(
    test: bool = typer.Option(False, "--test", help="Publish to TestPyPI instead of PyPI."),
    packages: PackagesOption = None,
    all_packages: AllPackagesOption = False,
) -> None:
    """Publish the binary wheel from dist/ to PyPI.

    Refuses to publish pure-Python wheels to prevent Cython source code
    from being exposed on PyPI.  Run 'scaldys-project build all' first to
    produce a binary wheel with compiled extensions in dist/.

    In a uv workspace, members are published libraries first, and members
    with the 'Private :: Do Not Upload' classifier are skipped.
    """
    targets = resolve_targets_or_exit(packages, all_packages)
    workspace = current_workspace()

    def action(path: Path) -> None:
        member = workspace.member_at(path) if workspace else None
        if member is not None and member.private:
            logger.info(
                f"[yellow]Skipping {member.name}:[/yellow] it has the "
                "'Private :: Do Not Upload' classifier."
            )
            return
        _publish_one(path, test)

    run_for_targets(targets, action, title="Publish")
