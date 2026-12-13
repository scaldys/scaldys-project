"""
The build pipeline shared by every platform.

``BuildEnvironment`` resolves the paths and the workspace dependencies of a build,
``Compiler`` stages the sources, compiles the declared modules with Cython, builds
the wheel and freezes the application with PyInstaller. The packagers of the
platforms (``scaldys_project.platforms``) turn the result into an installer or an
archive.
"""

import importlib.machinery
import json
import logging
import os
import re
import shutil
import sys
import tomllib
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from packaging.version import InvalidVersion, Version

from scaldys_project.common.base import BaseBuildEnvironment
from scaldys_project.common.config import LinuxConfig, WindowsConfig, load_config
from scaldys_project.common.utils import (
    safe_copy,
    safe_copytree,
    safe_empty_dir,
    safe_rename,
    safe_rmtree,
    safe_unlink,
)
from scaldys_project.common.workspace import Member

logger = logging.getLogger(__name__)

# Wheels built during this process, keyed by member directory.  One CLI run
# builds each workspace member at most once, even when several apps of an
# ``--all-packages`` build depend on it.
_BUILT_WHEELS: dict[Path, Path] = {}


def reset_built_wheels() -> None:
    """Forget the wheels built so far in this process (used by tests)."""
    _BUILT_WHEELS.clear()


# A TOML table header: [a.b] or [[a.b]], optionally followed by a comment.
_TOML_HEADER_RE = re.compile(r"^\s*(\[\[?)\s*([^\[\]]+?)\s*(\]\]?)\s*(?:#.*)?$")
# Quoted TOML strings, removed before counting brackets on a line.
_TOML_STRING_RE = re.compile(r'"(?:[^"\\]|\\.)*"|' + r"'[^']*'")


def _normalize_toml_key(key: str) -> str:
    """Return a dotted TOML key without whitespace around dots or quotes on parts."""
    parts = [part.strip().strip('"').strip("'") for part in key.split(".")]
    return ".".join(parts)


def _remove_toml_sections(text: str, *section_headers: str) -> str:
    """Return *text* with the named TOML table sections (and their keys) removed.

    Each *section_header* should be the bare header string, e.g.
    ``"tool.setuptools.packages.find"``.  A header also removes its dotted
    sub-tables (``"tool.uv.sources"`` removes ``[tool.uv.sources.x]``) and
    arrays of tables (``[[tool.uv.index]]``).  A section extends from its
    header line up to the next table header or the end of the file.  Lines
    inside a multi-line array that start with ``[`` are not mistaken for
    headers.
    """
    prefixes = [_normalize_toml_key(h) for h in section_headers]

    def is_removed(name: str) -> bool:
        return any(name == p or name.startswith(p + ".") for p in prefixes)

    out: list[str] = []
    skipping = False
    depth = 0  # open-bracket depth of a multi-line value
    for line in text.splitlines(keepends=True):
        if depth == 0:
            header = _TOML_HEADER_RE.match(line)
            if header and len(header.group(1)) == len(header.group(3)):
                skipping = is_removed(_normalize_toml_key(header.group(2)))
                if not skipping:
                    out.append(line)
                continue
        code = _TOML_STRING_RE.sub("", line).split("#", 1)[0]
        depth = max(
            0, depth + code.count("[") + code.count("{") - code.count("]") - code.count("}")
        )
        if not skipping:
            out.append(line)
    return "".join(out)


#: The compiled extensions, added to the package data of every staged wheel.
_EXTENSION_PATTERNS = ("*.pyd", "*.so")


