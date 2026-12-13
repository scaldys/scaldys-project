"""
``scaldys-project config``: show the configuration that applies, or create it.

- ``scaldys-project config`` shows every setting of ``scaldys-project.toml``
  with the value that applies and where it comes from (the project's file,
  the workspace root's, ``[app]`` or the default).
- ``scaldys-project config new`` asks for the settings, as ``init`` does, and
  writes a new ``scaldys-project.toml``.

Both run without a ``scaldys-project.toml``: they are exempt from the check
every other command makes first (see :mod:`scaldys_project.cli.config_guard`).
"""

import dataclasses
import logging
import re
import tomllib
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.markup import escape
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table

from scaldys_project.cli.config_guard import report_config_error
from scaldys_project.cli.utils import (
    AllPackagesOption,
    PackagesOption,
    TargetError,
    console,
    current_workspace,
    find_project_root,
    resolve_targets,
)
from scaldys_project.common.config import (
    CONFIG_FILE_NAME,
    DEPLOYMENT_MODES,
    LINUX_ARCHITECTURES,
    SECTIONS,
    SOURCE_APP,
    SOURCE_DEFAULT,
    SOURCE_PROJECT,
    SOURCE_ROOT,
    WORKSPACE_SECTIONS,
    AppConfig,
    CiConfig,
    ConfigData,
    ConfigError,
    CythonConfig,
    DocsConfig,
    FormatConfig,
    LinuxConfig,
    WindowsConfig,
    is_virtual_root,
    load_config,
    read_config_data,
    setting_source,
)
from scaldys_project.common.config_file import ConfigAnswers, render_config
from scaldys_project.common.workspace import find_workspace

logger = logging.getLogger(__name__)

config_app = typer.Typer(
    help="Show the configuration (scaldys-project.toml) that applies, or create one.",
    invoke_without_command=True,
)

#: The defaults of every section, from the dataclasses of the configuration.
_DEFAULTS: dict[str, Any] = {
    "app": AppConfig(),
    "cython": CythonConfig(),
    "windows": WindowsConfig(),
    "linux": LinuxConfig(),
    "docs": DocsConfig(),
    "format": FormatConfig(),
    "ci": CiConfig(),
}

_SOURCE_STYLES = {
    SOURCE_PROJECT: "green",
    SOURCE_ROOT: "cyan",
    SOURCE_APP: "magenta",
    SOURCE_DEFAULT: "dim",
}

_MODULE_RE = re.compile(r"[A-Za-z_]\w*(\.[A-Za-z_]\w*)*")


# ── config: show ─────────────────────────────────────────────────────────────


def _project_label(path: Path) -> str:
    """``name version`` of the project at *path*, or what the directory is."""
    try:
        with open(path / "pyproject.toml", "rb") as f:
            project = tomllib.load(f).get("project")
    except (OSError, tomllib.TOMLDecodeError):
        project = None
    if project:
        return f"{project.get('name', path.name)} {project.get('version', '')}".strip()
    if is_virtual_root(path):
        return f"{path.name} (virtual workspace root)"
    return path.name


def _format_value(value: Any) -> str:
    """A setting as it would be written in the file, escaped for Rich."""
    if value is None:
        return "[dim]-[/dim]"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        if not value:
            return "[dim][][/dim]"
        return escape(", ".join(str(v) for v in value))
    return escape(str(value))


def effective_settings(raw: ConfigData) -> list[tuple[str, str, Any, str]]:
    """
    Return every setting as ``(section, key, value, source)``.

    The value that applies, from the files (a platform key falls back to
    ``[app]``) or the default; for a member, ``[format]`` and ``[ci]`` are the root's.
    A platform ``deployment_mode`` that nothing sets has the value ``None``:
    it is required.
    """
    rows: list[tuple[str, str, Any, str]] = []
    for section in SECTIONS:
        defaults = _DEFAULTS[section]
        for f in dataclasses.fields(defaults):
            key = f.name
            source = setting_source(raw, section, key)
            if source == SOURCE_PROJECT:
                value = raw.own[section][key]
            elif source == SOURCE_ROOT:
                value = raw.root[section][key]
            elif source == SOURCE_APP:
                value = raw.merged["app"][key]
            else:
                value = getattr(defaults, key)
                if key == "deployment_mode" and section in ("windows", "linux"):
                    value = None
            rows.append((section, key, value, source))
    return rows


