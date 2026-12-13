.. _project_layout:

**************
Project Layout
**************

This page describes the directory structure your project must follow for
``scaldys-project`` to work correctly, and documents where all build output
is written.  For how ``scaldys-project`` locates the project root at runtime,
see :ref:`cli_usage`.

In a uv workspace, every member follows this layout on its own; only
``.python-version`` and workspace-wide ``scaldys-project.toml`` defaults can
live at the workspace root.  See :ref:`uv_workspaces`.

Project name and version
========================

``scaldys-project`` reads the project name and version from
``pyproject.toml``::

    [project]
    name = "myapp"
    version = "1.2.3"

These values are used:

- As the base name for PyInstaller artefacts (``myapp.exe``) in
  ``pyinstaller`` mode.
- As the base name when searching for packaging files in ``script_dir``
  (``myapp.iss``, ``myapp.ico``).
- As the version injected into the Inno Setup script
  (``/DMyAppVersion=1.2.3``).

Recommended directory layout
==============================

The following layout is the recommended structure for a project using
``scaldys-project``:

.. code-block:: text

    my-project/
    ├── pyproject.toml              ← project metadata (required)
    ├── scaldys-project.toml                ← scaldys-project config (required)
    ├── .python-version             ← Python version pin (required for pyruntime mode)
    ├── src/
    │   └── myapp/                  ← Python source packages
    │       ├── __init__.py
    │       ├── __main__.py         ← application entry point (not needed in wheel_only mode)
    │       ├── _pyinstaller/       ← PyInstaller hooks, shipped in the wheel (optional)
    │       │   ├── __init__.py     ← get_hook_dirs(): entry point pyinstaller40
    │       │   └── hooks/          ← hook-myapp.py (a folder, not a package)
    │       └── core/
    │           ├── engine.py
    │           └── utils.py
    ├── docs/
    │   ├── user_guide/             ← Sphinx project (user guide)
    │   │   ├── source/
    │   │   │   ├── conf.py
    │   │   │   └── index.rst
    │   │   └── Makefile
    │   └── developer_guide/        ← Sphinx project (API docs, optional)
    │       └── source/
    │           └── conf.py
    ├── packaging/
    │   └── windows/                ← Windows packaging files (default location)
    │       ├── myapp.iss           ← Inno Setup script (pyinstaller/pyruntime modes)
    │       ├── myapp_commandline.bat
    │       ├── myapp_powershell.ps1
    │       ├── setup_pyruntime.ps1 ← runtime setup script (pyruntime mode)
    │       └── myapp.ico
    ├── examples/                   ← example files (optional, bundled if present)
    └── tests/                      ← test suite (required)

In ``wheel_only`` mode the ``packaging/windows/`` directory and its
contents are not required.

Source layout (``src/`` layout)
---------------------------------

``scaldys-project`` defaults to ``source_root = "src"`` (configurable in
``scaldys-project.toml``).  If your project uses a flat layout (packages directly at
the project root), set::

    [cython]
    source_root = "."

Documentation layout
---------------------

Every immediate subdirectory of ``docs/`` is treated as an independent
documentation unit.  The subdirectory names are freely choosable — there
are no fixed or required names.  ``scaldys-project`` auto-detects the engine
used by each unit from its contents (see :ref:`documentation_building`).

Configure which units are included in the distribution via ``[docs]`` in
``scaldys-project.toml``::

    [docs]
    public_doc_dirs = ["manual"]

Windows packaging layout
--------------------------

The directory containing Windows packaging files defaults to
``packaging/windows/`` but can be changed via ``[windows] script_dir`` in
``scaldys-project.toml``::

    [windows]
    script_dir = "deploy/windows"

PyInstaller hooks
-----------------

A project ships its PyInstaller hooks in its package, the same way for an
application and for a library: ``src/<package_name>/_pyinstaller/hooks/``
(``hook-<package_name>.py``, and hooks for third-party packages that have none),
found by PyInstaller through the ``pyinstaller40`` entry point ``hook-dirs``.
PyInstaller reads that entry point from every installed distribution, so the
hooks work wherever the package is installed: in the project's own build, in a
workspace app that bundles the member, and in any application that freezes the
wheel.  ``scaldys-project`` passes no ``--additional-hooks-dir``.

``src/<package_name>/_pyinstaller/__init__.py``:

.. code-block:: python

    from pathlib import Path


    def get_hook_dirs() -> list[str]:
        return [str(Path(__file__).resolve().parent / "hooks")]

``pyproject.toml``:

