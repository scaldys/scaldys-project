"""
The former home of the Windows build, kept so that its imports keep working.

The shared pipeline is in ``scaldys_project.common.build``, the Windows platform
in ``scaldys_project.platforms.windows``.
"""

import os  # noqa: F401 - kept for code that patches it through this module
import shutil  # noqa: F401 - idem

from scaldys_project.common.build import (
    _BUILT_WHEELS,
    BuildEnvironment,
    Compiler,
    _normalize_toml_key,
    _remove_toml_sections,
    reset_built_wheels,
)
from scaldys_project.platforms.windows import (
    Packager,
    WindowsBuildEnvironment,
    WindowsBuilder,
    WindowsPackager,
)

__all__ = [
    "_BUILT_WHEELS",
    "BuildEnvironment",
    "Compiler",
    "Packager",
    "WindowsBuildEnvironment",
    "WindowsBuilder",
    "WindowsPackager",
    "_normalize_toml_key",
    "_remove_toml_sections",
    "reset_built_wheels",
]
