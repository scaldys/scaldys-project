.. _configuration:

*************
Configuration
*************

``scaldys-project`` reads project-specific build settings from a
``scaldys-project.toml`` file in the project root.  The file is **required**:
there are too many choices (platforms, deployment modes, architectures,
documentation) for defaults that nobody chose to be safe.  Without it every
command stops, before doing anything, with a message saying where it looked
and how to create one.  Only ``--help``, ``init`` and ``config`` run without
it.

Within the file, ``deployment_mode`` is required too (see
:ref:`config_required`); every other key and section has a default.

File location
=============

Place ``scaldys-project.toml`` alongside ``pyproject.toml`` in your project root::

    my-project/
        pyproject.toml
        scaldys-project.toml        ← required
        src/
        packaging/windows/

In a uv workspace, a ``scaldys-project.toml`` at the workspace root provides
defaults that each member's file is merged over, and ``[format]`` and
``[ci]`` are read from the root only.  A member may rely on the root's file alone.  See
:ref:`uv_workspaces`.

Creating and showing the file
=============================

``scaldys-project config new`` asks for the settings, as ``init`` does, and
writes a ``scaldys-project.toml`` for the project at the current directory:
the deployment mode, the executable name, the modules to compile, the
documentation to distribute, the Linux architectures and the Markdown files
to format.  The other keys are listed in the file, commented out, with their
defaults.  ``--force`` replaces an existing file.

``scaldys-project config`` shows every setting with the value that applies
and where it comes from: the project's file (*project*), the workspace root's
file (*workspace root*), ``[app]`` for a platform key, or the *default*.  It
also says whether the file is valid; a missing ``deployment_mode`` shows as
*not set (required)*.  See :ref:`cli_config`.

.. _config_required:

What is required
================

- **The file.**  For a member of a uv workspace, its own or the workspace
  root's.  At the root of a virtual workspace (no ``[project]``), the root's
  file.
- **deployment_mode**, in ``[app]`` (for every platform), or in each of
  ``[windows]`` and ``[linux]``.  Setting it for one platform only is an
  error: the other platform would otherwise be built in a mode nobody
  chose.  The root of a virtual workspace builds nothing and needs no
  ``deployment_mode``; its ``[app]`` value is the default of the members.

A file that breaks one of these rules, or holds an invalid value, stops every
command with the file, the setting and what to change.

Sections
========

``[cython]``
------------

Controls Cython compilation.

.. code-block:: toml

    [cython]
    compiled_modules = [
        "myapp.core.engine",
        "myapp.core.crypto",
    ]
    source_root = "src"

.. list-table::
   :header-rows: 1
   :widths: 25 15 60

   * - Key
     - Default
     - Description
   * - ``compiled_modules``
     - ``[]``
     - List of fully-qualified dotted module paths to compile with Cython.
       An empty list (the default) disables Cython; source files are staged
       as-is for PyInstaller. **Note: Compiled modules must not use
       match/case (PEP 634) syntax.**  A non-empty list needs a C compiler
       (MSVC on Windows; gcc and the Python headers for a native Linux
       build), which the pre-flight checks look for; see
       :ref:`cython_compilation`.
   * - ``source_root``
     - ``"src"``
     - Directory relative to the project root that contains your Python
       source packages.  For a ``src``-layout project this is ``"src"``; for
       a flat layout it is typically ``"."`` or the package name itself.

**Example — no Cython compilation** (pure-Python project)

.. code-block:: toml

    # [cython] section omitted — defaults apply

**Example — compile selected modules**

.. code-block:: toml

    [cython]
    compiled_modules = [
        "myapp.core.engine",   # performance-critical inner loop
        "myapp.core.crypto",   # obfuscation: hide algorithm details
    ]

See :ref:`cython_compilation` for a full explanation of how compilation works.

``[docs]``
----------

Controls which documentation units are distributed to end users.

.. code-block:: toml

    [docs]
    public_doc_dirs = ["manual"]

