.. _cli_usage:

CLI Reference
=============

This page is a complete reference for every ``scaldys-project`` command and
option.  If you have not yet set up your project, start with :ref:`quickstart`.

``scaldys-project`` is invoked from the command line. All commands auto-discover
the project root by walking up the directory tree from the current working
directory until a ``pyproject.toml`` file is found.

Every command needs a valid ``scaldys-project.toml`` for the project it acts on
(see :ref:`configuration`), except ``--help`` at any level, ``init`` and
``config``.  Without one, the command stops before doing anything::

    ✗ No scaldys-project.toml found.
      Looked in:  C:\dev\my-app
      It says what to build and how; scaldys-project has no defaults for that.
      Create one with:  scaldys-project config new
      See: https://scaldys.github.io/scaldys-project/topics/configuration.html

An invalid file (such as one without ``deployment_mode``) stops it the same
way, naming the file and the setting.

In a uv workspace, ``build``, ``clean``, ``check``, ``test``, ``publish`` and ``config`` also accept
``--package NAME`` / ``-p NAME`` (repeatable) and ``--all-packages`` to choose
the members to act on, and ``ci`` / ``format`` run at the workspace root.
See :ref:`uv_workspaces`.

Top-level usage::

    scaldys-project [OPTIONS] COMMAND [ARGS]...

Options
-------

.. option:: --help

   Show the help message and exit.  Available at every command level.

Command tree
------------

.. code-block:: text

    scaldys-project
    ├── init
    ├── config
    │   └── new
    ├── check
    ├── test
    ├── publish
    ├── build
    │   ├── all
    │   ├── docs
    │   ├── windows
    │   ├── linux
    │   └── platforms
    ├── clean
    │   ├── all
    │   ├── docs
    │   ├── windows
    │   └── linux
    ├── ci
    │   ├── all
    │   ├── lint
    │   ├── format
    │   ├── typecheck
    │   ├── markdown
    │   ├── doclint
    │   └── audit
    └── format
        ├── all
        ├── python
        └── markdown

----

.. _cli_init:

``init``
---------

Scaffold a new scaldys-template-based project interactively.

.. code-block:: bash

    scaldys-project init [OPTIONS]

**What it does**

Launches an interactive wizard that collects project metadata (name, author,
description, deployment mode, and more), downloads
`scaldys-template <https://github.com/scaldys/scaldys-template>`_ from GitHub
(or uses a local copy), and produces a fully-substituted project directory
ready for development.

The wizard is divided into four sections:

1. **Project identity** — project name, package name, project slug,
   organisation name.
2. **Author & metadata** — author name and email, short description, initial
   version, optional GitHub username for README badge URLs.
3. **Build configuration** — the deployment mode
   (``pyinstaller`` / ``pyruntime`` / ``wheel_only``), written to ``[app]``
   of the new project's ``scaldys-project.toml``.
4. **Output & post-init actions** — target directory, whether to initialise
   a git repository, whether to run ``uv sync``.

A summary panel is shown before any files are written.  Confirm with **Y** to
proceed or **N** to abort.

After the project is created, use ``uv run`` to invoke ``scaldys-project``
commands inside the new project::

    cd my-cool-app
    uv run scaldys-project check

For the full guide including substitution details and post-init behaviour, see
:ref:`project_initialization`.

**Options**

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Option
     - Description
   * - ``--local PATH``
     - Use a local directory as the template source instead of downloading
       from GitHub.
   * - ``--template-ref REF``
     - Branch or tag of ``scaldys-template`` to download.  Default:
       ``main``.
   * - ``--force``, ``-f``
     - Overwrite the target directory if it already exists.
   * - ``--no-git``
     - Skip ``git init`` and the initial commit.
   * - ``--no-sync``
     - Skip running ``uv sync`` after project creation.
   * - ``--help``
     - Show command help and exit.

.. note::
   ``init`` does not require a ``pyproject.toml`` in the current directory.
   Unlike most other ``scaldys-project`` commands, it is run from the parent
   directory where you want the new project to appear, not from inside an
   existing project.

----

.. _cli_config:

``config``
----------