def _staged_package_data(package_data: dict[str, list[str]]) -> str:
    """
    Return the ``[tool.setuptools.package-data]`` table of the staged ``pyproject.toml``.

    The project's own entries are kept (templates, translations, data files: a wheel
    without them is incomplete), and the compiled extensions are added to ``"*"``.

    Parameters
    ----------
    package_data : dict of str to list of str
        The project's ``[tool.setuptools.package-data]``, possibly empty.

    Returns
    -------
    str
        The TOML table, ending with a newline.
    """
    merged = {package: list(patterns) for package, patterns in package_data.items()}
    merged["*"] = list(dict.fromkeys([*merged.get("*", []), *_EXTENSION_PATTERNS]))
    lines = ["[tool.setuptools.package-data]"]
    # A JSON string is a valid TOML basic string.
    lines += [
        f"{json.dumps(package)} = {json.dumps(patterns)}" for package, patterns in merged.items()
    ]
    return "\n".join(lines) + "\n"


def _warn_unused_hooks(project_paths: list[Path]) -> None:
    """
    Warn about PyInstaller hooks left in ``packaging/hooks/``.

    The build no longer passes that folder to PyInstaller: hooks are found in
    the packages, through their ``pyinstaller40`` entry point ``hook-dirs``.

    Parameters
    ----------
    project_paths : list of Path
        The root folders of the project and of its internal dependencies.
    """
    for path in project_paths:
        hooks = sorted((path / "packaging" / "hooks").glob("*.py"))
        if hooks:
            logger.warning(
                "PyInstaller ignores the hooks in %s (%s): move them into the package, "
                "src/<package>/_pyinstaller/hooks/, and declare the folder with the "
                "pyinstaller40 entry point hook-dirs.",
                path / "packaging" / "hooks",
                ", ".join(h.name for h in hooks),
            )


def compiled_sources(compiled_path: Path) -> set[str]:
    """
    Return the ``.py`` files, relative to *compiled_path*, that were compiled there.

    A compiled module is a file with an extension suffix of the platform
    (``importlib.machinery.EXTENSION_SUFFIXES``: ``.pyd`` and ``.cp313-win_amd64.pyd``
    on Windows, ``.so`` and ``.cpython-313-x86_64-linux-gnu.so`` on Linux); its
    source is the ``.py`` of the same name, without the platform tag.
    """
    suffixes = {s.rsplit(".", 1)[-1] for s in importlib.machinery.EXTENSION_SUFFIXES}
    sources: set[str] = set()
    for path in compiled_path.rglob("*"):
        if path.is_file() and path.suffix.lstrip(".") in suffixes:
            rel = path.relative_to(compiled_path)
            sources.add(str(rel.with_name(rel.name.split(".")[0] + ".py")))
    return sources