.. list-table::
   :header-rows: 1
   :widths: 25 15 60

   * - Key
     - Default
     - Description
   * - ``public_doc_dirs``
     - ``[]``
     - List of subdirectory names under ``docs/`` whose built HTML output
       (``build/<name>/html/``) is copied into the distribution artefacts:
       ``artifacts/windows-x86_64/portable/documentation/<name>/`` (alongside the portable package)
       and ``dist/documentation/<name>/`` (standalone documentation copy).
       These are the documentation units destined for end users of the program.
       The copy leaves out what Sphinx needs only to build (``_sources/``,
       ``objects.inv``, ``.buildinfo`` and the ``.doctrees/`` cache).
       An empty list means no documentation is distributed.

**Example — distribute one unit to end users**

.. code-block:: toml

    [docs]
    public_doc_dirs = ["manual"]

See :ref:`documentation_building` for a full explanation of how the doc
build works.

``[app]``
---------

Platform-neutral defaults of the application settings. A key of ``[windows]``
or ``[linux]`` wins over the same key of ``[app]``.  ``[app]`` is the usual
place of the required ``deployment_mode``.

.. code-block:: toml

    [app]
    deployment_mode = "pyinstaller"
    exe_name = "myapp"

.. list-table::
   :header-rows: 1
   :widths: 25 25 50

   * - Key
     - Default
     - Description
   * - ``deployment_mode``
     - required (here, or in each platform section)
     - ``"pyinstaller"``, ``"pyruntime"`` or ``"wheel_only"``, for every
       platform that does not set its own (see ``[windows]`` below).
   * - ``bundle_pyruntime``
     - not set
     - The default of ``bundle_pyruntime`` of every platform.
   * - ``exe_name``
     - not set
     - The default name of the command on every platform.
   * - ``console``
     - not set
     - The default of ``console`` of ``[windows]``; Linux ignores it.
   * - ``bundle_extras``
     - ``[]``
     - Extras of the project (``[project.optional-dependencies]``) that the
       application bundles on every platform.  In a uv workspace the members
       they need (and the extras those ask of other members, such as
       ``other[report]``) are built and frozen with the application;
       ``pyruntime`` installs ``<name>[<extras>]``.  ``check`` reports an
       extra the project does not declare.  See :ref:`uv_workspaces`.

``[windows]``
-------------

Controls Windows-specific packaging paths, the deployment strategy, and
distribution options.

.. code-block:: toml

    [windows]
    script_dir = "packaging/windows"
    deployment_mode = "pyinstaller"
    bundle_pyruntime = false
    exe_name = "myapp"

