"""
Write a new ``scaldys-project.toml`` from the answers of ``scaldys-project config new``.

The file sets what was asked and lists the other keys commented out with their
defaults, so it shows what can be configured without setting it.
"""

import json
from dataclasses import dataclass, field

from scaldys_project.common.config import CONFIG_FILE_NAME, LINUX_ARCHITECTURES

__all__ = ["CONFIG_REFERENCE_URL", "ConfigAnswers", "render_config"]

#: The page of the manual that describes every key.
CONFIG_REFERENCE_URL = "https://scaldys.github.io/scaldys-project/users/topics/configuration.html"


@dataclass
class ConfigAnswers:
    """
    The choices that go into a new ``scaldys-project.toml``.

    Attributes
    ----------
    project_name : str
        The name shown in the header of the file.
    deployment_mode : str
        ``pyinstaller``, ``pyruntime`` or ``wheel_only``, written to ``[app]``.
    bundle_pyruntime : bool
        In ``pyruntime`` mode, an offline installer (the dependencies bundled).
    exe_name : str or None
        The name of the executable, when it differs from the project name.
    compiled_modules : list of str
        The modules compiled with Cython.
    source_root : str
        The directory with the packages.
    public_doc_dirs : list of str
        The documentation units distributed with the application.
    architectures : list of str
        The Linux architectures built by ``build platforms``.
    markdown_targets : list of str or None
        The Markdown files ``format`` formats; ``None``: the default discovery.
    kind : str
        ``"project"`` (a standalone project), ``"member"`` (a member of a uv
        workspace: no ``[format]`` or ``[ci]``, which are the root's) or ``"virtual_root"``
        (the root of a virtual workspace: the defaults of the members, no
        project settings).
    """

    project_name: str
    deployment_mode: str
    bundle_pyruntime: bool = False
    exe_name: str | None = None
    compiled_modules: list[str] = field(default_factory=list)
    source_root: str = "src"
    public_doc_dirs: list[str] = field(default_factory=list)
    architectures: list[str] = field(default_factory=lambda: list(LINUX_ARCHITECTURES))
    markdown_targets: list[str] | None = None
    kind: str = "project"


def _value(value: object) -> str:
    """A TOML value: a string, a boolean or a list of strings."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return "[" + ", ".join(json.dumps(v) for v in value) + "]"
    return json.dumps(value)


def render_config(answers: ConfigAnswers) -> str:
    """
    Return the text of a ``scaldys-project.toml`` for *answers*.

    Parameters
    ----------
    answers : ConfigAnswers
        The choices made.

    Returns
    -------
    str
        The file, with LF line endings.
    """
    a = answers
    project = a.kind != "virtual_root"
    lines = [
        f"# {CONFIG_FILE_NAME}: the build configuration of {a.project_name}.",
        "#",
        "# Created by 'scaldys-project config new'; 'scaldys-project config' shows the",
        "# settings that apply and where each comes from.  Every key is described in",
        f"# {CONFIG_REFERENCE_URL}",
    ]
    if a.kind == "virtual_root":
        lines += [
            "#",
            "# The root of a uv workspace: these are the defaults of every member, whose",
            "# own scaldys-project.toml is merged over them, key by key.",
        ]

    lines += [
        "",
        "[app]",
        "# How the application is distributed, on every platform (required):",
        "#   pyinstaller - a standalone executable; no Python needed on the target",
        "#   pyruntime   - an installer that deploys a Python environment",
        "#   wheel_only  - the wheel only, installed with pip or uv",
        f"deployment_mode = {_value(a.deployment_mode)}",
    ]
    if a.deployment_mode == "pyruntime":
        lines += [
            "# Bundle the dependencies, for an installer that works offline.",
            f"bundle_pyruntime = {_value(a.bundle_pyruntime)}",
        ]
    else:
        lines.append("# bundle_pyruntime = false   # pyruntime mode: an offline installer")
    if project:
        if a.exe_name:
            lines.append(f"exe_name = {_value(a.exe_name)}")
        else:
            lines.append('# exe_name = "..."           # default: the [project] name')
        lines.append("# console = true              # false: a GUI, no console window (Windows)")
        lines.append("# bundle_extras = []          # extras bundled with the application")

    if project:
        lines += [
            "",
            "[cython]",
            "# Modules compiled with Cython (dotted names); they need a C compiler.",
            f"compiled_modules = {_value(a.compiled_modules)}",
            f"source_root = {_value(a.source_root)}",
        ]

    lines += [
        "",
        "[windows]",
        "# Its keys win over those of [app] on Windows.",
        '# script_dir = "packaging/windows"',
        "",
        "[linux]",
        "# Its keys win over those of [app] on Linux.",
        f"architectures = {_value(a.architectures)}",
        '# manylinux = "2_28"          # the glibc baseline of the wheels',
        '# script_dir = "packaging/linux"',
    ]

    if project:
        lines += [
            "",
            "[docs]",
            "# Documentation units under docs/ distributed with the application.",
            f"public_doc_dirs = {_value(a.public_doc_dirs)}",
        ]

    if a.kind != "member":
        lines += ["", "[format]"]
        if a.markdown_targets is None:
            lines.append(
                '# markdown_targets = ["README.md"]   # default: README.md and MkDocs docs'
            )
        else:
            lines.append(f"markdown_targets = {_value(a.markdown_targets)}")
        lines += [
            "",
            "[ci]",
            "# The platforms 'ci typecheck' checks with pyright (--pythonplatform); default:",
            "# this computer's and those with a [windows] or [linux] section.",
            '# typecheck_platforms = ["windows", "linux", "macos"]',
        ]

    return "\n".join(lines) + "\n"