.. code-block:: toml

    [project.entry-points.pyinstaller40]
    hook-dirs = "<package_name>._pyinstaller:get_hook_dirs"

    [tool.setuptools.package-data]
    "<package_name>" = ["_pyinstaller/hooks/*.py"]

``hooks/`` has no ``__init__.py``: it is package data, not a package, so
``--collect-submodules`` never turns a hook into a hidden import.  Run
``uv sync`` after adding the entry point, so the installed metadata carries it.
A hook left in ``packaging/hooks/`` is not used: the build warns about it.

Examples directory
------------------

If an ``examples/`` directory exists in the project root,
``scaldys-project build windows`` copies its contents to
``artifacts/windows-x86_64/portable/examples/`` so the examples are included in the Windows
installer.  This directory is entirely optional.

Tests directory
---------------

A ``tests/`` directory at the project root is **required**.
``scaldys-project test`` runs ``pytest`` with ``testpaths = ["tests"]`` (set
in ``pyproject.toml``), so a missing directory would cause the test command
to silently collect nothing.  ``scaldys-project check`` enforces this rule
before any build starts (see :ref:`compliance_checking` — Rule 11).

Build output layout
===================

``scaldys-project`` writes all output under three top-level directories in the
project root.  All three are safe to delete (use ``clean all``, ``clean docs``,
or ``clean windows``).

``build/`` — intermediate artefacts
--------------------------------------

.. code-block:: text

    build/
        compiled/               ← staged source tree for Cython
        <name>/                 ← one directory per docs/ subdirectory
            html/               ← multi-page HTML
            singlehtml/         ← single-page HTML
        pyinstaller/            ← PyInstaller work directory (pyinstaller mode only)
        internal_wheels/        ← wheels of internal workspace dependencies (uv workspace apps only)

``dist/`` — distribution wheel
--------------------------------

``dist/`` contains only the ``.whl`` file, following the PyPI convention
(``twine upload dist/*``, ``uv publish``).

.. code-block:: text

    dist/
        myapp-1.2.3-cp313-cp313-win_amd64.whl

``artifacts/`` — all other build outputs
------------------------------------------

``artifacts/`` holds every non-wheel output, one folder per platform:
``windows-x86_64/`` (the portable tree, the installer, the PythonRuntime) and
``linux-<arch>/`` (the portable tree and the archive).  Only ``documentation/``
is shared.  A build of a platform cleans its own folder and leaves the others.
The contents depend on the active ``deployment_mode``.

**Mode 1: ``pyinstaller``**

.. code-block:: text

    artifacts/
        windows-x86_64/
            portable/
                bin/                ← executable + libraries (from PyInstaller)
                    myapp.exe
                    python313.dll
                    _internal/
                    myapp_commandline.bat
                    myapp_powershell.ps1
                documentation/
                    <name>/         ← one per entry in public_doc_dirs
                examples/           ← example files (if examples/ exists)
            installer/
                setup.exe           ← Windows installer (from Inno Setup)
        documentation/
            <name>/             ← standalone docs copy, one per public_doc_dirs

**Mode 2: ``pyruntime``**

.. code-block:: text

    artifacts/
        windows-x86_64/
            portable/
                bin/
                    myapp_commandline.bat
                    myapp_powershell.ps1
                    setup_pyruntime.ps1
                    uv.exe
                    .python-version
                wheels/
                    myapp-1.2.3-cp313-cp313-win_amd64.whl
                documentation/
                    <name>/
                examples/
            pyruntime/              ← pre-built venv (offline mode only, bundle_pyruntime=true)
            installer/
                setup.exe
        documentation/
            <name>/

**Mode 3: ``wheel_only``**

.. code-block:: text

    artifacts/
        documentation/
            <name>/             ← only present if public_doc_dirs is non-empty

Relationship between stages
============================

The build steps consume each other's output:

.. code-block:: text

    [build docs]  →  build/<name>/html/   (for each docs/ subdirectory)
                              ↓
    [build windows]  →  Cython compilation → build/compiled/
                     →  wheel → dist/
                     →  Mode 1: PyInstaller → artifacts/windows-x86_64/portable/bin/
                     →  Mode 1/2: stages launchers, docs, examples into artifacts/windows-x86_64/portable/
                     →  Mode 1/2: Inno Setup → artifacts/windows-x86_64/installer/setup.exe

Running ``build all`` executes documentation and Windows distribution in
the correct sequence automatically.  Use ``build windows`` when the
documentation is already built and you only need to refresh the Windows
distribution artefacts.
