"""Helpers shared by the tests."""

import logging
import os
import re
import shutil
import subprocess
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from scaldys_project.common.base import BaseBuildEnvironment
from scaldys_project.platforms.linux import LinuxBuildEnvironment, LinuxBuilder
from scaldys_project.platforms.windows import WindowsBuildEnvironment, WindowsBuilder

#: The deployment_mode a test configuration gets when it sets none.
DEFAULT_TEST_MODE = "wheel_only"


def with_deployment_mode(text: str, mode: str = DEFAULT_TEST_MODE) -> str:
    """
    Return *text* with the ``deployment_mode`` scaldys-project requires.

    Unchanged when ``[app]`` or both platform sections set it; otherwise *mode*
    goes into ``[app]`` (added at the top when absent).
    """
    data = tomllib.loads(text)
    if "deployment_mode" in data.get("app", {}) or all(
        "deployment_mode" in data.get(s, {}) for s in ("windows", "linux")
    ):
        return text
    line = f'deployment_mode = "{mode}"\n'
    if "[app]\n" in text:
        return text.replace("[app]\n", "[app]\n" + line, 1)
    return "[app]\n" + line + text


def write_config(path: Path, text: str = "", mode: str = DEFAULT_TEST_MODE) -> Path:
    """Write ``scaldys-project.toml`` in *path*: *text* with a deployment_mode."""
    path.mkdir(parents=True, exist_ok=True)
    target = path / "scaldys-project.toml"
    target.write_text(with_deployment_mode(text, mode), encoding="utf-8")
    return target


def write_file(path: Path, text: str = "") -> Path:
    """
    Write *text* to *path* with LF line ends, creating its parent folders.

    LF everywhere, so that shell scripts written by a test run with ``sh`` on Windows too.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def make_member(
    root: Path,
    name: str,
    *,
    version: str,
    mode: str,
    dependencies: list[str] | None = None,
    workspace_sources: list[str] | None = None,
    main: bool = False,
    extra_project: str = "",
) -> Path:
    """Create a workspace member under ``root/packages/<name>`` and return its path."""
    path = root / "packages" / name
    pkg = name.replace("-", "_")
    deps = ", ".join(f'"{d}"' for d in dependencies or [])
    text = (
        "[project]\n"
        f'name = "{name}"\n'
        f'version = "{version}"\n'
        'requires-python = ">=3.13"\n'
        f"dependencies = [{deps}]\n"
        f"{extra_project}"
        "\n[build-system]\n"
        'requires = ["setuptools"]\n'
        'build-backend = "setuptools.build_meta"\n'
    )
    if workspace_sources:
        text += "\n[tool.uv.sources]\n" + "".join(
            f"{s} = {{ workspace = true }}\n" for s in workspace_sources
        )
    write_file(path / "pyproject.toml", text)
    write_file(path / "src" / pkg / "__init__.py", "")
    if main:
        write_file(path / "src" / pkg / "__main__.py", "print('hello')\n")
    write_file(path / "tests" / "test_dummy.py", "def test_ok():\n    pass\n")
    write_file(path / "scaldys-project.toml", f'[app]\ndeployment_mode = "{mode}"\n')
    return path


def make_configured_project(root: Path, toml: str = "") -> Path:
    """Create a standalone ``demo-app`` project in *root* with a ``scaldys-project.toml``."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "demo-app"\nversion = "1.0.0"\n', encoding="utf-8"
    )
    write_config(root, toml)
    return root


def answer_lines(*lines: str) -> str:
    """The input of an interactive command: one answer per line."""
    return "\n".join(lines) + "\n"


def make_template(root: Path, config: str | None = None) -> Path:
    """
    A minimal scaldys-template in *root*, for ``init --local``.

    Its ``scaldys-project.toml`` is *config*, by default one that sets the mode in
    ``[windows]`` only; ``None`` leaves the file out.
    """
    write_file(root / "src" / "scaldys_template" / "__init__.py")
    write_file(root / "pyproject.toml", '[project]\nname = "scaldys-template"\nversion = "0.9.0"\n')
    write_file(
        root / "scaldys-project.toml",
        '[windows]\nscript_dir = "packaging/windows"\ndeployment_mode = "pyinstaller"\n'
        if config is None
        else config,
    )
    return root


def init_answers(
    mode: str,
    *,
    git: bool = False,
    sync: bool = False,
    proceed: bool = True,
    name: str = "demo-app",
    organization: str = "",
    author: str = "",
    description: str = "",
    version: str = "",
    github: str = "",
) -> str:
    """
    The answers ``init`` reads for a project *name* in *mode*, then *proceed*.

    An empty answer takes the default of its prompt (package name and slug derived from
    *name*, target directory ``./<slug>``).
    """
    return answer_lines(
        name,
        "",  # package name
        "",  # slug
        organization,
        author,
        "",  # email
        description,
        version,
        github,
        mode,
        "",  # target directory
        "y" if git else "n",
        "y" if sync else "n",
        "y" if proceed else "n",
    )


# --- mocked builders and commands ----------------------------------------------------