class BuildEnvironment(BaseBuildEnvironment):
    """
    The build environment shared by every platform.

    Resolves the paths of the shared pipeline (staging, wheels, the PyInstaller
    output) and the internal workspace dependencies. A platform environment
    (``WindowsBuildEnvironment``, ``LinuxBuildEnvironment``) adds its tools, its
    packaging files and its compliance checks.
    """

    #: The platform whose section of ``scaldys-project.toml`` applies.
    platform_name: str = "windows"

    def __init__(self, project_path: Path, verbose: bool = False) -> None:
        """
        Initialize the build environment.

        Parameters
        ----------
        project_path : Path
            The root directory of the project.
        verbose : bool, default False
            If True, enables verbose output.
        """
        super().__init__(project_path, verbose)
        # The platform's exe_name ([windows] or [linux], else [app]).
        self.exe_name = self.platform_config.exe_name or self.project_name

        # PyInstaller: the script of the environment (Scripts\pyinstaller.exe on
        # Windows, bin/pyinstaller elsewhere), or the one on PATH.
        self.pyinstaller_exe_path = self._find_tool(
            "pyinstaller" + (".exe" if os.name == "nt" else ""), self.python_dir_path
        )

        self.src_compiled_dir_path = self.build_dir_path.joinpath("compiled")
        self.examples_dir_path = self.project_path.joinpath("examples")
        # The portable tree of the platform: each platform sets its own folder
        # (artifacts/windows-x86_64/portable, artifacts/linux-<arch>/portable).
        self.dist_exe_dir_path = self.artifacts_dir_path.joinpath("portable")
        self.dist_wheels_dir_path = self.dist_dir_path
        # Wheels of internal workspace dependencies, collected for the installer.
        # Not dist/: publish refuses more than one binary wheel there.
        self.internal_wheels_dir_path = self.build_dir_path.joinpath("internal_wheels")

    @property
    def platform_config(self) -> WindowsConfig | LinuxConfig:
        """The settings of the target platform, ``[app]`` already applied."""
        return self.config.platform(self.platform_name)

    @property
    def deployment_mode(self) -> str:
        """The deployment mode of the target platform (``pyinstaller``, ``pyruntime``, ``wheel_only``)."""
        return self.platform_config.deployment_mode

    @property
    def console(self) -> bool:
        """
        Whether the PyInstaller executable is a console application.

        ``[windows] console`` (else ``[app]``) on Windows; always ``True`` on
        Linux, where a GUI started from the desktop opens no terminal anyway.
        """
        config = self.platform_config
        return config.console if isinstance(config, WindowsConfig) else True

    def repair_wheel(self, wheel: Path) -> Path:
        """
        Make a freshly built wheel installable on other machines of the platform.

        Nothing on Windows: the wheel is returned as it is. The Linux environment
        runs ``auditwheel repair`` on a compiled wheel.

        Parameters
        ----------
        wheel : Path
            The wheel built in ``dist/``.

        Returns
        -------
        Path
            The wheel to use from now on.
        """
        return wheel

    @property
    def icon_file_path(self) -> Path | None:
        """The icon given to PyInstaller, or ``None`` when the platform has none."""
        return None

    def internal_closure(self) -> list[Member]:
        """
        Return the workspace members this project depends on, libraries first.

        Empty for a standalone project or a member without internal dependencies.
        The extras of ``[app] bundle_extras`` count: the members they need are
        bundled too.
        """
        member = self.workspace_member
        if self.workspace is None or member is None:
            return []
        extras = [e for e in self.config.app.bundle_extras if e in member.internal_extras]
        keys = self.workspace.internal_closure(member.name, extras)
        return [self.workspace.members[k] for k in keys]

    @property
    def needs_c_compiler(self) -> bool:
        """
        Whether the build compiles modules with Cython, so needs a C compiler.

        True when the project declares ``compiled_modules``, or, outside
        ``wheel_only`` mode, when one of the internal workspace dependencies it
        bundles does: their wheels are built (and compiled) with it.
        """
        if self.config.cython.compiled_modules:
            return True
        if self.deployment_mode == "wheel_only":
            return False
        root = self.workspace_root_path
        return any(
            load_config(member.path, root).cython.compiled_modules
            for member in self.internal_closure()
        )

    @property
    def requirement(self) -> str:
        """The project with its bundled extras, as ``pip`` installs it (``name[a,b]``)."""
        extras = self.config.app.bundle_extras
        return f"{self.project_name}[{','.join(extras)}]" if extras else self.project_name

    def _check_internal_constraints(self) -> list[str]:
        """
        Check the version constraints on internal workspace dependencies.

        A dependency without a constraint produces a warning.  A constraint that
        the dependency's current version does not satisfy is returned as an issue.
        """
        member = self.workspace_member
        issues: list[str] = []
        if self.workspace is None or member is None:
            if self.config.app.bundle_extras:
                issues.extend(self._check_bundle_extras(self._declared_extras()))
            return issues
        issues.extend(self._check_bundle_extras(member.internal_extras_names()))
        constrained = dict(member.internal_deps)
        for extra in self.config.app.bundle_extras:
            constrained.update(member.internal_extras.get(extra, {}))
        if not constrained:
            return issues
        for key, spec in constrained.items():
            dep = self.workspace.members[key]
            if spec is None:
                logger.warning(
                    f"  [yellow]\u26a0[/yellow] Internal dependency '{dep.name}' has no version "
                    f"constraint; consider '{dep.name}>={dep.version}'."
                )
                continue
            try:
                ok = spec.contains(Version(dep.version), prereleases=True)
            except InvalidVersion:
                ok = False
            if not ok:
                issues.append(
                    f"Internal dependency constraint '{dep.name}{spec}' is not met by the "
                    f"workspace version {dep.version!r}."
                )
        if not issues:
            logger.info("  [green]\u2713[/green] Internal workspace dependency constraints")
        return issues

    def _declared_extras(self) -> list[str]:
        """The extras of ``[project.optional-dependencies]`` of the project."""
        with open(self.project_path / "pyproject.toml", "rb") as f:
            project = tomllib.load(f).get("project", {})
        return list(project.get("optional-dependencies", {}))

    def _check_bundle_extras(self, declared: list[str]) -> list[str]:
        """Return an issue per extra of ``[app] bundle_extras`` the project does not declare."""
        return [
            f"[app] bundle_extras names '{extra}', which is not an extra of the project "
            f"([project.optional-dependencies]: {', '.join(declared) or 'none'})."
            for extra in self.config.app.bundle_extras
            if extra not in declared
        ]