def show_config(path: Path) -> bool:
    """
    Print the configuration of the project at *path*.

    Returns
    -------
    bool
        Whether the configuration is valid.
    """
    workspace = find_workspace(path)
    root = workspace.root if workspace else None
    try:
        raw = read_config_data(path, root)
    except ConfigError as exc:
        report_config_error(exc)
        return False
    error: ConfigError | None = None
    try:
        load_config(path, root)
    except ConfigError as exc:
        error = exc

    header = Table.grid(padding=(0, 2))
    header.add_column(style="bold")
    header.add_column()
    header.add_row("Project", escape(_project_label(path)))
    header.add_row("File", escape(str(raw.own_file)) if raw.own_file else "[dim]none[/dim]")
    if raw.member:
        header.add_row(
            "Workspace root",
            escape(str(raw.root_file)) if raw.root_file else "[dim]no file[/dim]",
        )
    header.add_row(
        "Status",
        "[green]✓ valid[/green]" if error is None else "[red]✗ not valid[/red]",
    )

    table = Table(show_header=True, header_style="bold", expand=False)
    table.add_column("Section", style="bold")
    table.add_column("Key")
    table.add_column("Value")
    table.add_column("From")
    previous = None
    for section, key, value, source in effective_settings(raw):
        if (raw.member and section in WORKSPACE_SECTIONS) or (
            is_virtual_root(path) and section in ("cython", "docs")
        ):
            continue
        if previous is not None and section != previous:
            table.add_section()
        shown = _format_value(value)
        if value is None and key == "deployment_mode" and section != "app":
            shown = "[bold red]not set (required)[/bold red]"
        style = _SOURCE_STYLES[source]
        table.add_row(
            escape(f"[{section}]") if section != previous else "",
            key,
            shown,
            f"[{style}]{escape(source)}[/{style}]",
        )
        previous = section

    console.print(Panel(header, title=f"[bold cyan]{CONFIG_FILE_NAME}[/bold cyan]", expand=False))
    console.print(table)
    if error is not None:
        logger.error(f"[bold red]✗[/bold red] {escape(str(error))}")
    return error is None


@config_app.callback()
def config(
    ctx: typer.Context,
    packages: PackagesOption = None,
    all_packages: AllPackagesOption = False,
) -> None:
    """Show the settings that apply and where each comes from; 'config new' creates the file."""
    if ctx.invoked_subcommand is not None:
        return
    try:
        targets = resolve_targets(packages, all_packages)
    except TargetError as exc:
        workspace = current_workspace()
        if packages or all_packages or workspace is None:
            logger.error(f"[bold red]✗[/bold red] {exc}")
            raise typer.Exit(2) from exc
        targets = [workspace.root]  # a virtual root: its own file
    valid = True
    for i, target in enumerate(targets):
        if i:
            console.print()
        valid = show_config(target) and valid
    if not valid:
        raise typer.Exit(1)


# ── config new ───────────────────────────────────────────────────────────────


def _split(text: str) -> list[str]:
    """``"a, b c"`` → ``["a", "b", "c"]``."""
    return [part for part in re.split(r"[,\s]+", text.strip()) if part]


def _ask_deployment_mode(inherited: str | None) -> str:
    console.print(
        "  [dim]How the application is distributed (required):[/dim]\n"
        "  [dim]  [italic]pyinstaller[/italic]  - a standalone executable; "
        "no Python needed on the target[/dim]\n"
        "  [dim]  [italic]pyruntime[/italic]    - an installer that deploys a "
        "Python environment[/dim]\n"
        "  [dim]  [italic]wheel_only[/italic]   - the wheel only, installed with "
        "pip or uv[/dim]"
    )
    if inherited:
        console.print(f"  [dim]The workspace root sets [italic]{inherited}[/italic].[/dim]")
    question = f"Deployment mode ({'/'.join(DEPLOYMENT_MODES)})"
    while True:
        # No default unless the workspace root sets one: the choice is explicit.
        answer = typer.prompt(question, default=inherited) if inherited else typer.prompt(question)
        mode = str(answer).strip()
        if mode in DEPLOYMENT_MODES:
            return mode
        logger.error(f"[red]Invalid mode.[/red] Choose one of: {', '.join(DEPLOYMENT_MODES)}")


