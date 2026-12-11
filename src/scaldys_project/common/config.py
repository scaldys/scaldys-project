"""
Build configuration loader for scaldys-project.

Reads project-specific build settings from ``scaldys-project.toml`` in the project root.
The file is required: without it :func:`load_config` raises
:class:`ConfigNotFoundError`, as scaldys-project would otherwise build with settings
nobody chose.  ``deployment_mode`` is required too, in ``[app]`` or in each of
``[windows]`` and ``[linux]``.  Any other missing key or section takes its default.

In a uv workspace, the workspace root's ``scaldys-project.toml`` provides
defaults that the member's file is merged over (see :func:`load_config`); a
member may rely on the root's file alone.

Example ``scaldys-project.toml``::

    [cython]
    compiled_modules = [
        "myapp.core.engine",   # performance-critical
        "myapp.core.crypto",   # obfuscation
    ]

    [app]                            # defaults for every platform
    deployment_mode = "pyinstaller"  # or "pyruntime", "wheel_only" (the default)
    exe_name = "myapp"
    console = false                  # a GUI: no console window (Windows)

    [windows]                        # its keys win over [app]
    script_dir = "packaging/windows"

    [linux]                          # its keys win over [app]
    script_dir = "packaging/linux"
    architectures = ["x86_64", "aarch64"]

    [docs]
    public_doc_dirs = ["manual"]

    [ci]                             # read from the workspace root only
    typecheck_platforms = ["windows", "linux", "macos"]
"""

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CONFIG_FILE_NAME = "scaldys-project.toml"
DEPLOYMENT_MODES = ("pyinstaller", "pyruntime", "wheel_only")
LINUX_ARCHITECTURES = ("x86_64", "aarch64")
LINUX_ARCHIVES = ("tar.gz",)
#: The sections of ``scaldys-project.toml``, in the order they are documented.
SECTIONS = ("app", "cython", "windows", "linux", "docs", "format", "ci")
#: The workspace-wide sections: in a uv workspace, read from the root's file only.
WORKSPACE_SECTIONS = ("format", "ci")
#: The platforms ``ci typecheck`` can check the code for (``[ci] typecheck_platforms``).
TYPECHECK_PLATFORMS = ("windows", "linux", "macos")
#: The keys of a platform section that fall back to ``[app]``.
APP_KEYS = ("deployment_mode", "bundle_pyruntime", "exe_name", "console")


class ConfigError(RuntimeError):
    """Raised when ``scaldys-project.toml`` is missing or holds an invalid setting."""


class ConfigNotFoundError(ConfigError):
    """
    Raised when a project has no ``scaldys-project.toml``.

    Attributes
    ----------
    project_path : Path
        The project that has no file.
    workspace_root : Path or None
        The root of its uv workspace, whose file a member may use, or ``None``.
    """

    def __init__(self, project_path: Path, workspace_root: Path | None = None) -> None:
        self.project_path = project_path
        self.workspace_root = workspace_root
        places = [str(project_path)]
        if workspace_root is not None:
            places.append(f"the workspace root {workspace_root}")
        super().__init__(f"No {CONFIG_FILE_NAME} found in {' or '.join(places)}.")


@dataclass
class CythonConfig:
    """
    Cython compilation settings.

    Attributes
    ----------
    compiled_modules : list of str
        Dotted module paths to compile with Cython (e.g. ``"myapp.core.engine"``).
        An empty list disables Cython; source files are staged as-is for PyInstaller.
    source_root : str
        Directory (relative to project root) containing Python source packages.
        Defaults to ``"src"``.
    """

    compiled_modules: list[str] = field(default_factory=list)
    source_root: str = "src"


