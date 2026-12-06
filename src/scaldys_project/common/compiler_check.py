"""
Checks that the C toolchain Cython needs is installed, before a build starts.

Cython turns the modules of ``compiled_modules`` into C, which a C compiler then
builds against the headers of the running Python. Without the compiler the
build would fail halfway, at the Cython step, with an error of setuptools that
does not say what to install. These checks find out at the pre-flight checks.

- **Windows**: MSVC, the compiler CPython itself is built with. ``cl.exe`` is
  usually not on ``PATH``: setuptools locates it through ``vswhere.exe``, as
  this check does.
- **Linux** (native builds): the C compiler setuptools will call (``CC``, else
  the one Python was built with) and ``Python.h``. A build in a manylinux
  container needs neither: the image has both.
"""

import os
import shlex
import shutil
import subprocess
import sysconfig
from pathlib import Path

__all__ = ["MSVC_MISSING", "find_msvc", "linux_toolchain_issues"]

#: The Visual Studio component that holds the x64 C/C++ compiler (MSVC).
MSVC_COMPONENT = "Microsoft.VisualStudio.Component.VC.Tools.x86.x64"

MSVC_DOWNLOAD_URL = "https://visualstudio.microsoft.com/visual-cpp-build-tools/"

#: What a pre-flight check reports when MSVC is not installed.
MSVC_MISSING = (
    "the MSVC C compiler, which Cython needs to build compiled_modules: install "
    "the Microsoft C++ Build Tools (workload 'Desktop development with C++') from "
    f"{MSVC_DOWNLOAD_URL}"
)


def vswhere_path() -> Path:
    """
    Return where the Visual Studio Installer puts ``vswhere.exe``.

    Returns
    -------
    Path
        ``%ProgramFiles(x86)%\\Microsoft Visual Studio\\Installer\\vswhere.exe``.
    """
    program_files = os.environ.get("ProgramFiles(x86)") or os.environ.get(
        "ProgramFiles", r"C:\Program Files (x86)"
    )
    return Path(program_files) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"


def find_msvc() -> str | None:
    """
    Find an installation of MSVC, as setuptools will.

    Returns
    -------
    str or None
        Where MSVC was found (the Visual Studio installation, or ``cl.exe`` on
        ``PATH``), or ``None`` when it is not installed.
    """
    cl = shutil.which("cl")
    if cl:
        return cl
    vswhere = vswhere_path()
    if not vswhere.is_file():
        return None
    try:
        result = subprocess.run(
            [
                str(vswhere),
                "-latest",
                "-prerelease",
                "-products",
                "*",
                "-requires",
                MSVC_COMPONENT,
                "-property",
                "installationPath",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    path = result.stdout.strip()
    return path if result.returncode == 0 and path else None


def c_compiler_name() -> str:
    """
    Return the C compiler setuptools will call on Linux and macOS.

    ``CC`` when set, else the compiler the running Python was built with
    (``sysconfig``), else ``cc``. Only the program is returned, not its flags.

    Returns
    -------
    str
        The program, e.g. ``gcc`` or ``/usr/bin/clang``.
    """
    cc = os.environ.get("CC") or sysconfig.get_config_var("CC") or "cc"
    parts = shlex.split(cc)
    return parts[0] if parts else "cc"


def python_headers_dir() -> Path:
    """
    Return the directory where the running Python keeps its C headers.

    Returns
    -------
    Path
        The directory that must hold ``Python.h``.
    """
    return Path(sysconfig.get_path("include"))


def linux_toolchain_issues() -> list[str]:
    """
    Return what is missing to compile on Linux (empty when nothing is).

    Returns
    -------
    list of str
        The missing compiler and headers, each with how to install them.
    """
    issues: list[str] = []
    compiler = c_compiler_name()
    if shutil.which(compiler) is None:
        issues.append(
            f"the C compiler '{compiler}', which Cython needs to build compiled_modules: "
            "install it ('build-essential' on Debian and Ubuntu, 'gcc' on Fedora and "
            "RHEL), or set CC to the compiler to use"
        )
    headers = python_headers_dir()
    if not (headers / "Python.h").is_file():
        issues.append(
            f"the Python headers (Python.h) in '{headers}', which Cython needs to build "
            "compiled_modules: install 'python3-dev' (Debian, Ubuntu) or "
            "'python3-devel' (Fedora, RHEL) for this Python, or use a Python "
            "installed by uv, which includes them"
        )
    return issues