.. list-table::
   :header-rows: 1
   :widths: 25 25 50

   * - Key
     - Default
     - Description
   * - ``script_dir``
     - ``"packaging/windows"``
     - Directory relative to the project root containing the Windows
       packaging files: Inno Setup script (``.iss``), launcher scripts
       (``.bat``, ``.ps1``), and the optional application icon (``.ico``).
   * - ``deployment_mode``
     - ``[app]``; required in one of the two
     - Controls how the application is packaged for Windows users.
       Three values are supported:

       ``"wheel_only"``
           Builds a binary distribution wheel only.  No Windows installer
           is created.  Use this for packages distributed via ``pip`` or
           ``uv`` rather than a setup ``.exe``.  The Inno Setup script and
           launcher files are not required.

       ``"pyinstaller"``
           PyInstaller bundles your application into a self-contained
           executable directory.  Inno Setup wraps it into a setup ``.exe``.
           No Python installation is required on the end-user's machine.

       ``"pyruntime"``
           PyInstaller is *not* used.  The installer deploys a managed
           Python virtual environment (``PythonRuntime``) into the
           installation directory.  The launcher scripts activate that
           environment.  Use this mode when the application must coexist
           with tools such as Quarto or Jupyter that require a real Python
           interpreter.  Requires ``.python-version`` at the project root
           (or, for a uv workspace member, at the workspace root).

       See :ref:`windows_exe` for a full description of each mode.
   * - ``bundle_pyruntime``
     - ``false``
     - *Only meaningful when* ``deployment_mode = "pyruntime"``.
       When ``true``, pre-builds a PythonRuntime virtual environment at
       ``artifacts/windows-x86_64/pyruntime/`` and passes its path to Inno Setup as
       ``/DPythonRuntimeDir``, enabling an offline installer that requires
       no internet access on the end-user's machine.  Requires
       ``.python-version`` at the project root (or workspace root) and
       ``uv`` on ``PATH``.
       See :ref:`windows_installer` — *Online and offline installer modes*.
   * - ``exe_name``
     - ``[project] name``
     - *Only meaningful when* ``deployment_mode = "pyinstaller"``.
       Base name (without ``.exe``) of the executable produced by
       PyInstaller.  Use it when the command-line name differs from the
       distribution name, e.g. distribution ``trill-py`` with command
       ``trill``.  Must be a plain file name: no path separators and no
       ``.exe`` suffix.  Packaging file names (``.iss``, launchers,
       ``.ico``) keep using the project name.
   * - ``console``
     - ``[app]``, else ``true``
     - *Only meaningful when* ``deployment_mode = "pyinstaller"``.
       ``true`` builds a console application (PyInstaller ``--console``).
       ``false`` builds a windowed one (``--windowed``): a GUI application
       that opens no console window when it starts.  A windowed executable
       has no ``stdout`` or ``stderr``.  See :ref:`windows_exe`.

See :ref:`windows_installer` for details on what each packaging file should
contain.

``[linux]``
-----------

Controls the Linux archive (see :ref:`linux_builds`).

.. code-block:: toml

    [linux]
    script_dir = "packaging/linux"
    deployment_mode = "pyinstaller"
    architectures = ["x86_64", "aarch64"]
    manylinux = "2_28"

.. list-table::
   :header-rows: 1
   :widths: 25 25 50

   * - Key
     - Default
     - Description
   * - ``script_dir``
     - ``"packaging/linux"``
     - Directory relative to the project root with the project's own
       ``install.sh``, ``uninstall.sh`` or ``setup_pyruntime.sh``, which
       replace the templates of scaldys-project. Optional.
   * - ``deployment_mode``
     - ``[app]``; required in one of the two
     - As for Windows: ``"pyinstaller"`` archives the frozen executable,
       ``"pyruntime"`` archives the wheels and ``install.sh`` creates the
       environment, ``"wheel_only"`` builds the wheel only.
   * - ``bundle_pyruntime``
     - ``[app]``, else ``false``
     - In ``pyruntime`` mode, bundle the wheels of every dependency: the
       packages install offline.
   * - ``exe_name``
     - ``[app]``, else ``[project] name``
     - The name of the command (the executable, or the console script of
       ``pyruntime`` mode).
   * - ``archive``
     - ``"tar.gz"``
     - The archive format. Only ``"tar.gz"`` for now.
   * - ``architectures``
     - ``["x86_64", "aarch64"]``
     - The architectures ``build platforms`` builds and ``check`` accepts.
   * - ``manylinux``
     - ``"2_28"``
     - The glibc baseline: the image ``quay.io/pypa/manylinux_2_28_<arch>`` of
       container builds, and the tag of compiled wheels
       (``manylinux_2_28_<arch>``).

``[format]``
------------

Controls target files and directories for Markdown and code formatting.

.. code-block:: toml

    [format]
    markdown_targets = ["README.md", "docs/site"]

.. list-table::
   :header-rows: 1
   :widths: 25 15 60

   * - Key
     - Default
     - Description
   * - ``markdown_targets``
     - ``None`` (unconfigured)
     - List of files and directories (relative to project root) to format with
       ``mdformat``.  In a uv workspace, ``[format]`` is read from the
       workspace root's ``scaldys-project.toml`` only, and its paths are
       relative to the workspace root. Specified files are formatted directly; directories are
       scanned recursively for ``*.md`` files.

       When omitted or ``None``, automatic discovery applies (``README.md`` and
       all MkDocs documentation directories under ``docs/``).
       When set to an explicit empty list (``[]``), no Markdown files are formatted.