@dataclass
class WindowsConfig:
    """
    Windows packaging settings.

    Attributes
    ----------
    script_dir : str
        Directory (relative to project root) containing Windows packaging files:
        the Inno Setup script (``.iss``), launcher scripts (``.bat``, ``.ps1``),
        and application icon (``.ico``).  Defaults to ``"packaging/windows"``.
    deployment_mode : str
        Controls how the application is packaged for end-user distribution.

        ``"pyinstaller"`` — the application is bundled into a
        standalone executable using PyInstaller.  No Python runtime is deployed
        alongside it.  A binary wheel is still built and placed in
        ``dist/`` for users who manage their own virtual environments.

        ``"pyruntime"`` — PyInstaller is skipped entirely.  Instead a binary
        wheel is built and the Inno Setup installer deploys a managed Python
        virtual environment (``PythonRuntime``) into the installation directory.
        The launcher scripts activate that environment rather than calling a
        frozen executable.  Use this mode when the application needs to
        coexist with tools such as Quarto that require a real Python interpreter.

        ``"wheel_only"`` (default) — Neither PyInstaller nor Inno Setup is used.  A
        binary wheel is built and placed in ``dist/``.  No installer is
        produced.  Use this mode when end users install the application into
        their own Python environment via ``pip``/``uv pip install``.
    bundle_pyruntime : bool
        Only meaningful when ``deployment_mode = "pyruntime"``.

        When ``True``, the packager uses the bundled ``uv.exe`` to pre-build the
        ``PythonRuntime`` virtual environment at ``artifacts/windows-x86_64/pyruntime/`` and passes
        its path to Inno Setup via the ``/DPythonRuntimeDir`` preprocessor
        define.  The resulting ``setup.exe`` is an *offline* installer — no
        internet connection is needed at install time.

        When ``False`` (default), ``uv.exe`` is still bundled in ``bin/`` but
        the environment is created *online* by ``setup_pyruntime.ps1``
        during installation.
    exe_name : str or None
        Base name (without ``.exe``) of the executable produced by PyInstaller
        in ``pyinstaller`` mode.  ``None`` (default) uses the ``[project] name``
        from ``pyproject.toml``.  Set it when the command-line name differs
        from the distribution name (e.g. distribution ``trill-py``, command
        ``trill``).  Packaging file names (``.iss``, launchers, ``.ico``) are
        not affected and keep using the project name.
    console : bool
        Whether the executable produced by PyInstaller in ``pyinstaller`` mode
        is a console application (``--console``, the default) or a windowed one
        (``--windowed``): a GUI application whose start opens no console
        window. A windowed executable has no ``stdout`` or ``stderr``.
    """

    script_dir: str = "packaging/windows"
    deployment_mode: str = "wheel_only"
    bundle_pyruntime: bool = False
    exe_name: str | None = None
    console: bool = True


@dataclass
class AppConfig:
    """
    Platform-neutral application settings: the defaults of every platform section.

    A key of ``[windows]`` or ``[linux]`` wins over the same key of ``[app]``; a
    project with only ``[windows]`` behaves as before ``[app]`` existed.

    Attributes
    ----------
    deployment_mode : str or None
        ``"pyinstaller"``, ``"pyruntime"`` or ``"wheel_only"``; see
        :class:`WindowsConfig`. ``None``: not set.
    bundle_pyruntime : bool or None
        See :class:`WindowsConfig`. ``None``: not set.
    exe_name : str or None
        Base name of the executable produced by PyInstaller (no ``.exe``).
        ``None``: the ``[project] name``.
    console : bool or None
        See :class:`WindowsConfig`; Linux ignores it. ``None``: not set.
    bundle_extras : list of str
        Extras of the project (``[project.optional-dependencies]``) that the
        application bundles, on every platform: the workspace members they need
        are built and frozen with it, and ``pyruntime`` installs
        ``<name>[<extras>]``. Empty (default): the dependencies only.
    """

    deployment_mode: str | None = None
    bundle_pyruntime: bool | None = None
    exe_name: str | None = None
    console: bool | None = None
    bundle_extras: list[str] = field(default_factory=list)