class Compiler:
    """Handles staging, Cython compilation, the wheel and PyInstaller bundling."""

    def __init__(self, env: BuildEnvironment) -> None:
        """
        Initialize the compiler.

        Parameters
        ----------
        env : BuildEnvironment
            The build environment of the target platform.
        """
        self.env = env

    def run_cython(self) -> None:
        """
        Stage source files and optionally compile selected modules with Cython.

        If ``scaldys-project.toml`` declares no ``compiled_modules``, the Cython step
        is skipped and all source files are staged as-is.

        Raises
        ------
        RuntimeError
            If the Cython build command fails.
        """
        logger.info("[bold]Running Cython compilation stage...[/bold]")
        src_path = self.env.src_dir_path
        compiled_path = self.env.src_compiled_dir_path

        # 1. Clean and prepare staging directory
        safe_empty_dir(compiled_path)

        compiled_py_files: set[str] = set()

        # 2. Run Cython compilation if modules are declared in scaldys-project.toml
        if self.env.config.cython.compiled_modules:
            # Pre-flight check: match/case not supported (PEP 634)
            match_issues = self.env.validate_cython_modules()
            if match_issues:
                logger.info(
                    "[bold yellow]match/case is not fully supported yet in cython[/bold yellow]. Replace it with an equivalent if-elif-else structure."
                )
                for issue in match_issues:
                    logger.info(f"  [yellow]\u25ba[/yellow] Concerned file: {issue}")
                raise RuntimeError(
                    "Cython compilation aborted due to unsupported syntax (match/case)."
                )

            logger.info("  [green]\u25ba[/green] Compiling modules with Cython...")
            self.env.run_command(
                self.cython_command(), "Error running Cython build", cwd=self.env.project_path
            )

            # 3. Identify which modules were compiled (.pyd on Windows, .so
            #    elsewhere) so their .py source files are excluded from the
            #    staging copy below.
            compiled_py_files = compiled_sources(compiled_path)
        else:
            logger.info(
                "  [green]\u25ba[/green] No compiled_modules declared. Staging source files only."
            )

        # 4. Copy remaining source files from src to the staging area.
        #    Excludes .py files already present as .pyd and common build artefacts.
        def ignore_logic(directory: str | Path, contents: list[str]) -> Iterable[str]:
            ignored = []
            dir_path = Path(directory)
            try:
                rel_dir = dir_path.relative_to(src_path)
            except ValueError:
                return []

            for name in contents:
                full_rel_path = rel_dir.joinpath(name)
                # Ignore common junk and build artifacts
                if (
                    name == "__pycache__"
                    or name.endswith((".pyc", ".pyo", ".c", ".html", ".obj", ".lib", ".exp", ".o"))
                    or str(full_rel_path) in compiled_py_files
                ):
                    ignored.append(name)
            return ignored

        logger.info("  [green]\u25ba[/green] Collecting remaining source files to staging area...")
        safe_copytree(src_path, compiled_path, ignore=ignore_logic, dirs_exist_ok=True)

        # 5. Clean up .c files generated by Cython in the source tree.
        if self.env.config.cython.compiled_modules:
            logger.info("  [green]\u25ba[/green] Cleaning up lingering .c files in src...")
            for c_file in src_path.rglob("*.c"):
                safe_unlink(c_file)

    def cython_command(self) -> list[str]:
        """
        Return the command that compiles the declared modules into the staging area.

        ``-P`` keeps the working directory off ``sys.path``. On Windows the
        extensions are built with MSVC (``--compiler=msvc``); elsewhere with the
        platform's default compiler (gcc or clang).
        """
        cmd = [
            str(self.env.python_exe_path),
            "-P",
            "-m",
            "scaldys_project.common.compile_runner",
            "build_ext",
            "--build-lib",
            str(self.env.src_compiled_dir_path),
        ]
        if sys.platform == "win32":
            cmd.append("--compiler=msvc")
        return cmd

    def run_pyinstaller(self) -> None:
        """
        Run PyInstaller to bundle the staged sources into a standalone executable.

        Notes
        -----
        UPX compression is disabled (``--noupx``) because UPX-packed binaries
        trigger false-positive detections in some Windows antivirus products.

        No ``--additional-hooks-dir`` is passed: a project ships its PyInstaller
        hooks in its package (``src/<package>/_pyinstaller/hooks/``) and declares
        the folder with the ``pyinstaller40`` entry point ``hook-dirs``, which
        PyInstaller reads from every installed distribution. A hook left in
        ``packaging/hooks/`` is no longer used: a warning names it.

        Raises
        ------
        RuntimeError
            If the PyInstaller command fails.
        """
        logger.info("[bold]Running PyInstaller...[/bold]")

        entry_point = self.env.src_compiled_dir_path.joinpath(
            f"{self.env.project_package_name}", "__main__.py"
        )
        # Internal workspace dependencies: their staged build/compiled/ trees go
        # ahead of the app's own on the search path, so PyInstaller picks the
        # staged (possibly Cython-compiled) copy over the editable install.
        closure = self.env.internal_closure()
        dep_paths: list[str] = []
        for dep in closure:
            dep_paths += ["--paths", str(dep.path / "build" / "compiled")]

        cmd = [
            str(self.env.pyinstaller_exe_path),
            "--noconfirm",
            "--clean",
            "--onedir",
            "--console" if self.env.console else "--windowed",
            "--name",
            self.env.exe_name,
            *dep_paths,
            "--paths",
            str(self.env.src_compiled_dir_path),
            "--distpath",
            str(self.env.dist_exe_dir_path),
            "--workpath",
            str(self.env.build_dir_path.joinpath("pyinstaller")),
            "--specpath",
            str(self.env.build_dir_path),
            "--collect-submodules",
            self.env.project_package_name,
            "--noupx",  # UPX disabled: causes false-positive AV detections on some systems
        ]

        _warn_unused_hooks([self.env.project_path, *(dep.path for dep in closure)])

        for dep in closure:
            # Plugins load through entry points, which PyInstaller's analysis
            # cannot follow: collect every submodule, and copy the dist-info so
            # importlib.metadata.entry_points() and version() work when frozen.
            cmd.extend(["--collect-submodules", dep.package_name])
            cmd.extend(["--copy-metadata", dep.name])

        icon = self.env.icon_file_path
        if icon is not None and icon.exists():
            cmd.extend(["--icon", str(icon)])

        cmd.append(str(entry_point))

        self.env.run_command(cmd, "Error running PyInstaller", cwd=self.env.project_path)

        # Post-build: Rename the application directory to 'bin' for a cleaner
        # distribution structure.
        pkg_dir = self.env.dist_exe_dir_path.joinpath(self.env.exe_name)
        bin_dir = self.env.dist_exe_dir_path.joinpath("bin")
        if pkg_dir.exists():
            safe_rmtree(bin_dir)
            safe_rename(pkg_dir, bin_dir)

    def _build_wheel(self) -> Path:
        """
        Build a distribution wheel from the compiled staging area.

        Copies ``pyproject.toml`` into ``build/compiled/`` so that setuptools
        can discover the package (which is at the root of the staging tree,
        not under ``src/``), then runs ``uv build --wheel``.  The resulting
        ``.whl`` file — containing the compiled ``.pyd`` extensions but no
        Python source files — is written to ``dist/``.

        In ``pyinstaller`` mode this wheel is available for users who manage
        their own virtual environments.  In ``pyruntime`` mode the packager
        additionally stages it into the portable tree's ``wheels/`` so that Inno
        Setup includes it in the installer and ``setup_pyruntime.ps1`` can
        install it into the PythonRuntime via ``uv pip install --find-links``.

        The staged ``pyproject.toml`` has its uv-only tables
        (``tool.uv.sources``, ``tool.uv.workspace``, ``tool.uv.index``)
        removed and the build runs with ``--no-sources``, so a workspace
        member builds exactly like a standalone project.

        Returns
        -------
        Path
            The wheel that was built.

        Raises
        ------
        RuntimeError
            If ``uv`` is not found or the build command fails.
        """
        uv_exe = shutil.which("uv")
        if not uv_exe:
            raise RuntimeError("uv not found in PATH. Cannot build the distribution wheel.")

        compiled_path = self.env.src_compiled_dir_path
        wheels_dir = self.env.dist_wheels_dir_path
        wheels_dir.mkdir(parents=True, exist_ok=True)

        # Place pyproject.toml alongside the compiled package so that the build
        # backend (setuptools) can discover it in the flat layout of build/compiled/.
        dest_pyproject = compiled_path / "pyproject.toml"
        safe_copy(self.env.project_path / "pyproject.toml", dest_pyproject)

        # Copy the readme file referenced in pyproject.toml so that setuptools
        # can embed its contents as the package description when building the wheel.
        # Without this, setuptools silently omits the description and PyPI shows
        # "The author of this package has not provided a project description".
        with open(self.env.project_path / "pyproject.toml", "rb") as _f:
            _pyproject_meta = tomllib.load(_f)
        _readme = _pyproject_meta.get("project", {}).get("readme")
        if isinstance(_readme, str) and _readme:
            _readme_src = self.env.project_path / _readme
            if _readme_src.exists():
                safe_copy(_readme_src, compiled_path / _readme)
        elif isinstance(_readme, dict) and _readme.get("file"):
            _readme_src = self.env.project_path / _readme["file"]
            if _readme_src.exists():
                safe_copy(_readme_src, compiled_path / _readme["file"])

        # Copy the license files: setuptools resolves [project] license-files
        # globs (and a legacy license = {file = ...}) relative to the staged
        # pyproject.toml, and fails or omits them when they are missing.
        for _license_file in self._license_files(_pyproject_meta.get("project", {})):
            _license_dest = compiled_path / _license_file.relative_to(self.env.project_path)
            _license_dest.parent.mkdir(parents=True, exist_ok=True)
            safe_copy(_license_file, _license_dest)

        # Restrict setuptools package discovery to the project package only.
        # build/compiled/ may hold other folders alongside the package directory,
        # and setuptools flat-layout auto-discovery refuses to proceed when it
        # finds more than one top-level package.
        #
        # Strip any existing copies of these sections before appending so that we
        # don't produce duplicate TOML table headers when the source pyproject.toml
        # already defines them (which would cause a parse error).
        text = dest_pyproject.read_text(encoding="utf-8")
        text = _remove_toml_sections(
            text,
            "tool.setuptools.packages.find",
            "tool.setuptools.package-data",
            # uv-only tables: workspace sources cannot resolve from build/compiled/.
            "tool.uv.sources",
            "tool.uv.workspace",
            "tool.uv.index",
        )
        # The package data of the project (templates, translations, data files) is
        # kept: the compiled extensions are added to it, not put in its place.
        package_data = _pyproject_meta.get("tool", {}).get("setuptools", {}).get("package-data", {})
        text = text.rstrip() + (
            "\n\n"
            "[tool.setuptools.packages.find]\n"
            f'include = ["{self.env.project_package_name}*"]\n'
            "\n" + _staged_package_data(package_data)
        )
        dest_pyproject.write_text(text, encoding="utf-8")

        # Write a setup.py that forces setuptools to tag the wheel as platform-specific.
        # Without this, setuptools sees no ext_modules being compiled at build time
        # (the .pyd is pre-built) and falls back to the pure-Python tag py3-none-any,
        # which is incorrect for a wheel containing compiled extensions.
        # Only inject this when compiled_modules are declared; a pure-Python build
        # must produce the standard py3-none-any tag.
        setup_py = compiled_path / "setup.py"
        if self.env.config.cython.compiled_modules:
            setup_py.write_text(
                "from setuptools import setup\n"
                "from setuptools.dist import Distribution\n\n"
                "class BinaryDistribution(Distribution):\n"
                "    def has_ext_modules(self):\n"
                "        return True\n\n"
                "setup(distclass=BinaryDistribution)\n",
                encoding="utf-8",
            )
        else:
            # Ensure no stale setup.py from a previous build forces a binary tag.
            safe_unlink(setup_py)

        logger.info("[bold]Building distribution wheel from compiled sources...[/bold]")
        self.env.run_command(
            [uv_exe, "build", "--wheel", "--no-sources", "--out-dir", str(wheels_dir)],
            "Failed to build the distribution wheel",
            cwd=compiled_path,
        )
        logger.info(f"  [green]\u2713[/green] Wheel written to '{wheels_dir}'")
        # A platform may check and retag the wheel (auditwheel on Linux).
        return self.env.repair_wheel(self._find_wheel(wheels_dir))

    def license_files(self) -> list[Path]:
        """
        Return the project's licence files, as its ``pyproject.toml`` names them.

        Returns
        -------
        list of Path
            The files of ``[project] license-files`` (globs) and of a legacy
            ``license = {file = ...}``, inside the project, without duplicates.
        """
        with open(self.env.project_path / "pyproject.toml", "rb") as f:
            project = tomllib.load(f).get("project", {})
        return self._license_files(project)

    def _license_files(self, project: dict[str, Any]) -> list[Path]:
        """Return the files that ``[project] license-files`` (or ``license.file``) names."""
        root = self.env.project_path
        files: list[Path] = []
        for pattern in project.get("license-files", []) or []:
            files.extend(p for p in sorted(root.glob(pattern)) if p.is_file())
        license_meta = project.get("license")
        if isinstance(license_meta, dict) and license_meta.get("file"):
            candidate = root / license_meta["file"]
            if candidate.is_file():
                files.append(candidate)
        unique: list[Path] = []
        for f in files:
            if f not in unique and f.resolve().is_relative_to(root):
                unique.append(f)
        return unique

    def _find_wheel(self, wheels_dir: Path) -> Path:
        """Return the newest wheel for this project's name and version in *wheels_dir*."""
        dist_name = re.sub(r"[-_.]+", "_", self.env.project_name).lower()
        try:
            version = str(Version(self.env.version))
        except InvalidVersion:
            version = self.env.version
        prefix = f"{dist_name}-{version}-".lower()
        matches = [w for w in wheels_dir.glob("*.whl") if w.name.lower().startswith(prefix)]
        if not matches:
            raise RuntimeError(f"No wheel for {self.env.project_name} found in '{wheels_dir}'.")
        return max(matches, key=lambda w: w.stat().st_mtime)

    def build(self) -> None:
        """
        Execute the compilation and bundling pipeline.

        In ``pyinstaller`` mode: Cython → PyInstaller → wheel.
        In ``pyruntime`` mode: Cython → wheel only (no PyInstaller).
        """
        self.run_cython()
        if self.env.deployment_mode == "pyinstaller":
            self.run_pyinstaller()
        wheel = self._build_wheel()
        # An app built later in this run reuses this wheel instead of rebuilding it.
        _BUILT_WHEELS[self.env.project_path] = wheel


