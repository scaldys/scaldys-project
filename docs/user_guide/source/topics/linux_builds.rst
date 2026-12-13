.. _linux_builds:

************
Linux Builds
************

``scaldys-project build linux`` builds an application for Linux **x86_64** and
**aarch64** (ARM 64-bit): natively on a Linux machine, or in a **manylinux
container** from Windows or macOS. The result is a ``.tar.gz`` archive with an
``install.sh``, which installs on any glibc-based distribution without root.

The same three deployment modes as on Windows apply (:ref:`configuration`):

.. list-table::
   :header-rows: 1
   :widths: 20 80

   * - Mode
     - On Linux
   * - ``pyinstaller``
     - PyInstaller freezes the application (it does not cross-compile: a Linux
       build runs on Linux of the same architecture, or in a container). The
       archive holds the executable and its libraries.
   * - ``pyruntime``
     - The archive holds the wheels, the Linux ``uv`` and
       ``bin/setup_pyruntime.sh``; ``install.sh`` creates a Python environment
       with the Python of ``.python-version``. With ``bundle_pyruntime`` the wheels
       of every dependency are bundled and the packages install offline (Python
       itself is the machine's, or downloaded by uv).
   * - ``wheel_only``
     - The wheel only, in ``dist/``; the documentation goes to
       ``artifacts/documentation/``.


Configuration
=============

.. code-block:: toml

    [app]                            # the defaults of every platform
    deployment_mode = "pyinstaller"
    exe_name = "myapp"

    [linux]                          # its keys win over [app]
    architectures = ["x86_64", "aarch64"]
    manylinux = "2_28"               # the glibc baseline

A project with only ``[windows]`` builds for Linux in ``wheel_only`` mode: set
``deployment_mode`` in ``[app]`` (both platforms) or ``[linux]``. ``console``
of ``[app]`` does not apply: the Linux executable is always built with
``--console``, and a GUI started from the desktop opens no terminal. The keys are
described in :ref:`configuration`.


Commands
========

``scaldys-project build linux [--arch x86_64|aarch64] [--container | --native]``
    Builds one architecture (the host's by default). On Linux it runs natively
    unless ``--container`` is given; elsewhere it always uses a container.
``scaldys-project build platforms``
    Builds every platform the host can: on Windows, the Windows distribution and
    each of ``[linux] architectures`` in containers; on Linux, the host's
    architecture natively and the others in containers.
``scaldys-project build all``
    The documentation and the distribution of the **host** platform.
``scaldys-project clean linux [--arch ...]``
    Removes what a Linux build made (``artifacts/linux-<arch>/``, the staging
    directories, the Linux wheels in ``dist/``). The Windows artifacts and wheels
    stay.
``scaldys-project check``
    Checks the Linux compliance as well when the project packages for Linux.

The documentation is not built by ``build linux``: build it first
(``build docs``), and the archive includes the ``public_doc_dirs``.


The archive
===========

``artifacts/linux-<arch>/<name>-<version>-linux-<arch>.tar.gz``:

.. code-block:: text

    <name>-<version>/
    ├── bin/<exe>, bin/_internal/   the executable and its libraries (pyinstaller)
    ├── bin/setup_pyruntime.sh, bin/uv, wheels/, .python-version   (pyruntime)
    ├── docs/<public doc dir>/      the HTML documentation
    ├── examples/                   when the project has examples/
    ├── LICENSE…, licenses/         the project's licences; those of the bundled
    │                               libraries, from their .dist-info
    ├── install.sh
    └── uninstall.sh

Files are stored with Unix permissions (scripts, executables and ``.so`` files
executable), so an archive written on Windows is the same as one written on Linux.


Installing
==========

.. code-block:: console

    $ tar xzf myapp-1.2.0-linux-x86_64.tar.gz
    $ myapp-1.2.0/install.sh            # --user without root, --system as root
    $ myapp --version

``install.sh [--user | --system | --prefix DIR] [--force]``:

``--user`` (the default without root)
    Files in ``~/.local/share/<name>/<version>/``, the command in ``~/.local/bin``.
``--system`` (the default as root)
    Files in ``/opt/<name>/<version>/``, the command in ``/usr/local/bin``.
``--prefix DIR``
    Files in ``DIR/share/<name>/<version>/``, the command in ``DIR/bin``.
``--force``
    Skips the checks of the architecture (``uname -m``) and the glibc version
    (``ldd --version``) against those of the build.

The command is a small launcher script; ``install.sh`` refuses to replace a file of
the same name that it did not write. Several versions can be installed side by
side: the command runs the last one installed. ``<install dir>/uninstall.sh``
removes a version; when the command ran it, the command then runs the newest
version left, or is removed with the last one.

Only POSIX ``sh`` and the usual tools (``cp``, ``tar``, ``awk``) are needed.
Alpine and other musl-based distributions are not supported.

A project can replace a script by its own in ``[linux] script_dir``
(``packaging/linux/install.sh``, ``uninstall.sh``, ``setup_pyruntime.sh``).
``@NAME@``, ``@VERSION@``, ``@EXE@``, ``@ARCH@``, ``@GLIBC@``, ``@MODE@`` and
``@OFFLINE@`` are replaced in it as in the templates.


Containers
==========

``build linux --container`` runs the native build in
``quay.io/pypa/manylinux_<baseline>_<arch>`` with Docker (Docker Desktop on
Windows and macOS):

- the parent of the project (or workspace) root is mounted at ``/src``, so a
  ``path`` source next to the project, such as ``../scaldys-project``, resolves as
  on the host;
- uv is installed in the container; its cache and the Pythons it downloads are
  kept in the Docker volume ``scaldys-project-uv-<arch>``;
- the environment is created inside the container with ``uv sync`` and the
  project's lock, never in the project's ``.venv``, with a Python managed by uv:
  the Pythons of the image have no shared ``libpython``, which PyInstaller
  needs;
- ``scaldys-project build linux --native`` runs in the project, with the
  project's own scaldys-project: it must be a dev dependency of the project.

The artifacts land in the project as with a native build. The build machine's
glibc is that of the baseline, so the archive runs on every distribution with that
glibc or newer (``2_28``: RHEL 8, Debian 10, Ubuntu 20.04 and later).

**The other architecture** runs under QEMU emulation: ``--arch aarch64`` on an
x86_64 host. Docker Desktop includes it; on Linux install it once with
``docker run --privileged --rm tonistiigi/binfmt --install arm64``. Emulated
builds are several times slower, and compiling Cython under QEMU takes minutes per
module.


Compiled modules and wheels
===========================

A native build with ``[cython] compiled_modules`` needs a C compiler (``CC``,
else the one Python was built with, usually ``gcc``) and the Python headers
(``Python.h``); the pre-flight checks look for both and say which package to
install.  The manylinux images have them, so a container build does not.  See
:ref:`cython_compilation`.

With ``[cython] compiled_modules``, the wheel holds ``.so`` extensions on Linux
(``.pyd`` on Windows) and is specific to the platform and the Python version. A
wheel built on Linux is tagged ``linux_<arch>``, which is not portable:
scaldys-project runs ``auditwheel repair --plat manylinux_<baseline>_<arch>``
after the build. It checks the libraries the extensions link against and retags
the wheel; the repaired wheel replaces the original in ``dist/``. Pure wheels
(``py3-none-any``) are left as they are. ``auditwheel`` is the one in ``PATH`` (the
manylinux images have it) or runs with ``uv tool run``.