@dataclass
class LinuxConfig:
    """
    Linux packaging settings.

    Attributes
    ----------
    script_dir : str
        Directory (relative to the project root) with the project's own
        ``install.sh``, ``uninstall.sh`` and launcher, which replace the templates
        of scaldys-project. Defaults to ``"packaging/linux"``; the directory is
        optional.
    deployment_mode : str
        As in :class:`WindowsConfig`: ``"pyinstaller"`` archives the frozen
        executable, ``"pyruntime"`` archives the wheels and ``install.sh`` creates
        the environment, ``"wheel_only"`` (default) builds the wheel only.
    bundle_pyruntime : bool
        In ``pyruntime`` mode, bundle the wheels of every dependency so that
        ``install.sh`` installs offline.
    exe_name : str or None
        Name of the command (the PyInstaller executable or the launcher).
        ``None``: the ``[project] name``.
    archive : str
        The archive format: ``"tar.gz"`` (``.deb`` and ``.rpm`` may follow).
    architectures : list of str
        The architectures built by ``build platforms`` and checked by ``check``:
        ``"x86_64"`` and/or ``"aarch64"``.
    manylinux : str
        The glibc baseline of the build image, ``"2_28"`` for
        ``quay.io/pypa/manylinux_2_28_<arch>``; the wheels are tagged with it.
    """

    script_dir: str = "packaging/linux"
    deployment_mode: str = "wheel_only"
    bundle_pyruntime: bool = False
    exe_name: str | None = None
    archive: str = "tar.gz"
    architectures: list[str] = field(default_factory=lambda: list(LINUX_ARCHITECTURES))
    manylinux: str = "2_28"


@dataclass
class DocsConfig:
    """
    Documentation build settings.

    Attributes
    ----------
    public_doc_dirs : list of str
        Subdirectory names under ``docs/`` whose built HTML output is copied
        into distribution artifacts (PyInstaller dist + Inno Setup).
        An empty list means no documentation is distributed.
    """

    public_doc_dirs: list[str] = field(default_factory=list)


@dataclass
class FormatConfig:
    """
    Markdown and code formatting settings.

    Attributes
    ----------
    markdown_targets : list of str or None
        List of files and directories to format with mdformat.
        If None (default), auto-discovery applies (README.md + MkDocs docs).
        If empty list [], no markdown files are formatted.
    """

    markdown_targets: list[str] | None = None


@dataclass
class CiConfig:
    """
    Settings of the CI checks (``scaldys-project ci``).

    In a uv workspace, ``[ci]`` is workspace-wide: it is read from the
    workspace root's ``scaldys-project.toml`` only.

    Attributes
    ----------
    typecheck_platforms : list of str or None
        The platforms ``ci typecheck`` checks the code for, with pyright's
        ``--pythonplatform``: ``"windows"``, ``"linux"`` and/or ``"macos"``.
        pyright evaluates ``sys.platform`` and ``os.name`` checks as that
        platform would, on any computer.  ``None`` (default): the platform
        scaldys-project runs on, and every platform with a ``[windows]`` or
        ``[linux]`` section in a ``scaldys-project.toml`` of the project (of
        the workspace root or a member).
    """

    typecheck_platforms: list[str] | None = None


@dataclass
class BuildConfig:
    """
    Complete build configuration for a consuming project.

    Populated from ``scaldys-project.toml``; any missing section uses its defaults,
    except ``deployment_mode``, which the file must set.
    """

    cython: CythonConfig = field(default_factory=CythonConfig)
    app: AppConfig = field(default_factory=AppConfig)
    windows: WindowsConfig = field(default_factory=WindowsConfig)
    linux: LinuxConfig = field(default_factory=LinuxConfig)
    docs: DocsConfig = field(default_factory=DocsConfig)
    format: FormatConfig = field(default_factory=FormatConfig)
    ci: CiConfig = field(default_factory=CiConfig)

    def platform(self, name: str) -> WindowsConfig | LinuxConfig:
        """
        Return the settings of a platform, ``[app]`` already applied.

        Parameters
        ----------
        name : str
            ``"windows"`` or ``"linux"``.

        Raises
        ------
        ValueError
            For another platform.
        """
        if name == "windows":
            return self.windows
        if name == "linux":
            return self.linux
        raise ValueError(f"No packaging settings for the platform {name!r}.")


def _read_toml(config_file: Path) -> dict:
    """Read *config_file*; an absent file reads as an empty table."""
    if not config_file.exists():
        return {}
    try:
        with open(config_file, "rb") as f:
            return tomllib.load(f)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{config_file}: malformed TOML — {exc}") from exc