#: The files of a Sphinx HTML build that a reader does not need: the sources of the
#: pages, the inventory for intersphinx, the build information, and the cache of the
#: parsed documents (``.doctrees``, written into the HTML folder when sphinx-build
#: gets no ``-d``: most of the size of a built guide).
SPHINX_BUILD_FILES = ("_sources", "objects.inv", ".buildinfo", ".doctrees")


def strip_sphinx_build_files(folder: Path) -> None:
    """
    Remove the `SPHINX_BUILD_FILES` from a copy of a built guide.

    Parameters
    ----------
    folder : Path
        The copied HTML folder of a guide.
    """
    for name in SPHINX_BUILD_FILES:
        p = folder / name
        if p.is_dir():
            safe_rmtree(p)
        elif p.exists():
            safe_unlink(p)


def copy_public_docs(env: BuildEnvironment, dest_root: Path) -> list[Path]:
    """
    Copy the built HTML of the ``public_doc_dirs`` to ``dest_root/<dir>``.

    The Sphinx files a reader does not need (`SPHINX_BUILD_FILES`: ``_sources``,
    ``objects.inv``, ``.buildinfo``, ``.doctrees``) are left out. A ``public_doc_dir`` that is not built is skipped
    with a warning.

    Parameters
    ----------
    env : BuildEnvironment
        The build environment (its ``build/<dir>/html``).
    dest_root : Path
        The directory that receives one subdirectory per public doc dir.

    Returns
    -------
    list of Path
        The directories written.
    """
    written: list[Path] = []
    for dir_name in env.config.docs.public_doc_dirs:
        help_src = env.build_dir_path.joinpath(dir_name, "html")
        if not help_src.is_dir():
            logger.warning(
                f"Built HTML for public_doc_dir '{dir_name}' not found at '{help_src}'. Skipping."
            )
            continue
        dest = dest_root / dir_name
        safe_empty_dir(dest)
        safe_copytree(help_src, dest, dirs_exist_ok=True)
        strip_sphinx_build_files(dest)
        written.append(dest)
    return written