#: A ``uv`` executable that ``shutil.which`` is made to return on Windows.
FAKE_UV_EXE = "C:\\fake\\uv.exe"


def builder_paths(mock_builder: MagicMock) -> list[Path]:
    """The project paths a mocked builder class was instantiated with, in order."""
    return [c.args[0] for c in mock_builder.call_args_list]


def completed_ok(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
    """A ``subprocess.run`` replacement that succeeds without output."""
    return subprocess.CompletedProcess(args, 0, stdout="", stderr="")


def logged_commands(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The 'Command:' lines logged, without the markup around them."""
    return [
        r.getMessage().strip().removeprefix("[dim]").removesuffix("[/dim]")
        for r in caplog.records
        if "Command:" in r.getMessage() and r.levelno == logging.INFO
    ]


@dataclass
class FakeUv:
    """
    A ``uv`` that runs nothing: the commands of every build environment are recorded.

    A ``uv build`` writes the empty wheel it would have built into its ``--out-dir``.
    """

    #: The path ``shutil.which("uv")`` returns: a real (empty) file, so that it can be copied.
    exe: str
    #: ``(project path, command)`` of every command run, in order.
    calls: list[tuple[Path, list[str]]] = field(default_factory=list)

    def run_command(
        self, env: BaseBuildEnvironment, cmd: list[str], err_msg: str, cwd: Path | None = None
    ) -> tuple[str, str]:
        """Record *cmd* of *env*; a ``uv build`` writes its wheel."""
        self.calls.append((env.project_path, list(cmd)))
        if "build" in cmd and "--out-dir" in cmd:
            out_dir = Path(cmd[cmd.index("--out-dir") + 1])
            out_dir.mkdir(parents=True, exist_ok=True)
            name = re.sub(r"[-_.]+", "_", env.project_name).lower()
            (out_dir / f"{name}-{env.version}-py3-none-any.whl").write_bytes(b"")
        return "", ""

    def commands(self) -> list[list[str]]:
        """Every command run, in order."""
        return [cmd for _, cmd in self.calls]

    def wheel_builds(self) -> list[Path]:
        """The projects whose wheel was built, in order."""
        return [path for path, cmd in self.calls if "build" in cmd and "--out-dir" in cmd]

    def pip_install(self) -> list[str]:
        """The last ``uv pip install`` command (the PythonRuntime install)."""
        return [cmd for cmd in self.commands() if cmd[1:3] == ["pip", "install"]][-1]


def build_windows(project: Path, monkeypatch: pytest.MonkeyPatch) -> WindowsBuilder:
    """
    Run ``WindowsBuilder(project).build_distribution()`` with its checks passing.

    The compliance and pre-flight checks are replaced, as they look for the tools
    installed on the host; every later step runs.
    """
    builder = WindowsBuilder(project)
    monkeypatch.setattr(builder.env, "check_compliance", lambda **kwargs: None)
    monkeypatch.setattr(builder.env, "pre_flight_checks", lambda **kwargs: None)
    builder.build_distribution()
    return builder


def compliance_issues(env: WindowsBuildEnvironment, caplog: pytest.LogCaptureFixture) -> list[str]:
    """
    Run ``env.check_compliance(require_exe=True)``; return the issues it reports.

    Every package counts as installed in the virtual environment, as after ``uv sync``.
    The check must stop the build exactly when it reports issues, so that a change in
    how the issues are logged cannot pass for a project without issues.
    """
    caplog.clear()
    stopped = False
    with patch("importlib.metadata.distribution"), caplog.at_level(logging.INFO):
        try:
            env.check_compliance(require_exe=True)
        except SystemExit:
            stopped = True
    marker = "\u2717[/red] "
    issues = [
        message.split(marker, 1)[1]
        for message in (r.getMessage() for r in caplog.records)
        if marker in message
    ]
    if stopped != bool(issues):
        raise AssertionError(f"check_compliance stopped={stopped} but logged issues={issues}")
    return issues


# --- builds that need a compiler ------------------------------------------------------


def declare_compiled_modules(member: Path, mode: str, modules: str = '"pkg"') -> None:
    """Make *member* declare compiled_modules (an empty list for none)."""
    write_file(
        member / "scaldys-project.toml",
        f'[app]\ndeployment_mode = "{mode}"\n\n[cython]\ncompiled_modules = [{modules}]\n',
    )


class _StopBuild(Exception):
    """Raised by a replaced pre-flight check to end a build there."""


def pre_flight_arguments(
    builder: WindowsBuilder | LinuxBuilder, monkeypatch: pytest.MonkeyPatch
) -> dict[str, Any]:
    """
    Run ``builder.build_distribution()`` up to its pre-flight checks.

    The compliance check passes, the pre-flight check records its arguments and stops the
    build, so nothing is built.

    Returns
    -------
    dict
        The keyword arguments the build passed to ``env.pre_flight_checks``.
    """
    checks = MagicMock(side_effect=_StopBuild)
    monkeypatch.setattr(builder.env, "check_compliance", lambda **kwargs: None)
    monkeypatch.setattr(builder.env, "pre_flight_checks", checks)
    with pytest.raises(_StopBuild):
        builder.build_distribution()
    return dict(checks.call_args.kwargs)


def stub_build_work(
    builder: WindowsBuilder | LinuxBuilder, monkeypatch: pytest.MonkeyPatch
) -> MagicMock:
    """Replace what a build does after its checks; return the mock that records it."""
    work = MagicMock()
    monkeypatch.setattr(builder.env, "check_compliance", lambda **kwargs: None)
    monkeypatch.setattr(builder, "clean", work.clean)
    monkeypatch.setattr(builder.compiler, "build", work.build)
    monkeypatch.setattr(builder.compiler, "run_cython", work.run_cython)
    return work


# --- workspace members with package data ----------------------------------------------

#: A ``[tool.setuptools.package-data]`` table appended to the pyproject.toml of ``wsapp``.
PACKAGE_DATA_TOML = (
    "\n[tool.setuptools.package-data]\n"
    '"wsapp" = ["py.typed", "templates/**/*"]\n'
    '"wsapp.golden" = ["configs/*.json"]\n'
)


# --- Linux sample applications -------------------------------------------------------

#: The frozen executable :func:`fake_freeze` leaves; ``@V@`` is the version.
EXE_SCRIPT = '#!/bin/sh\necho "hello from @V@ $*"\n'


#: The ``sh`` that runs install.sh and uninstall.sh, or None where there is none.
SH = shutil.which("sh")


def run_sh(
    *args: str | Path, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Run *args* with ``sh``, paths as POSIX paths; never raises on failure."""
    assert SH is not None
    return subprocess.run(
        [SH, *(Path(a).as_posix() if isinstance(a, Path) else a for a in args)],
        capture_output=True,
        text=True,
        env={**os.environ, **(env or {})},
        check=False,
    )


def make_app(root: Path, version: str = "1.2.0", linux: str = "") -> Path:
    """A standalone application project frozen for Linux in pyinstaller mode."""
    write_file(
        root / "pyproject.toml",
        "[project]\n"
        'name = "demo-app"\n'
        f'version = "{version}"\n'
        'requires-python = ">=3.13"\n'
        'license-files = ["LICENSE"]\n',
    )
    write_file(root / "LICENSE", "MIT\n")
    write_file(root / ".python-version", "3.13\n")
    write_file(root / "src" / "demo_app" / "__init__.py")
    write_file(root / "src" / "demo_app" / "__main__.py", "print('hi')\n")
    write_file(root / "tests" / "test_x.py", "def test_x():\n    pass\n")
    write_file(root / "examples" / "sample.txt", "example\n")
    write_file(
        root / "scaldys-project.toml",
        '[app]\ndeployment_mode = "pyinstaller"\nexe_name = "demo"\n'
        '[docs]\npublic_doc_dirs = ["manual"]\n' + linux,
    )
    write_file(root / "build" / "manual" / "html" / "index.html", "<html></html>")
    write_file(root / "build" / "manual" / "html" / "_sources" / "index.rst.txt", "x")
    write_file(root / "build" / "manual" / "html" / "objects.inv", "x")
    write_file(root / "build" / "manual" / "html" / ".doctrees" / "index.doctree", "x")
    return root


def fake_freeze(env: LinuxBuildEnvironment) -> None:
    """What PyInstaller leaves: bin/<exe> and bin/_internal/ with a dist-info."""
    bin_dir = env.dist_exe_dir_path / "bin"
    write_file(bin_dir / env.exe_name, EXE_SCRIPT.replace("@V@", env.version))
    write_file(bin_dir / "_internal" / "libfoo.cpython-313-x86_64-linux-gnu.so", "elf")
    write_file(bin_dir / "_internal" / "rich-14.0.0.dist-info" / "licenses" / "LICENSE", "MIT rich")
    write_file(bin_dir / "_internal" / "rich-14.0.0.dist-info" / "METADATA", "x")


#: A fake ``uv`` for Linux: records its calls; 'venv' makes the environment,
#: 'pip install' the command.
FAKE_UV_SCRIPT = """#!/bin/sh
# Records its calls; 'venv' makes the environment, 'pip install' the command.
echo "$*" >> "$(dirname "$0")/../uv.log"
case "$1" in
    venv) for a; do last=$a; done; mkdir -p "$last/bin" ;;
    pip)
        bin=$(dirname "$5")
        printf '#!/bin/sh\necho "pyruntime $*"\n' > "$bin/demo"
        chmod 755 "$bin/demo" ;;
esac
"""


def make_pyruntime_app(root: Path, bundle: bool = False) -> Path:
    """A pyruntime variant of :func:`make_app`, with its wheels in dist/ and build/."""
    app = make_app(
        root,
        linux='[linux]\ndeployment_mode = "pyruntime"\n'
        + ("bundle_pyruntime = true\n" if bundle else ""),
    )
    write_file(app / "dist" / "demo_app-1.2.0-py3-none-any.whl", "wheel")
    write_file(app / "dist" / "demo_app-1.2.0-cp313-cp313-win_amd64.whl", "windows wheel")
    write_file(app / "build" / "internal_wheels" / "demo_lib-1.0.0-py3-none-any.whl", "lib")
    return app