**Example — customize formatting targets**

.. code-block:: toml

    [format]
    markdown_targets = ["README.md", "docs/user_guide"]

See :ref:`markdown_formatting_guide` for details on Markdown formatting and CI checks.

``[ci]``
--------

Settings of the CI checks (``scaldys-project ci``).  In a uv workspace,
``[ci]`` is read from the workspace root's ``scaldys-project.toml`` only.

.. code-block:: toml

    [ci]
    typecheck_platforms = ["windows", "linux", "macos"]

.. list-table::
   :header-rows: 1
   :widths: 25 15 60

   * - Key
     - Default
     - Description
   * - ``typecheck_platforms``
     - unset
     - The platforms ``ci typecheck`` checks the code for: pyright runs once
       for each, with ``--pythonplatform``.  A non-empty list of
       ``"windows"``, ``"linux"`` and ``"macos"``; any computer can check for
       every platform.  When unset: the platform scaldys-project runs on,
       then every platform with a ``[windows]`` or ``[linux]`` section in a
       ``scaldys-project.toml`` of the project (the root's or a member's).
       See ``ci typecheck`` in :ref:`cli_usage`.

Complete example
================

.. code-block:: toml

    [cython]
    compiled_modules = [
        "myapp.core.engine",
        "myapp.core.crypto",
    ]
    source_root = "src"

    [app]
    deployment_mode = "pyinstaller"
    exe_name = "myapp"

    [windows]
    script_dir = "packaging/windows"

    [linux]
    architectures = ["x86_64", "aarch64"]

    [docs]
    public_doc_dirs = ["manual"]

    [format]
    markdown_targets = ["README.md", "docs/manual"]

    [ci]
    typecheck_platforms = ["windows", "linux", "macos"]

Annotated reference file
========================

For a single copy-paste-ready block that lists every option with inline
comments, see :ref:`scaldys_project_toml_reference`.

Defaults summary
================

When a section or key is missing from ``scaldys-project.toml``, the following
defaults apply.  The file itself and ``deployment_mode`` have none (see
:ref:`config_required`):

.. list-table::
   :header-rows: 1
   :widths: 35 65

   * - Setting
     - Default value
   * - ``cython.compiled_modules``
     - ``[]`` (Cython disabled)
   * - ``cython.source_root``
     - ``"src"``
   * - ``windows.script_dir``
     - ``"packaging/windows"``
   * - ``app.deployment_mode``
     - none: required, unless both platforms set their own
   * - ``app.bundle_pyruntime``, ``app.exe_name``, ``app.console``
     - not set (each platform's own default applies)
   * - ``windows.deployment_mode``
     - ``app.deployment_mode``
   * - ``windows.bundle_pyruntime``
     - ``false`` (online installer; only applies in ``pyruntime`` mode)
   * - ``windows.exe_name``
     - ``None`` (the ``[project] name`` from ``pyproject.toml``)
   * - ``windows.console``
     - ``true`` (a console application)
   * - ``linux.script_dir``
     - ``"packaging/linux"``
   * - ``linux.deployment_mode``
     - ``app.deployment_mode``
   * - ``linux.bundle_pyruntime``
     - ``false``
   * - ``linux.exe_name``
     - ``None`` (the ``[project] name``)
   * - ``linux.archive``
     - ``"tar.gz"``
   * - ``linux.architectures``
     - ``["x86_64", "aarch64"]``
   * - ``linux.manylinux``
     - ``"2_28"``
   * - ``docs.public_doc_dirs``
     - ``[]`` (no documentation distributed)
   * - ``format.markdown_targets``
     - ``None`` (auto-discovery: ``README.md`` + MkDocs docs)
   * - ``ci.typecheck_platforms``
     - unset (this computer's platform, then those with a ``[windows]`` or
       ``[linux]`` section)
