"""
Stop every command of a project without a valid ``scaldys-project.toml``.

The check runs once, before the command: :class:`ConfigGuardGroup` is the
group of the ``scaldys-project`` app.  It is skipped for ``--help``, for a
group shown without a subcommand (its help), and for the commands that work
without the file: ``init`` (which creates a project and its file) and
``config`` (which creates or shows it).
"""

import logging
from pathlib import Path
from typing import Any

import typer
from rich.markup import escape
from typer.core import TyperGroup

from scaldys_project.cli.utils import TargetError, find_project_root, resolve_targets
from scaldys_project.common.config import (
    CONFIG_FILE_NAME,
    ConfigError,
    ConfigNotFoundError,
    load_config,
)
from scaldys_project.common.config_file import CONFIG_REFERENCE_URL
from scaldys_project.common.workspace import WorkspaceError, find_workspace

logger = logging.getLogger(__name__)

#: Commands that run without a ``scaldys-project.toml``.
EXEMPT_COMMANDS = frozenset({"init", "config"})

_HELP_OPTIONS = ("--help", "-h")
_ARGV_KEY = "scaldys_project.argv"


def _selection(args: list[str]) -> tuple[list[str], bool]:
    """The ``--package`` names and ``--all-packages`` flag among *args*."""
    packages: list[str] = []
    all_packages = False
    it = iter(args)
    for arg in it:
        if arg == "--all-packages":
            all_packages = True
        elif arg in ("--package", "-p"):
            value = next(it, None)
            if value is not None:
                packages.append(value)
        elif arg.startswith("--package="):
            packages.append(arg.split("=", 1)[1])
        elif arg.startswith("-p") and len(arg) > 2:
            packages.append(arg[2:])
    return packages, all_packages


def needs_config(group: Any, ctx: typer.Context, args: list[str]) -> bool:
    """
    Whether the command in *args* (the arguments after the program) needs the file.

    Parameters
    ----------
    group : click.Group
        The group of the app, to tell a subgroup from a command.
    ctx : typer.Context
        The context of the group.
    args : list of str
        The arguments of the group: the command, its subcommand and options.
    """
    if any(arg in _HELP_OPTIONS for arg in args):
        return False
    words = [arg for arg in args if not arg.startswith("-")]
    if not words or words[0] in EXEMPT_COMMANDS:
        return False
    command = group.get_command(ctx, words[0])
    # A group without its subcommand shows its help.
    return not (command is not None and hasattr(command, "list_commands") and len(words) < 2)


def config_targets(args: list[str]) -> list[Path]:
    """
    The projects whose configuration the command in *args* reads.

    The targets of ``--package`` / ``--all-packages``, else the project at the
    working directory (at a virtual workspace root: the root itself).
    """
    packages, all_packages = _selection(args)
    try:
        return resolve_targets(packages, all_packages)
    except TargetError:
        # The command reports a wrong selection itself; check what is here.
        return [find_project_root()]


def report_config_error(exc: ConfigError) -> None:
    """Explain a missing or invalid ``scaldys-project.toml`` and how to fix it."""
    if isinstance(exc, ConfigNotFoundError):
        where = f"  Looked in:  {escape(str(exc.project_path))}"
        if exc.workspace_root is not None:
            where += f"\n              {escape(str(exc.workspace_root))}  (the workspace root)"
        logger.error(
            f"[bold red]✗ No {CONFIG_FILE_NAME} found.[/bold red]\n"
            f"{where}\n"
            "  It says what to build and how; scaldys-project has no defaults for that.\n"
            "  Create one with:  [bold]scaldys-project config new[/bold]\n"
            f"  See: {CONFIG_REFERENCE_URL}"
        )
    else:
        logger.error(
            f"[bold red]✗ Invalid {CONFIG_FILE_NAME}:[/bold red] {escape(str(exc))}\n"
            "  Show the settings that apply with:  [bold]scaldys-project config[/bold]\n"
            f"  See: {CONFIG_REFERENCE_URL}"
        )


def require_config(targets: list[Path]) -> None:
    """
    Exit with a clear message unless every target has a valid configuration.

    Raises
    ------
    typer.Exit
        With code 1, after the message.
    """
    for target in targets:
        try:
            workspace = find_workspace(target)
            load_config(target, workspace.root if workspace else None)
        except ConfigError as exc:
            report_config_error(exc)
            raise typer.Exit(1) from exc
        except WorkspaceError:
            # The command reports an inconsistent workspace itself.
            continue


class ConfigGuardGroup(TyperGroup):
    """The group of the app: checks the configuration before running a command."""

    def parse_args(self, ctx: Any, args: list[str]) -> list[str]:
        """Keep the arguments: the subcommand's are consumed before :meth:`invoke`."""
        ctx.meta[_ARGV_KEY] = list(args)
        return super().parse_args(ctx, args)

    def invoke(self, ctx: Any) -> Any:
        """Check the configuration, then run the command."""
        args: list[str] = ctx.meta.get(_ARGV_KEY, [])
        if needs_config(self, ctx, args):
            require_config(config_targets(args))
        return super().invoke(ctx)
