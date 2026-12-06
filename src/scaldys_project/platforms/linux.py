"""
The Linux platform: a ``.tar.gz`` archive with ``install.sh``.

- ``LinuxBuildEnvironment`` — the architecture and glibc baseline of the build, the
  Linux paths, and the pre-flight and compliance checks.
- ``LinuxPackager`` — lays out the archive (the application, its documentation,
  examples and licences, ``install.sh`` and ``uninstall.sh``) and writes it.
- ``LinuxBuilder`` — runs the shared pipeline (``scaldys_project.common.build``)
  and then the packager, step by step or end to end (``main()``).

The archive, for ``deployment_mode = "pyinstaller"``::

    <name>-<version>-linux-<arch>.tar.gz
    └── <name>-<version>/
        ├── bin/<exe>, bin/_internal/   the PyInstaller executable and its libraries
        ├── docs/<public doc dir>/      the HTML documentation
        ├── examples/                   when the project has examples/
        ├── LICENSE…, licenses/         the project's licences, those of the bundled libraries
        ├── install.sh
        └── uninstall.sh

``install.sh`` and ``uninstall.sh`` are templates of scaldys-project
(``platforms/templates/linux/``), rendered with the project's name, version,
command, architecture and glibc baseline. A file of the same name in the project's
``[linux] script_dir`` (``packaging/linux/``) replaces a template and is rendered
the same way: ``@NAME@``, ``@VERSION@``, ``@EXE@``, ``@ARCH@``, ``@GLIBC@`` and
``@MODE@`` are replaced.
"""

import logging
import platform
import re
import shutil
import sys
import tarfile
from importlib import resources
from pathlib import Path
from typing import Any

from scaldys_project.common.base import BaseBuilder
from scaldys_project.common.build import (
    BuildEnvironment,
    Compiler,
    build_internal_deps,
    copy_public_docs,
)
from scaldys_project.common.compiler_check import linux_toolchain_issues
from scaldys_project.common.docs import DocumentationBuilder
from scaldys_project.common.utils import (
    safe_copy,
    safe_copytree,
    safe_empty_dir,
    safe_rmtree,
    safe_unlink,
)

logger = logging.getLogger(__name__)

#: The scripts of the archive, rendered from the templates or the project's own.
SCRIPTS = ("install.sh", "uninstall.sh")
#: The script that creates the environment in ``pyruntime`` mode, in ``bin/``.
PYRUNTIME_SCRIPT = "setup_pyruntime.sh"

#: The names ``uname -m`` and ``platform.machine()`` give an architecture.
_MACHINE_ALIASES = {"amd64": "x86_64", "x64": "x86_64", "arm64": "aarch64"}


def normalize_arch(machine: str) -> str:
    """
    Return the Linux name of an architecture (``x86_64``, ``aarch64``).

    Parameters
    ----------
    machine : str
        A machine name as ``platform.machine()`` or ``uname -m`` gives it
        (``AMD64``, ``x86_64``, ``arm64``, ``aarch64``).
    """
    machine = machine.lower()
    return _MACHINE_ALIASES.get(machine, machine)


def render(template: str, values: dict[str, str]) -> str:
    """
    Replace the ``@KEY@`` placeholders of a script; line endings become ``\\n``.

    Parameters
    ----------
    template : str
        The text of the script.
    values : dict of str to str
        The values, keyed by placeholder name without the ``@`` (``NAME``).
    """
    text = template.replace("\r\n", "\n")
    for key, value in values.items():
        text = text.replace(f"@{key}@", value)
    return text