def _merge_config(root_data: dict, member_data: dict) -> dict:
    """
    Merge a member's configuration over the workspace root defaults.

    Each section is merged key by key: a key set in the member wins, any other
    key comes from the root.  The workspace-wide sections (``[format]``,
    ``[ci]``) are always taken from the root.
    """
    merged: dict = {}
    for section in set(root_data) | set(member_data):
        if section in WORKSPACE_SECTIONS:
            continue
        root_section = root_data.get(section, {})
        member_section = member_data.get(section, {})
        if isinstance(root_section, dict) and isinstance(member_section, dict):
            merged[section] = {**root_section, **member_section}
        else:
            merged[section] = member_data.get(section, root_section)
    for section in WORKSPACE_SECTIONS:
        if section in root_data:
            merged[section] = root_data[section]
    return merged


@dataclass
class ConfigData:
    """
    The raw tables of the configuration of a project, before defaults apply.

    Attributes
    ----------
    file : Path
        The file named in error messages: the project's own, else the
        workspace root's.
    own_file : Path or None
        The project's own ``scaldys-project.toml``, if it exists.
    root_file : Path or None
        The workspace root's file, for a member of a uv workspace, if it exists.
    own : dict
        The tables of the project's own file.
    root : dict
        The tables of the workspace root's file.
    merged : dict
        The tables that apply: *own* merged over *root*.
    member : bool
        Whether the project is a member of a uv workspace other than its root:
        its workspace-wide sections (``[format]``, ``[ci]``) are the root's.
    """

    file: Path
    own_file: Path | None
    root_file: Path | None
    own: dict
    root: dict
    merged: dict
    member: bool = False


def _member_root(project_path: Path, workspace_root: Path | None) -> Path | None:
    """The workspace root whose file a member falls back to, else ``None``."""
    if workspace_root is None or workspace_root.resolve() == project_path.resolve():
        return None
    return workspace_root


def read_config_data(project_path: Path, workspace_root: Path | None = None) -> ConfigData:
    """
    Read the ``scaldys-project.toml`` files that apply to a project.

    Parameters
    ----------
    project_path : Path
        Root directory of the project.
    workspace_root : Path, optional
        Root of the uv workspace that *project_path* belongs to.

    Returns
    -------
    ConfigData
        The tables of the files, and the merged tables that apply.

    Raises
    ------
    ConfigNotFoundError
        If neither the project nor (for a member) the workspace root has a file.
    ConfigError
        If a file is not valid TOML.
    """
    own_file = project_path / CONFIG_FILE_NAME
    root = _member_root(project_path, workspace_root)
    root_file = root / CONFIG_FILE_NAME if root is not None else None
    own_exists = own_file.is_file()
    root_exists = root_file is not None and root_file.is_file()
    if not own_exists and not root_exists:
        raise ConfigNotFoundError(project_path, root)
    own = _read_toml(own_file) if own_exists else {}
    root_data = _read_toml(root_file) if root_file is not None and root_exists else {}
    merged = _merge_config(root_data, own) if root is not None else own
    file = own_file if own_exists or root_file is None else root_file
    return ConfigData(
        file=file,
        own_file=own_file if own_exists else None,
        root_file=root_file if root_exists else None,
        own=own,
        root=root_data,
        merged=merged,
        member=root is not None,
    )