def _ask_modules(project: Path, source_root: str) -> list[str]:
    console.print(
        "  [dim]Modules compiled with Cython, as dotted names "
        "(e.g. [italic]myapp.core.engine[/italic]), separated by commas. "
        "They need a C compiler. Empty: none.[/dim]"
    )
    while True:
        modules = _split(typer.prompt("Compiled modules", default=""))
        wrong = [m for m in modules if not _MODULE_RE.fullmatch(m)]
        missing = [
            m
            for m in modules
            if m not in wrong
            and not (project / source_root / (m.replace(".", "/") + ".py")).is_file()
        ]
        if not wrong and not missing:
            return modules
        for m in wrong:
            logger.error(f"[red]Not a dotted module name:[/red] {escape(m)}")
        for m in missing:
            logger.error(
                f"[red]No module[/red] {escape(m)} "
                f"[red]in[/red] {escape(str(project / source_root))}"
            )


def _ask_architectures() -> list[str]:
    console.print("  [dim]Linux architectures built by [italic]build platforms[/italic].[/dim]")
    while True:
        archs = _split(typer.prompt("Linux architectures", default=", ".join(LINUX_ARCHITECTURES)))
        if archs and all(a in LINUX_ARCHITECTURES for a in archs):
            return archs
        logger.error(f"[red]Choose among:[/red] {', '.join(LINUX_ARCHITECTURES)}")


def _project_kind(path: Path) -> tuple[str, Path | None]:
    """``("project" | "member" | "virtual_root", workspace root or None)``."""
    workspace = find_workspace(path)
    if workspace is None:
        return "project", None
    if path.resolve() == workspace.root.resolve():
        return ("virtual_root" if workspace.is_virtual_root else "project"), workspace.root
    return "member", workspace.root


def _inherited_mode(root: Path | None) -> str | None:
    """The ``[app] deployment_mode`` of the workspace root's file, if any."""
    if root is None or not (root / CONFIG_FILE_NAME).is_file():
        return None
    try:
        with open(root / CONFIG_FILE_NAME, "rb") as f:
            mode = tomllib.load(f).get("app", {}).get("deployment_mode")
    except (OSError, tomllib.TOMLDecodeError):
        return None
    return mode if mode in DEPLOYMENT_MODES else None