class LinuxBuildEnvironment(BuildEnvironment):
    """
    Linux-specific build environment.

    Parameters
    ----------
    project_path : Path
        The root directory of the project.
    verbose : bool, default False
        If True, enables verbose output.
    arch : str, optional
        The architecture built for; the host's by default. A native build can only
        build for the host's architecture (PyInstaller does not cross-compile).
    """

    platform_name = "linux"

    def __init__(self, project_path: Path, verbose: bool = False, arch: str | None = None) -> None:
        super().__init__(project_path, verbose)
        self.arch = normalize_arch(arch or platform.machine())
        self.linux = self.config.linux
        self.script_dir_path = (self.project_path / self.linux.script_dir).resolve()

        # Everything of this architecture under artifacts/linux-<arch>/: a
        # container build of one architecture leaves the others (and Windows) alone.
        self.linux_artifacts_dir_path = self.artifacts_dir_path / f"linux-{self.arch}"
        self.dist_exe_dir_path = self.linux_artifacts_dir_path / "portable"
        self.archive_root_name = f"{self.project_name}-{self.version}"
        self.archive_staging_dir_path = self.build_dir_path / "linux" / self.archive_root_name
        self.archive_file_path = (
            self.linux_artifacts_dir_path / f"{self.archive_root_name}-linux-{self.arch}.tar.gz"
        )

    @property
    def glibc(self) -> str:
        """
        The oldest glibc the build runs on, written into ``install.sh``.

        The glibc of the build machine on Linux (a manylinux image has its
        baseline's); elsewhere the ``[linux] manylinux`` baseline.
        """
        if sys.platform.startswith("linux"):
            name, version = platform.libc_ver()
            if name == "glibc" and version:
                return version
        return self.linux.manylinux.replace("_", ".")

    @property
    def manylinux_tag(self) -> str:
        """The platform tag of the wheels: ``manylinux_<baseline>_<arch>``."""
        return f"manylinux_{self.linux.manylinux}_{self.arch}"

    def repair_wheel(self, wheel: Path) -> Path:
        """
        Check a compiled wheel with ``auditwheel`` and retag it for ``manylinux``.

        A wheel built on Linux is tagged ``linux_<arch>``, which uv and PyPI do not
        treat as portable. ``auditwheel repair --plat manylinux_<baseline>_<arch>``
        checks the libraries its extensions link against (Cython extensions link
        only to the C library) and retags it; the repaired wheel replaces the
        original in ``dist/``. Pure wheels (``-none-any``) are returned unchanged,
        and so is every wheel built elsewhere than on Linux.

        ``auditwheel`` is the one in ``PATH`` (the manylinux images have it), else
        run with ``uv tool run``.

        Parameters
        ----------
        wheel : Path
            The wheel built in ``dist/``.

        Returns
        -------
        Path
            The repaired wheel, or *wheel* when there was nothing to repair.

        Raises
        ------
        RuntimeError
            If ``auditwheel`` fails (an extension needs a library newer than the
            baseline, for one) or produces no wheel.
        """
        if wheel.name.endswith("-none-any.whl"):
            logger.info(f"  [green]►[/green] '{wheel.name}' is pure Python: no auditwheel")
            return wheel
        if not sys.platform.startswith("linux"):
            logger.warning(f"  '{wheel.name}' was not built on Linux: auditwheel skipped.")
            return wheel
        auditwheel = shutil.which("auditwheel")
        if auditwheel:
            cmd = [auditwheel]
        else:
            uv = shutil.which("uv")
            if not uv:
                raise RuntimeError(
                    "Neither auditwheel nor uv found in PATH: cannot repair the wheel."
                )
            cmd = [uv, "tool", "run", "auditwheel"]
        out_dir = self.build_dir_path / "auditwheel"
        safe_empty_dir(out_dir)
        logger.info(f"[bold]Repairing '{wheel.name}' for {self.manylinux_tag}...[/bold]")
        self.run_command(
            [*cmd, "repair", "--plat", self.manylinux_tag, "--wheel-dir", str(out_dir), str(wheel)],
            f"auditwheel could not make '{wheel.name}' a {self.manylinux_tag} wheel",
        )
        repaired = sorted(out_dir.glob("*.whl"))
        if len(repaired) != 1:
            raise RuntimeError(
                f"auditwheel wrote {len(repaired)} wheels to '{out_dir}', expected one."
            )
        target = wheel.parent / repaired[0].name
        safe_unlink(wheel)
        safe_copy(repaired[0], target)
        logger.info(f"  [green]✓[/green] '{target.name}'")
        return target

    def script_values(self) -> dict[str, str]:
        """The values of the placeholders of ``install.sh`` and ``uninstall.sh``."""
        return {
            "NAME": self.project_name,
            "VERSION": self.version,
            "EXE": self.exe_name,
            "ARCH": self.arch,
            "GLIBC": self.glibc,
            "MODE": self.deployment_mode,
            "OFFLINE": "1" if self.linux.bundle_pyruntime else "0",
            "REQUIREMENT": f"{self.requirement}=={self.version}",
        }

    def script_source(self, name: str) -> str:
        """
        Return the text of a script of the archive, before rendering.

        The project's own in ``[linux] script_dir`` when there is one, else the
        template of scaldys-project.
        """
        own = self.script_dir_path / name
        if own.is_file():
            return own.read_text(encoding="utf-8")
        template = resources.files("scaldys_project.platforms").joinpath("templates", "linux", name)
        return template.read_text(encoding="utf-8")

    def pre_flight_checks(
        self,
        require_sphinx: bool = False,
        native: bool = True,
        require_c_compiler: bool = False,
    ) -> None:
        """
        Verify that the tools of a Linux build are there.

        Parameters
        ----------
        require_sphinx : bool, default False
            Whether Sphinx is required.
        native : bool, default True
            A native build: the host must be Linux of the target architecture, with
            PyInstaller in ``pyinstaller`` mode.
        require_c_compiler : bool, default False
            Whether a native build needs a C compiler and the Python headers
            (modules are compiled with Cython).

        Raises
        ------
        RuntimeError
            If anything required is missing.
        """
        logger.info("[bold]Running pre-flight checks...[/bold]")
        missing: list[str] = []
        if native:
            if not sys.platform.startswith("linux"):
                missing.append(
                    "a Linux host: a native Linux build runs on Linux "
                    "(use 'build linux --container' elsewhere)"
                )
            elif normalize_arch(platform.machine()) != self.arch:
                missing.append(
                    f"a {self.arch} host: this machine is {normalize_arch(platform.machine())} "
                    "(use 'build linux --container --arch ...')"
                )
            if self.deployment_mode == "pyinstaller" and not self.pyinstaller_exe_path.exists():
                missing.append(f"PyInstaller (pyinstaller) at {self.pyinstaller_exe_path}")
            if self.deployment_mode == "pyruntime" and not shutil.which("uv"):
                missing.append("uv in PATH (bundled into the archive in pyruntime mode)")
            if require_c_compiler and sys.platform.startswith("linux"):
                missing.extend(linux_toolchain_issues())
        if require_sphinx and not self.sphinx_exe_path.exists():
            missing.append(f"Sphinx (sphinx-build) at {self.sphinx_exe_path}")
        if missing:
            logger.error("[bold red]Missing requirements:[/bold red]")
            for item in missing:
                logger.error(f"  - {item}")
            raise RuntimeError("Pre-flight checks failed.")
        logger.info("  [green]✓[/green] Linux build requirements")

    def check_compliance(self, require_exe: bool = False) -> None:
        """
        Verify that the project has what a Linux build needs.

        Checks the package layout, its entry point (for an application),
        ``.python-version``, ``tests/``, the architecture against ``[linux]
        architectures``, and that the project's own scripts, if any, are the known
        ones. All issues are reported together.

        Parameters
        ----------
        require_exe : bool, default False
            Check that the package entry point (``__main__.py``) exists.

        Raises
        ------
        SystemExit
            If any compliance issue is found.
        """
        logger.info("[bold]Checking project compliance (Linux)...[/bold]")
        issues: list[str] = []
        source_root = self.config.cython.source_root
        pkg_dir = self.src_dir_path / self.project_package_name
        if not self.src_dir_path.is_dir():
            issues.append(f"Source root directory not found: '{source_root}/'")
        elif not pkg_dir.is_dir():
            issues.append(
                f"Package directory not found: '{source_root}/{self.project_package_name}/'"
            )
        elif (
            require_exe
            and self.deployment_mode != "wheel_only"
            and not (pkg_dir / "__main__.py").exists()
        ):
            issues.append(
                f"Package entry point not found: "
                f"'{source_root}/{self.project_package_name}/__main__.py'"
            )
        if not self.python_version_file_path.exists():
            issues.append(".python-version not found in the project root or workspace root.")
        if not (self.project_path / "tests").is_dir():
            issues.append("Tests directory not found: 'tests/'.")
        if self.arch not in self.linux.architectures:
            issues.append(
                f"Architecture '{self.arch}' is not in [linux] architectures "
                f"{self.linux.architectures}."
            )
        if self.script_dir_path.is_dir():
            known = {*SCRIPTS, PYRUNTIME_SCRIPT}
            for path in sorted(self.script_dir_path.iterdir()):
                if path.is_file() and path.suffix == ".sh" and path.name not in known:
                    issues.append(
                        f"Unknown script '{self.linux.script_dir}/{path.name}': the scripts a "
                        f"project may replace are {', '.join(sorted(known))}."
                    )
        if self.deployment_mode != "wheel_only" and not Compiler(self).license_files():
            logger.warning(
                "  [yellow]⚠[/yellow] No licence file ([project] license-files): the "
                "archive will carry only the licences of the bundled libraries."
            )
        issues.extend(self._check_internal_constraints())
        match_issues = self.validate_cython_modules()
        if match_issues:
            issues.append(
                "match/case is not fully supported yet in cython. "
                f"Concerned files: {', '.join(match_issues)}"
            )
        if issues:
            logger.error(
                f"[bold red]Project compliance check failed (Linux) — "
                f"{len(issues)} issue(s) must be resolved before building:[/bold red]"
            )
            for issue in issues:
                logger.error(f"  [red]✗[/red] {issue}")
            raise SystemExit(1)
        logger.info("  [green]✓[/green] Linux project compliance")