def is_virtual_root(path: Path) -> bool:
    """
    Whether *path* is the root of a virtual uv workspace (no ``[project]``).

    Such a root builds nothing: its file holds defaults for the members and
    ``[format]``, so it needs no ``deployment_mode``.
    """
    pyproject = path / "pyproject.toml"
    if not pyproject.is_file():
        return False
    try:
        with open(pyproject, "rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        return False
    return "project" not in data and "workspace" in data.get("tool", {}).get("uv", {})


def _check_deployment_mode_set(config_file: Path, data: dict) -> None:
    """Raise unless ``deployment_mode`` is set in ``[app]`` or in every platform section."""
    if "deployment_mode" in data.get("app", {}):
        return
    unset = [s for s in ("windows", "linux") if "deployment_mode" not in data.get(s, {})]
    if not unset:
        return
    modes = "'pyinstaller', 'pyruntime' or 'wheel_only'"
    if len(unset) == 2:
        detail = "it is not set"
    else:
        other = "linux" if unset == ["windows"] else "windows"
        detail = f"[{other}] sets it, but [{unset[0]}] does not and [app] does not either"
    raise ConfigError(
        f"{config_file}: deployment_mode is required, and {detail}. Set it in [app] "
        f"(for every platform), or in each of [windows] and [linux]: {modes}."
    )


def load_config(project_path: Path, workspace_root: Path | None = None) -> BuildConfig:
    """
    Load build configuration from ``scaldys-project.toml``.

    Parameters
    ----------
    project_path : Path
        Root directory of the consuming project (where ``scaldys-project.toml`` lives).
    workspace_root : Path, optional
        Root of the uv workspace that *project_path* belongs to.  When given
        and different from *project_path*, the root ``scaldys-project.toml``
        provides the defaults, the member file is merged over it section by
        section, and ``[format]`` is read from the root only.  A member without
        a file of its own uses the root's.

    Returns
    -------
    BuildConfig
        Fully populated configuration.  Missing keys and sections fall back to
        defaults.

    Raises
    ------
    ConfigNotFoundError
        If there is no ``scaldys-project.toml`` for the project.
    ConfigError
        If ``deployment_mode`` is not set (except at a virtual workspace root),
        or a setting is invalid.
    """
    raw = read_config_data(project_path, workspace_root)
    config_file = raw.file
    data = raw.merged

    cython_data = data.get("cython", {})
    app_data = data.get("app", {})
    windows_data = data.get("windows", {})
    linux_data = data.get("linux", {})
    docs_data = data.get("docs", {})
    format_data = data.get("format", {})
    ci_data = data.get("ci", {})

    def setting(section: str, section_data: dict, key: str, default: Any) -> Any:
        """The key of the platform section, else of ``[app]``, else the default."""
        if key in section_data:
            return section_data[key]
        return app_data.get(key, default)

    for section, section_data in (
        ("app", app_data),
        ("windows", windows_data),
        ("linux", linux_data),
    ):
        _check_deployment_mode(config_file, section, section_data.get("deployment_mode"))
        _check_exe_name(config_file, section, section_data.get("exe_name"))
    for section, section_data in (("app", app_data), ("windows", windows_data)):
        console = section_data.get("console")
        if console is not None and not isinstance(console, bool):
            raise ConfigError(
                f"{config_file}: [{section}] console must be true or false, got {console!r}"
            )
    _check_linux(config_file, linux_data)
    if not is_virtual_root(project_path):
        _check_deployment_mode_set(config_file, data)
    typecheck_platforms = _check_ci(config_file, ci_data)
    extras = app_data.get("bundle_extras", [])
    if not isinstance(extras, list) or not all(isinstance(e, str) and e for e in extras):
        raise ConfigError(
            f"{config_file}: [app] bundle_extras must be a list of extra names, got {extras!r}"
        )

    return BuildConfig(
        cython=CythonConfig(
            compiled_modules=cython_data.get("compiled_modules", []),
            source_root=cython_data.get("source_root", "src"),
        ),
        app=AppConfig(
            deployment_mode=app_data.get("deployment_mode"),
            bundle_pyruntime=app_data.get("bundle_pyruntime"),
            exe_name=app_data.get("exe_name"),
            console=app_data.get("console"),
            bundle_extras=list(app_data.get("bundle_extras", [])),
        ),
        windows=WindowsConfig(
            script_dir=windows_data.get("script_dir", "packaging/windows"),
            deployment_mode=setting("windows", windows_data, "deployment_mode", "wheel_only"),
            bundle_pyruntime=setting("windows", windows_data, "bundle_pyruntime", False),
            exe_name=setting("windows", windows_data, "exe_name", None),
            console=setting("windows", windows_data, "console", True),
        ),
        linux=LinuxConfig(
            script_dir=linux_data.get("script_dir", "packaging/linux"),
            deployment_mode=setting("linux", linux_data, "deployment_mode", "wheel_only"),
            bundle_pyruntime=setting("linux", linux_data, "bundle_pyruntime", False),
            exe_name=setting("linux", linux_data, "exe_name", None),
            archive=linux_data.get("archive", "tar.gz"),
            architectures=list(linux_data.get("architectures", LINUX_ARCHITECTURES)),
            manylinux=linux_data.get("manylinux", "2_28"),
        ),
        docs=DocsConfig(
            public_doc_dirs=docs_data.get("public_doc_dirs", []),
        ),
        format=FormatConfig(
            markdown_targets=format_data.get("markdown_targets", None),
        ),
        ci=CiConfig(typecheck_platforms=typecheck_platforms),
    )


#: Where a setting comes from (see :func:`setting_source`).
SOURCE_PROJECT = "project"
SOURCE_ROOT = "workspace root"
SOURCE_APP = "[app]"
SOURCE_DEFAULT = "default"


def setting_source(raw: ConfigData, section: str, key: str) -> str:
    """
    Return where the value of *key* in *section* comes from.

    Parameters
    ----------
    raw : ConfigData
        The files of the project, from :func:`read_config_data`.
    section : str
        The section, e.g. ``"windows"``.
    key : str
        The key, e.g. ``"deployment_mode"``.

    Returns
    -------
    str
        :data:`SOURCE_PROJECT` (the project's own file), :data:`SOURCE_ROOT`
        (the workspace root's file), :data:`SOURCE_APP` (a platform key
        taken from ``[app]``, of either file) or :data:`SOURCE_DEFAULT`.
    """
    own = raw.own.get(section, {})
    root = raw.root.get(section, {})
    if (section not in WORKSPACE_SECTIONS or not raw.member) and key in own:
        return SOURCE_PROJECT
    if key in root:
        return SOURCE_ROOT
    if section in ("windows", "linux") and key in APP_KEYS and key in raw.merged.get("app", {}):
        return SOURCE_APP
    return SOURCE_DEFAULT


def _check_deployment_mode(config_file: Path, section: str, mode: object) -> None:
    """Raise when *mode*, set in *section*, is not a deployment mode."""
    if mode is not None and mode not in DEPLOYMENT_MODES:
        raise ConfigError(
            f"{config_file}: [{section}] deployment_mode must be "
            f"'pyinstaller', 'pyruntime', or 'wheel_only', got '{mode}'"
        )


def _check_exe_name(config_file: Path, section: str, exe_name: object) -> None:
    """Raise when *exe_name*, set in *section*, is not a plain file base name."""
    if exe_name is not None and (
        not isinstance(exe_name, str)
        or not exe_name.strip()
        or exe_name != exe_name.strip()
        or any(c in exe_name for c in '/\\:*?"<>|')
        or exe_name.lower().endswith(".exe")
    ):
        raise ConfigError(
            f"{config_file}: [{section}] exe_name must be a non-empty file base name "
            f"without path separators or '.exe' suffix, got {exe_name!r}"
        )


def _check_ci(config_file: Path, ci: dict) -> list[str] | None:
    """
    Return ``[ci] typecheck_platforms``, without repetitions; raise when it is not valid.

    ``None`` when the key is not set: ``ci typecheck`` then picks the platforms.
    """
    platforms = ci.get("typecheck_platforms")
    if platforms is None:
        return None
    if (
        not isinstance(platforms, list)
        or not platforms
        or any(p not in TYPECHECK_PLATFORMS for p in platforms)
    ):
        raise ConfigError(
            f"{config_file}: [ci] typecheck_platforms must be a non-empty list of "
            f"'windows', 'linux' and 'macos', got {platforms!r}"
        )
    return list(dict.fromkeys(platforms))


def _check_linux(config_file: Path, linux: dict) -> None:
    """Raise when a key of ``[linux]`` has a value scaldys-project cannot build."""
    archive = linux.get("archive", "tar.gz")
    if archive not in LINUX_ARCHIVES:
        raise ConfigError(f"{config_file}: [linux] archive must be 'tar.gz', got {archive!r}")
    architectures = linux.get("architectures", list(LINUX_ARCHITECTURES))
    if (
        not isinstance(architectures, list)
        or not architectures
        or any(a not in LINUX_ARCHITECTURES for a in architectures)
    ):
        raise ConfigError(
            f"{config_file}: [linux] architectures must be a non-empty list of "
            f"'x86_64' and 'aarch64', got {architectures!r}"
        )
    manylinux = linux.get("manylinux", "2_28")
    if not isinstance(manylinux, str) or not re.fullmatch(r"\d+_\d+", manylinux):
        raise ConfigError(
            f"{config_file}: [linux] manylinux must be a glibc version such as '2_28', "
            f"got {manylinux!r}"
        )
