"""
The platforms scaldys-project builds for, and what a packager of one provides.

The shared pipeline (``scaldys_project.common.build``) stages the sources, compiles
them, builds the wheel and freezes the application. A **packager** turns that into
what a platform installs: an Inno Setup installer on Windows
(``platforms.windows``), a ``.tar.gz`` with ``install.sh`` on Linux
(``platforms.linux``). macOS can plug in the same way.
"""

import sys
from typing import Protocol

__all__ = ["Packager", "host_platform"]


def host_platform() -> str:
    """
    Return the platform scaldys-project runs on.

    Returns
    -------
    str
        ``"windows"``, ``"linux"`` or ``"macos"`` (anything else is returned as
        ``sys.platform``).
    """
    if sys.platform == "win32":
        return "windows"
    if sys.platform.startswith("linux"):
        return "linux"
    if sys.platform == "darwin":
        return "macos"
    return sys.platform


class Packager(Protocol):
    """
    Turns the output of the shared pipeline into the distribution of a platform.

    The checks of a platform (tools, packaging files) are those of its build
    environment (``pre_flight_checks``, ``check_compliance``); the packager builds.
    """

    def build(self) -> None:
        """Assemble the distribution of the platform (installer, archive, docs)."""
        ...