class LinuxPackager:
    """Lays out the Linux archive and writes the ``.tar.gz``."""

    def __init__(self, env: LinuxBuildEnvironment) -> None:
        """
        Initialize the packager.

        Parameters
        ----------
        env : LinuxBuildEnvironment
            The Linux build environment.
        """
        self.env = env

    def stage(self) -> Path:
        """
        Lay out the archive's directory in ``build/linux/<name>-<version>/``.

        Returns
        -------
        Path
            The staged directory, the root of the archive.

        Raises
        ------
        RuntimeError
            In ``pyinstaller`` mode, when the PyInstaller output is missing; in
            ``pyruntime`` mode, when the wheel is missing.
        """
        env = self.env
        root = env.archive_staging_dir_path
        safe_empty_dir(root)
        logger.info(f"[bold]Laying out the Linux archive in '{root}'...[/bold]")

        if env.deployment_mode == "pyinstaller":
            frozen = env.dist_exe_dir_path / "bin"
            if not (frozen / env.exe_name).is_file():
                raise RuntimeError(
                    f"The PyInstaller executable '{frozen / env.exe_name}' is missing: "
                    "run the build step first."
                )
            safe_copytree(frozen, root / "bin", dirs_exist_ok=True)
        elif env.deployment_mode == "pyruntime":
            self._stage_pyruntime(root)

        if env.examples_dir_path.is_dir():
            safe_copytree(env.examples_dir_path, root / "examples", dirs_exist_ok=True)
        copy_public_docs(env, root / "docs")
        self._licences(root)
        values = env.script_values()
        for name in SCRIPTS:
            script = root / name
            script.write_text(
                render(env.script_source(name), values), encoding="utf-8", newline="\n"
            )
        return root

    def _stage_pyruntime(self, root: Path) -> None:
        """
        Stage what ``install.sh`` needs to create the environment.

        ``bin/setup_pyruntime.sh``, ``bin/uv`` (the ``uv`` of the build machine,
        a Linux binary on a native build), ``.python-version``, and ``wheels/``
        with the project's wheel and those of its internal dependencies; with
        ``bundle_pyruntime`` also the wheels of every other dependency, for an
        offline install.
        """
        env = self.env
        bin_dir = root / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        script = bin_dir / PYRUNTIME_SCRIPT
        script.write_text(
            render(env.script_source(PYRUNTIME_SCRIPT), env.script_values()),
            encoding="utf-8",
            newline="\n",
        )
        safe_copy(env.python_version_file_path, root / ".python-version")
        uv = shutil.which("uv")
        if uv and sys.platform.startswith("linux"):
            safe_copy(Path(uv), bin_dir / "uv")
        else:
            logger.warning(
                "  No Linux uv to bundle: install.sh will need uv on the target machine."
            )

        wheels = root / "wheels"
        wheels.mkdir(parents=True, exist_ok=True)
        own = [w for w in linux_wheels(env.dist_wheels_dir_path) if _is_project_wheel(env, w)]
        if not own:
            raise RuntimeError(
                f"No Linux or pure wheel of {env.project_name} {env.version} in "
                f"'{env.dist_wheels_dir_path}': run the build step first."
            )
        for wheel in [*own, *linux_wheels(env.internal_wheels_dir_path)]:
            safe_copy(wheel, wheels / wheel.name)
        if env.linux.bundle_pyruntime:
            self._download_dependencies(wheels)

    def _download_dependencies(self, wheels: Path) -> None:
        """Download the wheels of every dependency into *wheels* (offline install)."""
        env = self.env
        uv = shutil.which("uv")
        if not uv:
            raise RuntimeError("uv not found in PATH: cannot bundle the dependency wheels.")
        python_version = env.python_version_file_path.read_text(encoding="utf-8").strip()
        logger.info("[bold]Downloading the wheels of the dependencies (offline install)...[/bold]")
        env.run_command(
            [
                uv,
                "tool",
                "run",
                "--python",
                python_version,
                "pip",
                "download",
                "--quiet",
                "--only-binary=:all:",
                "--dest",
                str(wheels),
                "--find-links",
                str(wheels),
                f"{env.requirement}=={env.version}",
            ],
            "Failed to download the dependency wheels",
        )

    def _licences(self, root: Path) -> None:
        """
        Copy the project's licence files to the root and those of the bundled
        libraries (from their ``.dist-info``) to ``licenses/<distribution>/``.
        """
        compiler = Compiler(self.env)
        for licence in compiler.license_files():
            target = root / licence.relative_to(self.env.project_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            safe_copy(licence, target)
        internal = root / "bin" / "_internal"
        if not internal.is_dir():
            return
        for dist_info in sorted(internal.glob("*.dist-info")):
            files = [p for p in dist_info.rglob("*") if p.is_file() and _is_licence(p, dist_info)]
            if not files:
                continue
            dist = dist_info.name.removesuffix(".dist-info").rsplit("-", 1)[0]
            for f in files:
                target = root / "licenses" / dist / f.relative_to(dist_info)
                target.parent.mkdir(parents=True, exist_ok=True)
                safe_copy(f, target)

    def archive(self, root: Path) -> Path:
        """
        Write ``<name>-<version>-linux-<arch>.tar.gz`` from the staged directory.

        Files are stored with Unix permissions: the scripts and the executables
        (``bin/``, ``*.so``) executable, everything else readable, so an archive
        made on Windows installs like one made on Linux.

        Parameters
        ----------
        root : Path
            The staged directory (``stage()``).

        Returns
        -------
        Path
            The archive.
        """
        target = self.env.archive_file_path
        target.parent.mkdir(parents=True, exist_ok=True)
        safe_unlink(target)
        executable_names = {*SCRIPTS, self.env.exe_name, PYRUNTIME_SCRIPT, "uv"}

        def mode(info: tarfile.TarInfo) -> tarfile.TarInfo:
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            name = Path(info.name).name
            if info.isdir() or name in executable_names or ".so" in Path(name).suffixes:
                info.mode = 0o755
            elif info.isfile():
                info.mode = 0o644
            return info

        logger.info(f"[bold]Writing '{target.name}'...[/bold]")
        with tarfile.open(target, "w:gz") as tar:
            tar.add(root, arcname=root.name, filter=mode)
        logger.info(f"  [green]✓[/green] Archive written to '{target}'")
        return target

    def build(self) -> None:
        """
        Package the build for Linux.

        In ``wheel_only`` mode only the documentation goes to ``artifacts/``; the
        other modes stage and write the archive.
        """
        if self.env.deployment_mode == "wheel_only":
            copy_public_docs(self.env, self.env.artifacts_dir_path / "documentation")
            return
        self.archive(self.stage())


def linux_wheels(directory: Path) -> list[Path]:
    """
    Return the wheels of *directory* that install on Linux: pure or Linux-tagged.

    ``dist/`` may hold the Windows wheels of the same version as well.
    """
    if not directory.is_dir():
        return []
    return sorted(
        w
        for w in directory.glob("*.whl")
        if w.name.endswith("-none-any.whl") or "linux" in w.name.rsplit("-", 1)[-1]
    )


def _is_project_wheel(env: BuildEnvironment, wheel: Path) -> bool:
    """Whether *wheel* is the project's own, of its current version."""
    dist = re.sub(r"[-_.]+", "_", env.project_name).lower()
    return wheel.name.lower().startswith(f"{dist}-{env.version}-".lower())


def _is_licence(path: Path, dist_info: Path) -> bool:
    """Whether a file of a ``.dist-info`` is a licence (``licenses/``, ``LICENSE*``, ``COPYING*``)."""
    rel = path.relative_to(dist_info)
    if rel.parts[0] in ("licenses", "license_files"):
        return True
    return path.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE"))


class LinuxBuilder(BaseBuilder):
    """
    Orchestrates the Linux build: the shared pipeline, then the archive.

    Parameters
    ----------
    project_path : Path
        The root directory of the project.
    verbose : bool, default False
        If True, enables verbose output.
    arch : str, optional
        The architecture built for; the host's by default.
    """

    def __init__(self, project_path: Path, verbose: bool = False, arch: str | None = None) -> None:
        env = LinuxBuildEnvironment(project_path, verbose, arch)
        super().__init__(env)
        self.env: LinuxBuildEnvironment = env
        self.doc_builder = DocumentationBuilder(self.env)
        self.compiler = Compiler(self.env)
        self.packager = LinuxPackager(self.env)

    def clean_linux(self) -> None:
        """
        Clean what a Linux build of this architecture made.

        The staging and PyInstaller directories, the archive's staging and
        ``artifacts/linux-<arch>/``. ``dist/`` keeps the wheels of other platforms:
        only the Linux wheels of this project are removed.
        """
        env = self.env
        logger.info(f"[bold]Cleaning Linux ({env.arch}) build artifacts...[/bold]")
        for path in (
            env.src_compiled_dir_path,
            env.internal_wheels_dir_path,
            env.build_dir_path / "pyinstaller",
            env.build_dir_path / "linux",
            env.linux_artifacts_dir_path,
        ):
            if path.exists():
                safe_rmtree(path)
        if env.build_dir_path.exists():
            for spec in env.build_dir_path.glob("*.spec"):
                safe_unlink(spec)
        if env.dist_dir_path.is_dir():
            for wheel in env.dist_dir_path.glob("*linux*.whl"):
                safe_unlink(wheel)
        for c_file in env.src_dir_path.rglob("*.c"):
            safe_unlink(c_file)

    def clean(self) -> None:
        """Clean before a Linux build (``clean_linux``)."""
        self.clean_linux()

    def build_docs(self) -> None:
        """Generate all documentation using the documentation builder."""
        self.doc_builder.build()

    def build_internal_deps(self) -> list[Path]:
        """Build the wheels of the internal workspace dependencies (for Linux)."""
        return build_internal_deps(
            self.env,
            lambda path: LinuxBuilder(path, verbose=self.env.verbose, arch=self.env.arch),
        )

    def _distribution_steps(self, require_sphinx: bool = False) -> list[tuple[str, Any]]:
        """The ordered steps of the Linux distribution build."""
        is_wheel_only = self.env.deployment_mode == "wheel_only"
        steps: list[tuple[str, Any]] = [
            ("Checking project compliance", lambda: self.env.check_compliance(require_exe=True)),
            (
                "Pre-flight checks",
                lambda: self.env.pre_flight_checks(
                    require_sphinx=require_sphinx,
                    require_c_compiler=self.env.needs_c_compiler,
                ),
            ),
            ("Cleaning build directories", self.clean),
        ]
        if not is_wheel_only and self.env.internal_closure():
            steps.append(("Building internal dependencies", self.build_internal_deps))
        steps.append(("Building distribution", self.compiler.build))
        steps.append(
            (
                "Distributing documentation" if is_wheel_only else "Building archive",
                self.packager.build,
            )
        )
        return steps

    def build_distribution(self) -> None:
        """Build the Linux distribution (no documentation build)."""
        for _description, step in self._distribution_steps():
            step()
        logger.info(f"Linux ({self.env.arch}) distribution build completed successfully!")

    def main(self) -> None:
        """Build the documentation and the Linux distribution."""
        steps = self._distribution_steps(require_sphinx=self.env.docs_dir_path.is_dir())
        if self.env.docs_dir_path.is_dir():
            steps.insert(3, ("Building documentation", self.build_docs))
        for _description, step in steps:
            step()
        logger.info("[bold green]✓ Build completed successfully[/bold green]")
