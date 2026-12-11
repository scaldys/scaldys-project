"""
The platforms ``scaldys-project ci typecheck`` checks the code for.

pyright checks the code as it behaves on one platform: it evaluates
``sys.platform`` and ``os.name`` checks, and the platform modules of the
standard library (``winreg``, ``fcntl``), for the platform it runs on, unless
``--pythonplatform`` names another.  It never runs the code, so any computer
can check for every platform.  A code path that only another platform reaches
is otherwise not checked, and CI on that platform finds its errors first.

The platforms are ``[ci] typecheck_platforms`` of the workspace root (or
project) ``scaldys-project.toml`` when it is set.  Otherwise they are the
platform scaldys-project runs on, then every platform declared by a
``[windows]`` or ``[linux]`` section in a ``scaldys-project.toml`` of the
project: the root's or a member's.
"""

import tomllib
from collections.abc import Iterable
from pathlib import Path

from scaldys_project.common.config import CiConfig, ConfigError

__all__ = [
    "PYRIGHT_PLATFORMS",
    "declared_platforms",
    "pyright_platform_args",
    "typecheck_platforms",
]

#: The value of pyright's ``--pythonplatform`` for each platform.
PYRIGHT_PLATFORMS = {"windows": "Windows", "linux": "Linux", "macos": "Darwin"}
#: The platform sections that declare a platform, in the order they are checked.
_PLATFORM_SECTIONS = ("windows", "linux")


def declared_platforms(config_files: Iterable[Path]) -> list[str]:
    """
    Return the platforms with a section in one of *config_files*.

    Parameters
    ----------
    config_files : iterable of Path
        ``scaldys-project.toml`` files; a file that does not exist is skipped.

    Returns
    -------
    list of str
        ``"windows"`` and/or ``"linux"``, in that order.

    Raises
    ------
    ConfigError
        If a file is not valid TOML.
    """
    found: set[str] = set()
    for config_file in config_files:
        if not config_file.is_file():
            continue
        try:
            with open(config_file, "rb") as f:
                data = tomllib.load(f)
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"{config_file}: malformed TOML — {exc}") from exc
        found.update(s for s in _PLATFORM_SECTIONS if s in data)
    return [s for s in _PLATFORM_SECTIONS if s in found]


def typecheck_platforms(ci: CiConfig, config_files: Iterable[Path], host: str) -> list[str]:
    """
    Return the platforms ``ci typecheck`` checks, in order.

    Parameters
    ----------
    ci : CiConfig
        ``[ci]`` of the workspace root (or project).
    config_files : iterable of Path
        The ``scaldys-project.toml`` files of the project (root and members),
        read when ``ci.typecheck_platforms`` is not set.
    host : str
        The platform scaldys-project runs on (:func:`~scaldys_project.platforms.host_platform`).

    Returns
    -------
    list of str
        ``ci.typecheck_platforms`` when it is set; otherwise *host*, then the
        other declared platforms.
    """
    if ci.typecheck_platforms is not None:
        return list(ci.typecheck_platforms)
    return [host, *(p for p in declared_platforms(config_files) if p != host)]


def pyright_platform_args(platform: str, host: str) -> list[str]:
    """
    Return the pyright arguments that check for *platform*.

    Parameters
    ----------
    platform : str
        ``"windows"``, ``"linux"`` or ``"macos"`` (or the *host*).
    host : str
        The platform scaldys-project runs on.

    Returns
    -------
    list of str
        ``[]`` for the *host* (pyright's default), else
        ``["--pythonplatform", "<Windows|Linux|Darwin>"]``.
    """
    if platform == host:
        return []
    return ["--pythonplatform", PYRIGHT_PLATFORMS[platform]]