Show the configuration that applies to the project.

.. code-block:: bash

    scaldys-project config [--package NAME | --all-packages]

**What it does**

Shows a panel with the project, its ``scaldys-project.toml`` (and, for a
member of a uv workspace, the root's file) and whether the configuration is
valid, then a table of every setting, section by section: the value that
applies and where it comes from:

- *project* — the project's own file;
- *workspace root* — the file at the root of the uv workspace;
- *[app]* — a ``[windows]`` or ``[linux]`` key taken from ``[app]``;
- *default* — not set anywhere.

A required ``deployment_mode`` that nothing sets shows as *not set
(required)*, and the reason the file is not valid follows the table.  At the
root of a virtual workspace it shows the root's own file; ``--package`` and
``--all-packages`` show members.

Runs without a ``scaldys-project.toml``: then it says where it looked and
how to create one.  Exits with ``1`` when a configuration is missing or not
valid.

----

``config new``
--------------

Create a ``scaldys-project.toml`` interactively.

.. code-block:: bash

    scaldys-project config new [--force]

**What it does**

Asks for the settings, as ``init`` does, for the project at the current
directory, shows a summary, and writes the file once confirmed:

1. **Deployment** — the deployment mode (required, no default; in a
   workspace member, the root's ``[app] deployment_mode`` is offered), and in
   ``pyruntime`` mode whether the installer works offline.
2. **Application** — the name of the executable (default: the project name).
3. **Cython** — the source root and the modules to compile; each must exist
   under the source root.
4. **Documentation** — the units under ``docs/`` distributed with the
   application (the units found are proposed).
5. **Linux** — the architectures built by ``build platforms``.
6. **Formatting** — the Markdown files and folders ``format`` formats (not
   asked in a workspace member, whose ``[format]`` is the root's).

``[ci] typecheck_platforms`` is not asked: the file lists it commented out,
with its default (no ``[ci]`` in a workspace member, whose ``[ci]`` is the
root's).

At the root of a virtual workspace only the deployment mode (the default of
the members), the Linux architectures and the Markdown files are asked.

The file sets the answers and lists the other keys commented out, with their
defaults.  Review it with ``scaldys-project config``.

**Options**

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Option
     - Description
   * - ``--force``, ``-f``
     - Replace an existing ``scaldys-project.toml``.  Without it, an existing
       file is kept and the command exits with ``1``.

----

``check``
----------

Validate that the current project meets all scaldys-project requirements
without running any build step.

.. code-block:: bash

    scaldys-project check [OPTIONS]

**What it does**

Runs the full compliance check and reports any issues found.
Exits with code ``0`` if the project is compliant, or code ``1`` if any
requirement is not met.  This is identical to the automatic check that runs
at the start of ``build windows`` and ``build all``, but without triggering
a build.

The rules that are evaluated depend on the ``deployment_mode`` setting in
``scaldys-project.toml``.  In ``wheel_only`` mode the Inno Setup script,
the launcher files and ``__main__.py`` are not required.  For a uv
workspace member the version constraints on its internal dependencies are
checked as well.
A project that packages for Linux is checked for Linux too (see
:ref:`compliance_checking`).

Use this command to verify a freshly cloned project, or to diagnose issues
after a compliance failure during a build.

For the complete list of rules and what each one requires, see
:ref:`compliance_checking`.

**Options**

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Option
     - Description
   * - ``--verbose``, ``-v``
     - Enable verbose (DEBUG-level) logging.
   * - ``--package``, ``-p NAME``
     - uv workspace only: check this member (repeatable).  See
       :ref:`cli_targets`.
   * - ``--all-packages``
     - uv workspace only: check every member, libraries first.
   * - ``--help``
     - Show command help and exit.

----

``test``
---------

Run the project test suite.

.. code-block:: bash

    scaldys-project test [OPTIONS]

**What it does**

Runs ``uv run pytest -v --durations=0 --cov --cov-report=xml`` in the current
working directory. The complete command syntax is displayed in the terminal
output before execution. Exits with the same return code as pytest (``0`` on
success, non-zero on failure).

In a uv workspace, each selected member runs its own tests in its own
environment, from the workspace root::

    uv run --package <member> pytest <member>/tests -v --durations=0 --cov --cov-report=xml

At a virtual workspace root with no member selected, ``uv run pytest ...``
runs once at the root, using the root ``[tool.pytest.ini_options]
testpaths``.

Pass pytest arguments directly if you need custom behaviour
(e.g. ``uv run pytest -k my_test``).

**Options**

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Option
     - Description
   * - ``--package``, ``-p NAME``
     - uv workspace only: test this member (repeatable).  See
       :ref:`cli_targets`.
   * - ``--all-packages``
     - uv workspace only: test every member, libraries first.
   * - ``--help``
     - Show command help and exit.

----

``ci all``
-----------

Run every CI quality check in sequence, continuing regardless of errors.

.. code-block:: bash

    scaldys-project ci all

**What it does**

Executes the following steps in order, each mirroring the corresponding
GitHub Actions job step. The syntax for each underlying command is displayed
in the terminal output:

1. ``uv run ruff check .`` — Python lint
2. ``uv run ruff format --diff .`` — format check (no rewrite)
3. ``uv sync && uv run pyright ./src ./tests`` — Python type checking, once
   per platform (see ``ci typecheck``)
4. ``uv run mdformat --check <targets>`` — Markdown format check
5. ``uv run sphinx-lint docs/`` — RST documentation lint

If any step fails, the command continues to the next one. After all steps have
been attempted, ``scaldys-project`` exits with code ``1`` if any failure
occurred, and displays a summary of the failed steps.

The dependency audit is not one of the steps; ``ci all`` ends with a note to
run ``ci audit`` separately (see below).

All ``ci`` commands run at the **project root**, found by walking up from
the current directory to the first ``pyproject.toml``, so they give the same
result from any subfolder.  In a uv workspace they run once at the
**workspace root**, also when started inside a member; the typecheck and
doclint steps then cover every member (see ``ci typecheck`` and
``ci doclint`` below).

----

``ci lint``
------------

Run ruff in lint mode.

.. code-block:: bash

    scaldys-project ci lint

Executes ``uv run ruff check .`` at the project (or workspace) root.  Exits
with ruff's return code.

----

``ci format``
--------------

Check code formatting without rewriting files.

.. code-block:: bash

    scaldys-project ci format

Executes ``uv run ruff format --diff .``.  Reports formatting differences
and exits non-zero if any file would be changed.  To actually reformat,
run ``uv run ruff format .`` directly.

----

``ci typecheck``
-----------------

Run pyright type checking.

.. code-block:: bash

    scaldys-project ci typecheck

Executes ``uv sync`` followed by ``uv run pyright ./src ./tests``.  The
``uv sync`` step ensures the virtual environment is up to date before
pyright inspects installed stubs.

In a uv workspace it runs ``uv sync --all-packages`` instead (a bare
``uv sync`` in a member would uninstall the other members).  Then:

- if the root ``pyproject.toml`` has a ``[tool.pyright]`` table, it runs
  ``uv run pyright`` without paths, so that table's ``include`` decides
  what is checked;
- otherwise it passes every member's source root and ``tests/`` folder, for
  example ``uv run pyright packages/app/src packages/app/tests ...``.

**One run per platform.**  pyright checks the code as it behaves on one
platform: ``sys.platform`` and ``os.name`` checks, and the platform modules of
the standard library (``winreg``, ``fcntl``), are evaluated for the computer it
runs on.  A code path that only another platform reaches is not checked, and
CI on that platform finds its errors first.  pyright never runs the code, so
``--pythonplatform`` lets any computer check for every platform, macOS
included.  ``ci typecheck`` runs pyright once for each platform of the
project:

- ``[ci] typecheck_platforms`` of the root (or project)
  ``scaldys-project.toml``, when it is set, for example
  ``["windows", "linux", "macos"]``;
- otherwise the platform scaldys-project runs on, then every platform with a
  ``[windows]`` or ``[linux]`` section in a ``scaldys-project.toml`` of the
  project (the workspace root's or a member's).  A project with no platform
  section is checked for this computer only, as before.

The run for this computer is the plain ``uv run pyright``; another platform
adds ``--pythonplatform Windows``, ``Linux`` or ``Darwin`` (macOS).  Each run
is announced (``Platform: linux``); a failing run does not stop the others,
and the step fails naming the platforms that failed:

.. code-block:: text

    Running Python type check...
      Platform: windows
      Command: uv run pyright
      0 errors, 0 warnings, 0 informations
      Platform: linux
      Command: uv run pyright --pythonplatform Linux
      src/myapp/service.py:42:16 - error: "WindowsService" is not defined
    Type check failed for: linux

pyright reads the third-party packages of the local environment: a package
installed only on another platform (a dependency with a ``sys_platform``
marker) is missing there, so the code that uses it is not fully checked.  The
result is close to, not the same as, a run on that platform.

----

``ci markdown``
-----------------

Check Markdown file formatting with mdformat.

.. code-block:: bash

    scaldys-project ci markdown

Runs mdformat in check-only mode (``--check``) on discovered target Markdown
files (``README.md`` and any MkDocs documentation files in ``docs/``).
mdformat reports which files need formatting and exits non-zero if any file is
not correctly formatted.  **No files are modified.**

This mirrors the *Markdown format check* step in the GitHub Actions ``ci.yml``
workflow exactly.  The targets come from ``[format]`` in the root
``scaldys-project.toml``, and a warning is shown when they differ from the
``mdformat`` arguments in ``.github/workflows/ci.yml`` at the project (or
workspace) root.  To actually reformat Markdown files, use
``scaldys-project format markdown``.  See :ref:`markdown_formatting_guide`
for details.

----

``ci doclint``
--------------

Check RST documentation files with sphinx-lint.

.. code-block:: bash

    scaldys-project ci doclint

Executes ``uv run sphinx-lint docs/`` at the project root.  Reports RST
style and syntax issues and exits non-zero if any are found.  No files are
modified.

In a uv workspace it lints the root ``docs/`` (if present) and the
``docs/`` folder of every member in one call, for example
``uv run sphinx-lint docs/ packages/app/docs/``.

----

``ci audit``
------------

Audit the locked dependencies for known vulnerabilities.

.. code-block:: bash

    scaldys-project ci audit

Executes ``uv audit --locked --preview-features audit-command`` at the project
(or workspace) root, the command of the ``audit`` job in the GitHub Actions
``ci.yml``.  It checks the packages of ``uv.lock`` against the OSV
vulnerability database and exits non-zero if any finding is reported.
``--locked`` fails when ``uv.lock`` is missing or out of date; ``uv audit`` is
still a preview feature of uv, and the flag only silences its warning.

``ci all`` does not run it: a newly published advisory can fail the audit
without any change to the project, and the audit sends the locked package
names and versions to the OSV service.  Run it after adding or upgrading a
dependency and before a release.

----

``build all``
--------------

Run the complete end-to-end build workflow: documentation and the
distribution of the **host** platform: Windows on Windows (described below),
Linux on Linux (as ``build linux --native``, see :ref:`linux_builds`).

.. code-block:: bash

    scaldys-project build all [OPTIONS]

**What it does**

Runs compliance and pre-flight checks, then executes the following steps in
sequence, with a Rich progress bar tracking overall progress:

1. **Documentation** — builds every Sphinx unit under ``docs/``.  Skipped
   with an info message when the project has no ``docs/`` folder.
2. **Internal dependencies** (uv workspace apps only) — builds the wheels of
   the workspace members the app depends on into ``build/internal_wheels/``
   (see ``build windows`` below).
3. **Cython compilation** (if ``compiled_modules`` is non-empty) — compiles
   selected modules to ``.pyd`` extension files.
4. **Windows distribution** — mode-dependent (see ``build windows`` below).
5. **Packaging** — mode-dependent:

   - ``pyinstaller`` / ``pyruntime`` — stages artefacts and runs Inno Setup
     to produce a setup ``.exe`` in ``artifacts/windows-x86_64/installer/``.
   - ``wheel_only`` — copies each ``public_doc_dirs`` entry from
     ``build/<name>/html/`` to ``artifacts/documentation/<name>/``.

Any stage failure stops the build and reports the error.

Also performs a OneDrive synchronisation check at startup: if OneDrive is
actively syncing files in the project tree, a warning is displayed because
open file handles can cause intermittent failures during file operations.

**Options**

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Option
     - Description
   * - ``--verbose``, ``-v``
     - Enable verbose (DEBUG-level) logging.
   * - ``--package``, ``-p NAME``
     - uv workspace only: act on this member (repeatable).  See
       :ref:`cli_targets`.
   * - ``--all-packages``
     - uv workspace only: act on every member, libraries first.
   * - ``--help``
     - Show command help and exit.

----

``build docs``
---------------

Build the Sphinx documentation for the project.

.. code-block:: bash

    scaldys-project build docs [OPTIONS]

**What it does**

Scans every immediate subdirectory of ``docs/`` and builds each one as an
independent documentation unit.  The engine (Sphinx, MkDocs, …) is
auto-detected from each subdirectory's contents.

For each Sphinx unit (``source/conf.py`` present), two HTML formats are
produced: standard multi-page HTML and single-page HTML.

**Output locations**

.. code-block:: text

    build/<name>/html/          ← multi-page HTML
    build/<name>/singlehtml/    ← single-page HTML

where ``<name>`` is the subdirectory name (e.g. ``manual``,
``developer_guide``).

**Pre-flight requirement**: Sphinx (``sphinx-build``) must be installed.
Install it via the ``[docs]`` extra.

**Options**

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Option
     - Description
   * - ``--verbose``, ``-v``
     - Enable verbose (DEBUG-level) logging.
   * - ``--package``, ``-p NAME``
     - uv workspace only: act on this member (repeatable).  See
       :ref:`cli_targets`.
   * - ``--all-packages``
     - uv workspace only: act on every member, libraries first.
   * - ``--help``
     - Show command help and exit.

----

``build windows``
------------------

Build the Windows distribution for the project, without rebuilding
documentation.

.. code-block:: bash

    scaldys-project build windows [OPTIONS]

**What it does**

Reads ``deployment_mode`` from ``scaldys-project.toml`` (``[windows]``, else
``[app]``; required) and runs the corresponding distribution pipeline:

``pyinstaller`` mode
    1. Cython compilation (if ``compiled_modules`` is non-empty).
    2. PyInstaller bundles the application into ``artifacts/windows-x86_64/portable/bin/``.
    3. Binary wheel built and placed in ``dist/``.
    4. Launcher scripts, documentation (from ``build/``), and examples are
       staged into ``artifacts/windows-x86_64/portable/``.
    5. Inno Setup produces a setup ``.exe`` in ``artifacts/windows-x86_64/installer/``.

``pyruntime`` mode
    1. Cython compilation (if ``compiled_modules`` is non-empty).
    2. Binary wheel built and placed in ``dist/``.
    3. Launcher scripts, documentation, examples, ``setup_pyruntime.ps1``,
       ``uv.exe``, and the wheel are staged into ``artifacts/windows-x86_64/portable/``.
    4. Optionally (``bundle_pyruntime = true``), a PythonRuntime venv is
       pre-built at ``artifacts/windows-x86_64/pyruntime/`` with the project's own wheel
       (and its dependencies) and ``pyyaml`` installed into it.
    5. Inno Setup produces a setup ``.exe`` in ``artifacts/windows-x86_64/installer/``.

``wheel_only`` mode
    1. Cython compilation (if ``compiled_modules`` is non-empty).
    2. Binary wheel built and placed in ``dist/``.

    No installer is created.

For full details on each mode see :ref:`windows_exe`.

**uv workspace apps**: in ``pyinstaller`` and ``pyruntime`` mode, an app
member that depends on other workspace members first builds their wheels
(each member once per command run) into ``build/internal_wheels/``.  In
``pyinstaller`` mode PyInstaller then bundles them (``--paths``,
``--collect-submodules``, ``--copy-metadata``; their hooks come from their packages);
in ``pyruntime`` mode they are staged into ``artifacts/windows-x86_64/portable/wheels/``
and the offline PythonRuntime install finds them with ``--find-links``.
See :ref:`uv_workspaces`.

**Pre-flight requirements**

- ``pyinstaller`` and ``pyruntime`` modes: Inno Setup (``ISCC.exe``) must be
  installed.
- ``pyinstaller`` mode: PyInstaller must be installed (via the ``[windows]``
  extra).
- With ``compiled_modules`` (the project's, or those of a workspace member it
  bundles): MSVC must be installed.  See :ref:`cython_compilation`.

**Options**

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Option
     - Description
   * - ``--verbose``, ``-v``
     - Enable verbose (DEBUG-level) logging.
   * - ``--package``, ``-p NAME``
     - uv workspace only: act on this member (repeatable).  See
       :ref:`cli_targets`.
   * - ``--all-packages``
     - uv workspace only: act on every member, libraries first.
   * - ``--help``
     - Show command help and exit.

----

``build linux``
---------------

Build the Linux distribution: a ``.tar.gz`` with ``install.sh`` in
``artifacts/linux-<arch>/``, or the wheel only in ``wheel_only`` mode.  See
:ref:`linux_builds`.

.. code-block:: bash

    scaldys-project build linux [--arch x86_64|aarch64] [--container | --native] [OPTIONS]

**Options**

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Option
     - Description
   * - ``--arch``
     - ``x86_64`` or ``aarch64``; default: the host's.  Another architecture
       than the host's needs a container (QEMU emulation).
   * - ``--container`` / ``--native``
     - Build in a ``quay.io/pypa/manylinux_<baseline>_<arch>`` container
       (Docker) or natively.  Default: natively on Linux, in a container
       elsewhere.
   * - ``--package``, ``-p`` / ``--all-packages``
     - Select workspace members, as for the other build commands.
   * - ``--verbose``, ``-v``
     - Enable verbose (DEBUG-level) logging.

**Pre-flight requirements** (native builds): with ``compiled_modules``, a C
compiler and the Python headers (``Python.h``).  A container build needs
only Docker.  See :ref:`cython_compilation`.

``build windows`` runs on Windows only and exits with a message elsewhere.

----

``build platforms``
-------------------

Build every platform the host can build: on Windows the Windows distribution
and each of ``[linux] architectures`` in containers; on Linux the host's
architecture natively and the others in containers.

.. code-block:: bash

    scaldys-project build platforms [OPTIONS]

----

``clean all``
-------------

Remove all build, distribution and installer artefacts, as well as generated C files.

.. code-block:: bash

    scaldys-project clean all [OPTIONS]

**What it does**

Empties the ``build/``, ``dist/`` and ``artifacts/`` directories in the
project root (in a uv workspace: in each selected member) and deletes
all generated ``*.c`` files in ``src/``.  Uses Windows-resilient retry logic
to handle locked files and OneDrive synchronization.

**Options**

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Option
     - Description
   * - ``--verbose``, ``-v``
     - Enable verbose (DEBUG-level) logging.
   * - ``--package``, ``-p NAME``
     - uv workspace only: act on this member (repeatable).  See
       :ref:`cli_targets`.
   * - ``--all-packages``
     - uv workspace only: act on every member, libraries first.
   * - ``--help``
     - Show command help and exit.

----

``clean docs``
--------------

Remove documentation build output directories.

.. code-block:: bash

    scaldys-project clean docs [OPTIONS]

**What it does**

Empties the documentation build output directories under ``build/``
(e.g., ``build/manual``) without touching compiled extensions, wheels,
or installer artefacts.

**Options**

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Option
     - Description
   * - ``--verbose``, ``-v``
     - Enable verbose (DEBUG-level) logging.
   * - ``--package``, ``-p NAME``
     - uv workspace only: act on this member (repeatable).  See
       :ref:`cli_targets`.
   * - ``--all-packages``
     - uv workspace only: act on every member, libraries first.
   * - ``--help``
     - Show command help and exit.

----

``clean windows``
-----------------

Remove Windows compilation and distribution artefacts.

.. code-block:: bash

    scaldys-project clean windows [OPTIONS]

**What it does**

Empties ``build/compiled/``, ``build/internal_wheels/``,
``build/pyinstaller/`` and ``artifacts/windows-x86_64/``, removes the Windows
wheels from ``dist/``, and unlinks ``build/*.spec`` and generated
``src/**/*.c`` files.  The Linux artifacts and wheels, the documentation built
under ``build/`` and ``artifacts/documentation/`` are kept.  It also removes
``artifacts/portable/``, ``artifacts/installer/`` and ``artifacts/pyruntime/``,
the Windows folders of the layout before 0.40.

A Windows build begins with the same clean, as a Linux build begins with
``clean linux``: building one platform never removes what another built.

**Options**

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Option
     - Description
   * - ``--verbose``, ``-v``
     - Enable verbose (DEBUG-level) logging.
   * - ``--package``, ``-p NAME``
     - uv workspace only: act on this member (repeatable).  See
       :ref:`cli_targets`.
   * - ``--all-packages``
     - uv workspace only: act on every member, libraries first.
   * - ``--help``
     - Show command help and exit.

----

``clean linux``
---------------

Remove what a Linux build made: ``build/compiled/``,
``build/internal_wheels/``, ``build/pyinstaller/``, ``build/linux/``,
``artifacts/linux-<arch>/``, the Linux wheels in ``dist/`` and generated
``.c`` files.  The Windows artifacts and wheels are kept.

.. code-block:: bash

    scaldys-project clean linux [--arch x86_64|aarch64] [OPTIONS]

Without ``--arch``, every architecture of ``[linux] architectures``.

----

``publish``
-----------

Publish the binary wheel from ``dist/`` to PyPI.

.. code-block:: bash

    scaldys-project publish [OPTIONS]

**What it does**

Locates the binary wheel produced by ``build all`` in the ``dist/``
directory and uploads it to PyPI using ``uv publish``.

Before uploading, the command performs the following safety checks in order:

1. **``dist/`` exists** — exits with code ``1`` if the directory is not found.
2. **Wheel present** — exits with code ``1`` if no ``.whl`` files are in ``dist/``.
3. **No pure-Python wheel** — if every wheel in ``dist/`` ends with
   ``-none-any.whl``, the upload is refused.  Publishing a pure wheel would
   expose Cython source code on PyPI.  Run ``scaldys-project build all`` first
   to produce a binary (platform-specific) wheel.
4. **Exactly one binary wheel** — if multiple binary wheels are present,
   the command exits with code ``1``.  Run ``scaldys-project clean all``
   followed by ``build all`` to obtain a clean single-wheel ``dist/``.

On success, ``uv publish <wheel>`` is invoked to upload the wheel.  The
``--test`` flag appends ``--index testpypi`` to the ``uv publish`` call,
redirecting the upload to Test PyPI.

In a uv workspace the checks above apply to each selected member's own
``dist/``.  Members are published libraries first, so a library reaches the
index before the apps that require it.  Members with the
``Private :: Do Not Upload`` classifier are skipped with a notice.  The
wheels of internal dependencies collected in ``build/internal_wheels/`` are
never published from the app.

**Options**

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Option
     - Description
   * - ``--test``
     - Publish to `Test PyPI <https://test.pypi.org>`_ instead of PyPI.
   * - ``--package``, ``-p NAME``
     - uv workspace only: publish this member (repeatable).  See
       :ref:`cli_targets`.
   * - ``--all-packages``
     - uv workspace only: publish every member, libraries first.
   * - ``--help``
     - Show command help and exit.

.. note::
   Run ``scaldys-project build all`` before publishing to ensure a fresh
   binary wheel exists in ``dist/``.  If stale wheels have accumulated,
   run ``scaldys-project clean all`` first.

----

``format all``
--------------

Auto-format all Python and Markdown files in sequence.

.. code-block:: bash

    scaldys-project format all

Runs ``format python`` followed by ``format markdown``, continuing regardless
of errors.  Use this as a quick formatting sweep to fix any issues before
running ``ci all``.  If any step fails, a summary is displayed and the
command exits non-zero.

----

``format python``
-----------------

Auto-format Python source files with ruff.

.. code-block:: bash

    scaldys-project format python

Executes ``uv run ruff format .`` at the project (or workspace) root.
Rewrites any Python file whose
formatting differs from ruff's output.  Equivalent to ``ci format`` but
with the ``--diff`` flag removed so files are actually rewritten.

----

``format markdown``
-------------------

Auto-format Markdown files with mdformat.

.. code-block:: bash

    scaldys-project format markdown

Executes ``uv run mdformat <targets>`` on discovered target Markdown files
(``README.md`` and any MkDocs documentation files in ``docs/``).  mdformat
rewrites any unformatted files **in place**.  If no target files exist or all
files are already correctly formatted, the command exits with code ``0``.
In a uv workspace the targets come from ``[format]`` in the root
``scaldys-project.toml`` and mdformat runs at the workspace root.

Typical workflow after a ``ci markdown`` failure::

    scaldys-project format markdown
    git add -p
    git commit

See :ref:`markdown_formatting_guide` for details.

----

Global behaviour
----------------

Project root discovery
^^^^^^^^^^^^^^^^^^^^^^

The ``build``, ``check``, ``publish``, ``ci`` and ``format`` commands resolve
the project root at startup by walking up the directory tree from ``cwd``
until a ``pyproject.toml`` file is found.  You can invoke them from any
subdirectory of your project.

Outside a uv workspace, the ``test`` command runs pytest in the **current
working directory**.  Run it from the project root.

.. _cli_targets:

uv workspaces: choosing the targets
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

When the project root belongs to a uv workspace (a parent ``pyproject.toml``
with ``[tool.uv.workspace]``), ``build`` (all subcommands), ``check``,
``test`` and ``publish`` act on one or more *members*:

- ``--package NAME`` / ``-p NAME`` (repeatable) selects members by name;
- ``--all-packages`` selects every member;
- with neither, the member containing the current directory is used;
- at a virtual workspace root, with neither, the command fails (exit code
  ``2``) and lists the members.

Selected members always run in topological order (libraries before the
members that depend on them) and the run stops at the first failure.  With
more than one target each one gets a header line.  The run always ends with
a summary table (see :ref:`cli_summary`).

Outside a workspace, ``--package`` and ``--all-packages`` are an error
(exit code ``2``).

``ci`` and ``format`` do not take these options: they always run once at
the workspace root.  ``init`` refuses to run inside a workspace.  See
:ref:`uv_workspaces` for the full guide.

.. _cli_summary:

Summary table
^^^^^^^^^^^^^

``build`` (all subcommands), ``check``, ``test`` and ``publish`` end with a
summary table listing each target with its version (``[project] version`` in
its ``pyproject.toml``) and its result.  The table is printed for every run:
a whole workspace, a single member, or a standalone project.  It is also
printed after a failure, so you can see which targets succeeded, which one
failed and which were not run::

          Build summary
    ┏━━━━━━━━━┳━━━━━━━━━┳━━━━━━━━━┓
    ┃ Package ┃ Version ┃ Result  ┃
    ┡━━━━━━━━━╇━━━━━━━━━╇━━━━━━━━━┩
    │ store   │ 1.4.0   │ ok      │
    │ report  │ 0.9.2   │ failed  │
    │ app     │ 2.1.0   │ not run │
    └─────────┴─────────┴─────────┘

The *Package* column shows the project directory name.  *Version* shows
``-`` when the version cannot be read (for example a dynamic version).

Logging
^^^^^^^

By default, ``INFO``-level messages are shown via Rich's formatted console
output. They include the full command of every step, shown in dim text as
``Command: ...`` before it runs, for every command (``build``, ``publish``,
``init``, ``ci``, ``format``, ``test``); ``init`` and ``test`` add the folder
it runs in.  Arguments with spaces are quoted for the platform's shell, so a
line can be copied and run as is.
Pass ``--verbose`` / ``-v`` to any command to enable ``DEBUG``-level output,
which adds file operation and tool discovery details.

Exit codes
^^^^^^^^^^

``scaldys-project`` exits with code ``0`` on success and non-zero on failure.
Failures are always accompanied by a descriptive error message.