def build_internal_deps(env: BuildEnvironment, builder_for: Callable[[Path], Any]) -> list[Path]:
    """
    Build the wheels of a project's internal workspace dependencies.

    For every member in the project's internal closure (libraries first), runs
    that member's own ``clean``, Cython staging and wheel build, so its own
    ``compiled_modules`` apply, then copies the wheel into the project's
    ``build/internal_wheels/``. Each member is built at most once per process.
    Its ``build/compiled/`` tree is what PyInstaller bundles via ``--paths``.

    Parameters
    ----------
    env : BuildEnvironment
        The environment of the application.
    builder_for : callable
        Returns the builder of a member's path (of the same platform): an object
        with ``clean()`` and a ``compiler`` (``Compiler``).

    Returns
    -------
    list of Path
        The collected wheels in ``build/internal_wheels/``.
    """
    closure = env.internal_closure()
    if not closure:
        return []

    logger.info("[bold]Building internal workspace dependencies...[/bold]")
    dest_dir = env.internal_wheels_dir_path
    safe_empty_dir(dest_dir)
    collected: list[Path] = []
    for member in closure:
        wheel = _BUILT_WHEELS.get(member.path)
        if wheel is not None and wheel.exists():
            logger.info(f"  [green]\u25ba[/green] {member.name}: reusing '{wheel.name}'")
        else:
            logger.info(f"  [green]\u25ba[/green] {member.name}: building wheel")
            dep = builder_for(member.path)
            dep.clean()
            dep.compiler.run_cython()
            wheel = dep.compiler._build_wheel()
            _BUILT_WHEELS[member.path] = wheel
        target = dest_dir / wheel.name
        safe_copy(wheel, target)
        collected.append(target)
    logger.info(f"  [green]\u2713[/green] Internal wheels collected in '{dest_dir}'")
    return collected