def collect_answers(path: Path, kind: str, root: Path | None) -> ConfigAnswers:
    """Ask for the settings of a new ``scaldys-project.toml``, as ``init`` does."""
    label = _project_label(path)
    project_name = label.split(" ")[0] if kind != "virtual_root" else path.name
    answers = ConfigAnswers(project_name=project_name, deployment_mode="", kind=kind)

    console.print()
    console.print(Rule("[bold]Deployment[/bold]"))
    if kind == "virtual_root":
        console.print("  [dim]The default of every member of the workspace.[/dim]")
    answers.deployment_mode = _ask_deployment_mode(_inherited_mode(root))
    if answers.deployment_mode == "pyruntime":
        console.print(
            "  [dim]Bundle the dependencies, so the installer works without "
            "an internet connection.[/dim]"
        )
        answers.bundle_pyruntime = typer.confirm("Offline installer?", default=False)

    if kind != "virtual_root":
        console.print()
        console.print(Rule("[bold]Application[/bold]"))
        console.print(
            "  [dim]Name of the executable (PyInstaller) or command (Linux launcher).[/dim]"
        )
        exe_name = typer.prompt("Executable name", default=project_name).strip()
        answers.exe_name = exe_name if exe_name and exe_name != project_name else None

        console.print()
        console.print(Rule("[bold]Cython[/bold]"))
        console.print("  [dim]The directory with the Python packages.[/dim]")
        default_root = "src" if (path / "src").is_dir() else "."
        answers.source_root = typer.prompt("Source root", default=default_root).strip() or "src"
        answers.compiled_modules = _ask_modules(path, answers.source_root)

        console.print()
        console.print(Rule("[bold]Documentation[/bold]"))
        docs = path / "docs"
        units = (
            sorted(d.name for d in docs.iterdir() if (d / "source").is_dir())
            if docs.is_dir()
            else []
        )
        console.print(
            "  [dim]Documentation units under [italic]docs/[/italic] distributed with "
            "the application, separated by commas. Empty: none.[/dim]"
        )
        if units:
            console.print(f"  [dim]Found: {escape(', '.join(units))}[/dim]")
        answers.public_doc_dirs = _split(
            typer.prompt("Distributed documentation", default=", ".join(units))
        )

    console.print()
    console.print(Rule("[bold]Linux[/bold]"))
    answers.architectures = _ask_architectures()

    if kind != "member":
        console.print()
        console.print(Rule("[bold]Formatting[/bold]"))
        console.print(
            "  [dim]Markdown files and folders that [italic]format[/italic] formats, "
            "separated by commas. Empty: README.md and the MkDocs docs.[/dim]"
        )
        targets = _split(typer.prompt("Markdown targets", default=""))
        answers.markdown_targets = targets or None
    return answers


def _print_answers(answers: ConfigAnswers, target: Path) -> None:
    table = Table(show_header=False, box=None, padding=(0, 2))
    rows: list[tuple[str, Any]] = [
        ("File", str(target)),
        ("Deployment mode", answers.deployment_mode),
    ]
    if answers.deployment_mode == "pyruntime":
        rows.append(("Offline installer", answers.bundle_pyruntime))
    if answers.kind != "virtual_root":
        rows += [
            ("Executable name", answers.exe_name or f"{answers.project_name} (project name)"),
            ("Source root", answers.source_root),
            ("Compiled modules", answers.compiled_modules),
            ("Distributed documentation", answers.public_doc_dirs),
        ]
    rows.append(("Linux architectures", answers.architectures))
    if answers.kind != "member":
        rows.append(("Markdown targets", answers.markdown_targets or "default discovery"))
    for label, value in rows:
        table.add_row(f"[bold]{label}[/bold]", _format_value(value))
    console.print()
    console.print(Panel(table, title="[bold cyan]New configuration[/bold cyan]", expand=False))


@config_app.command("new")
def config_new(
    force: Annotated[
        bool,
        typer.Option("--force", "-f", help="Replace an existing scaldys-project.toml."),
    ] = False,
) -> None:
    """Create a scaldys-project.toml interactively, for the project at the current directory."""
    path = find_project_root()
    if not (path / "pyproject.toml").is_file():
        logger.error(
            f"[bold red]✗ No pyproject.toml in {escape(str(path))} or above.[/bold red]\n"
            "  Run it in a Python project; 'scaldys-project init' creates a new one."
        )
        raise typer.Exit(1)
    target = path / CONFIG_FILE_NAME
    if target.exists() and not force:
        logger.error(
            f"[bold red]✗ {escape(str(target))} already exists.[/bold red]\n"
            "  Show it with 'scaldys-project config'; replace it with "
            "'scaldys-project config new --force'."
        )
        raise typer.Exit(1)

    kind, root = _project_kind(path)
    answers = collect_answers(path, kind, root)
    _print_answers(answers, target)
    if not typer.confirm(f"Write {CONFIG_FILE_NAME}?", default=True):
        logger.info("Aborted.")
        raise typer.Exit(0)

    target.write_text(render_config(answers), encoding="utf-8")
    try:
        load_config(path, root)
    except ConfigError as exc:  # pragma: no cover - the file is written to be valid
        report_config_error(exc)
        raise typer.Exit(1) from exc
    logger.info(f"[bold green]✓ Created[/bold green] {escape(str(target))}")
    logger.info(
        "  Review it with 'scaldys-project config'; every key is described in the user guide."
    )
