.. _architecture:

************
Architecture
************


``scaldys-project`` is built around **three cooperating responsibilities**:

* **Environment** — discovers tools and paths, runs pre-flight checks.
* **Builder** — orchestrates the high-level pipeline steps.
* **Step classes** (``Compiler``, ``Packager``, ``DocumentationBuilder``) —
  each owns one slice of the work and depends on the environment for shared
  state.

The module layout mirrors this split:

.. code-block:: text

    src/scaldys_project/
    ├── __main__.py             # minimal entry point — imports app from cli/
    ├── cli/
    │   ├── cli.py              # Typer app, logging setup, command wiring
    │   ├── config_guard.py     # ConfigGuardGroup: no command runs without a valid
    │   │                       #   scaldys-project.toml (except --help, init, config)
    │   ├── utils.py            # shared Console, find_project_root(), workspace target
    │   │                       #   resolution (resolve_targets, run_for_targets)
    │   └── commands/
    │       ├── cmd_build.py    # build subcommands (all, docs, windows, linux, platforms)
    │       ├── cmd_clean.py    # clean subcommands (all, docs, windows, linux)
    │       ├── cmd_config.py   # config (show the settings) and config new (create the file)
    │       ├── cmd_check.py    # check command
    │       ├── cmd_ci.py       # ci subcommands (all, lint, format, typecheck, markdown, doclint)
    │       ├── cmd_format.py   # format subcommands (all, python, markdown)
    │       ├── cmd_init.py     # init command — project scaffolding from scaldys-template
    │       ├── cmd_publish.py  # publish command
    │       └── cmd_test.py     # test command
    ├── common/
    │   ├── base.py             # BaseBuildEnvironment, BaseBuilder
    │   ├── build.py            # the shared pipeline: BuildEnvironment, Compiler,
    │   │                       #   copy_public_docs, build_internal_deps
    │   ├── compile_runner.py   # Cython/setuptools build script (run as subprocess)
    │   ├── compiler_check.py   # pre-flight: the C toolchain of Cython (MSVC, gcc + Python.h)
    │   ├── config.py           # scaldys-project.toml loading, validation and dataclasses
    │   ├── config_file.py      # render_config(): the text of a new scaldys-project.toml
    │   ├── docs.py             # DocumentationBuilder (Sphinx)
    │   ├── typecheck.py        # the platforms of ci typecheck (pyright --pythonplatform)
    │   ├── utils.py            # Retry-safe file operations, log_command()
    │   └── workspace.py        # uv workspace discovery: Workspace, Member
    ├── platforms/
    │   ├── __init__.py         # host_platform(), the Packager protocol
    │   ├── windows.py          # WindowsBuildEnvironment, WindowsPackager, WindowsBuilder
    │   ├── linux.py            # LinuxBuildEnvironment, LinuxPackager, LinuxBuilder
    │   ├── container.py        # Linux builds in a manylinux container (Docker)
    │   └── templates/linux/    # install.sh, uninstall.sh, setup_pyruntime.sh
    └── windows/
        └── builder.py          # re-exports the above, for older imports

The Three-Class Composition Pattern
-------------------------------------

The composition is the same on every platform; for Windows:

.. code-block:: text

    WindowsBuilder
    ├── env: WindowsBuildEnvironment   (paths, tool discovery, pre-flight)
    ├── doc_builder: DocumentationBuilder   (Sphinx)
    ├── compiler: Compiler                  (Cython → .pyd/.so, wheel, PyInstaller)
    └── packager: WindowsPackager           (examples, helpers, Inno Setup)

and for Linux ``LinuxBuilder`` with a ``LinuxBuildEnvironment``, the same
``Compiler`` and a ``LinuxPackager`` (the ``.tar.gz`` with ``install.sh``).

**BuildEnvironment** (``common/build.py``)
    Extends ``BaseBuildEnvironment`` with what every platform shares: the
    staging and wheel paths, ``pyinstaller_exe_path`` (the ``pyinstaller``
    script of the environment), the internal workspace dependencies, and the
    hooks a platform overrides: ``platform_name`` (its configuration
    section, giving ``platform_config``, ``deployment_mode`` and
    ``exe_name`` with the ``[app]`` fallback, and ``console``, the
    ``--console`` / ``--windowed`` choice, always console on Linux),
    ``icon_file_path`` and
    ``repair_wheel()``.

**WindowsBuildEnvironment** (``platforms/windows.py``)
    Adds Inno Setup discovery (``innosetup_exe_path``), the Windows packaging
    paths (``script_dir_path``, ``dist_setup_dir_path``, the ``.ico``) and
    the Windows pre-flight and compliance checks.

**LinuxBuildEnvironment** (``platforms/linux.py``)
    Adds the target architecture and glibc baseline, the paths under
    ``artifacts/linux-<arch>/``, the script templates, the Linux checks and
    ``repair_wheel()`` with ``auditwheel``.

**Compiler** (``common/build.py``)
    Owns the Cython + PyInstaller sub-pipeline.  ``run_cython()`` stages
    source files, compiles declared modules (MSVC on Windows, the default
    compiler elsewhere), and excludes the ``.py`` originals of the compiled
    modules, found by the platform's extension suffixes.  ``run_pyinstaller()``
    then bundles the staged tree into a standalone executable.
    ``_build_wheel()`` builds the wheel from the staged tree, passes it to
    ``env.repair_wheel()`` and returns its path.

**WindowsPackager** (``platforms/windows.py``; ``Packager`` is its former name)
    Owns the distribution-layout step and installer creation.
    ``prepare_examples()`` and ``prepare_windows_files()`` assemble the final
    directory tree; ``run_innosetup()`` invokes ``ISCC.exe`` to produce the
    ``.exe`` installer.

**DocumentationBuilder** (``common/docs.py``)
    Shared across platforms.  Builds all documentation units found under
    ``docs/`` using ``sphinx-build``.

**LinuxPackager** (``platforms/linux.py``)
    ``stage()`` lays out the archive's directory in ``build/linux/``, rendering
    the scripts; ``archive()`` writes the ``.tar.gz`` with Unix permissions.

**WindowsBuilder** (``platforms/windows.py``; ``LinuxBuilder`` likewise)
    Thin orchestrator.  Its ``main()`` method defines an ordered ``steps``
    list and drives the Rich progress bar.  Each step is a ``(label, callable)``
    pair.  Individual step methods (``build_docs``, ``build_internal_deps``,
    ``build_exe``, ``build_installer``) are also exposed so the CLI can
    invoke them independently.


Execution Flow
--------------

Tracing what happens when ``scaldys-project build all`` is run:

1. **Module load** — ``__main__.py`` is the minimal entry point; it imports
   ``app`` from ``cli/cli.py``, which sets up logging and wires all command
   modules.  ``app`` uses ``ConfigGuardGroup`` (``cli/config_guard.py``):
   before any command runs, it resolves the targets from the arguments and
   calls ``load_config()`` for each.  A missing or invalid
   ``scaldys-project.toml`` stops the run with exit code ``1`` and a message
   naming the file and how to fix it.  ``--help`` at any level, a group
   without a subcommand, ``init`` and ``config`` skip the check.  The
   arguments are saved in ``parse_args()``, because Typer's group callback
   runs before a subcommand's ``--help`` is parsed.  When the ``build_all`` command is invoked,
   ``resolve_targets_or_exit()`` (from ``cli/utils.py``) returns the project
   directories to build.  Outside a uv workspace that is the single directory
   found by ``find_project_root()``, which walks up from ``cwd`` until it
   finds a ``pyproject.toml`` file.  In a workspace it is the selected
   members, in topological order (see *uv Workspaces* below).

2. **Builder instantiation** — ``run_for_targets()`` calls the command's
   action once per target directory, which runs
   ``WindowsBuilder(path, verbose=verbose).main(...)``.  The constructor chain:

   a. ``WindowsBuilder.__init__`` creates a ``WindowsBuildEnvironment``.
   b. ``WindowsBuildEnvironment.__init__`` calls ``super().__init__()``
      (``BaseBuildEnvironment``), which reads ``pyproject.toml`` for ``name``
      and ``version``, looks up the uv workspace with ``find_workspace()``,
      calls ``load_config()`` to read ``scaldys-project.toml`` (merged over
      the workspace root's file for a member), resolves ``.python-version``
      (member first, then workspace root), and discovers shared tools
      (``sphinx-build``).
   c. Back in ``WindowsBuildEnvironment``, Windows-specific tools are
      discovered (``pyinstaller.exe``, ``ISCC.exe``) and Windows-specific
      paths are resolved from the loaded config.
   d. ``WindowsBuilder.__init__`` then creates the three step objects:
      ``DocumentationBuilder(env)``, ``Compiler(env)``, ``Packager(env)``.

3. **Pipeline execution** — ``builder.main(console=console)`` assembles the
   ``steps`` list (via ``_distribution_steps(require_sphinx=True)``) and
   drives a Rich progress bar through each entry in order.  The step list is
   mode-dependent:

   .. code-block:: python

       steps = [
           ("Checking project compliance", ...),
           ("Pre-flight checks",           lambda: self.env.pre_flight_checks(...)),
           ("Cleaning build directories",  self.clean),
           ("Building documentation",      self.build_docs),    # omitted when there is no docs/
           ("Building internal dependencies", self.build_internal_deps),  # workspace apps only
           ("Building distribution",       self.build_exe),     # Cython + wheel (+ PyInstaller in Mode 1)
           # ("Building installer", self.build_installer),      # omitted in wheel_only mode
       ]

   Any exception raised by a step aborts the pipeline and surfaces the error
   via the Rich console.

4. **Individual commands** — ``build docs`` and ``build windows`` each
   instantiate ``WindowsBuilder``, call ``env.pre_flight_checks()`` with
   the specific tool flags they need, and invoke the appropriate step methods
   directly, bypassing the full pipeline.  Dedicated ``clean`` commands
   invoke ``builder.clean_docs()``, ``builder.clean_windows()``, or
   ``builder.clean_all()`` directly.


Configuration Loading
---------------------

``common/config.py`` provides the single
``load_config(project_path, workspace_root=None)`` function.  It is called once inside ``BaseBuildEnvironment.__init__`` and its
result is stored as ``self.config``.

.. code-block:: text

    scaldys-project.toml  ──▶  load_config()  ──▶  BuildConfig
                                              ├── cython: CythonConfig
                                              │       compiled_modules: list[str]
                                              │       source_root: str
                                              ├── docs: DocsConfig
                                              │       public_doc_dirs: list[str]
                                              ├── windows: WindowsConfig
                                              │       script_dir: str
                                              │       deployment_mode: str
                                              │       bundle_pyruntime: bool
                                              │       exe_name: str | None
                                              │       console: bool
                                              └── format: FormatConfig
                                                      markdown_targets: list[str] | None

``read_config_data()`` reads the project's file and, for a workspace member,
the root's.  When neither exists it raises ``ConfigNotFoundError``; there are
no implicit defaults for the whole file.  ``tomllib`` parses each file and
each section is mapped to the corresponding dataclass; any missing key falls
back to its dataclass default.  Every validation error is a ``ConfigError``
(a ``RuntimeError``).  After the value checks, ``_check_deployment_mode_set()``
requires ``deployment_mode`` in ``[app]`` or in both ``[windows]`` and
``[linux]``, except at a virtual workspace root (``is_virtual_root()``).

``setting_source()`` tells where a merged value comes from (the project, the
workspace root, ``[app]`` or the default); ``config`` uses it for its table.

When ``workspace_root`` is given and differs from ``project_path`` (a uv
workspace member), the root ``scaldys-project.toml`` is read first and the
member's file is merged over it section by section, key by key
(``_merge_config()``).  The workspace-wide sections, ``[format]`` and
``[ci]`` (``WORKSPACE_SECTIONS``), are always taken from the root.  The
merged result is validated like a single file.

``ci typecheck`` reads ``[ci]`` of the root and, when ``typecheck_platforms``
is unset, the raw files of the root and every member
(``common/typecheck.py``, ``declared_platforms()``): a ``[windows]`` or
``[linux]`` section declares a platform, even one that only takes defaults.
``typecheck_platforms()`` returns the platforms in order, this computer's
first; ``pyright_platform_args()`` gives ``--pythonplatform`` for the others.
``cmd_ci._run(check=False)`` lets every platform run before the step fails.

The config object is accessed throughout the codebase via ``self.env.config``
(for step classes) or ``self.config`` (inside ``BaseBuildEnvironment``
subclasses).  No component re-reads the file at runtime — the single load at
construction time is the authoritative source.


Why *compile_runner.py* Runs as a Subprocess
-----------------------------------------------

``setuptools.setup()`` is designed to be called once as the main entry point
of a script.  It reads directly from ``sys.argv``, modifies global
``distutils`` and ``sys.modules`` state, and is not safe to call from inside
a long-running process.  Invoking it inside the parent ``scaldys-project``
process would corrupt its ``sys.argv`` and import state.

Running it as a subprocess solves this cleanly::

    python -P -m scaldys_project.common.compile_runner build_ext \
        --build-lib <path> --compiler=msvc

The child process receives a controlled ``sys.argv``, starts with a clean
import state, and exits after ``setup()`` completes — leaving the parent
process unaffected.

The ``-P`` flag additionally prevents Python from prepending the current
working directory to ``sys.path``, so only installed packages and the staging
directory influence the build, regardless of what the parent process has on
its path.

The child process reads its ``compiled_modules`` and ``source_root``
through the same ``load_config()`` (with the workspace root found by
``find_workspace()``), so a member's Cython settings match the parent's.

The deferred Cython import in ``compile_runner.py`` (inside the
``if __name__ == "__main__":`` block) is a direct consequence of this design:
the module can be safely scanned by import tools and test runners without
requiring the ``[cython]`` extra to be installed.

uv Workspaces
-------------

``common/workspace.py`` reads uv workspace metadata; it never runs uv.

.. code-block:: text

    find_workspace(start)  ──▶  Workspace
                                ├── root: Path
                                ├── is_virtual_root: bool
                                └── members: dict[canonical name, Member]
                                        name, path, version, package_name,
                                        internal_deps: dict[name, SpecifierSet | None],
                                        private: bool

- ``find_workspace_root()`` walks up to the nearest ``pyproject.toml`` with
  ``[tool.uv.workspace]``.  ``find_workspace()`` returns ``None`` when the
  nearest project is neither the root nor a member (e.g. it is excluded).
- Members come from the ``members`` globs minus ``exclude``, keeping
  directories with a ``pyproject.toml``; a root with ``[project]`` is a
  member too.
- A dependency is internal when its name has a ``{ workspace = true }``
  source in the member's or the root's ``[tool.uv.sources]`` and names a
  member.
- ``topological_order()`` puts dependencies first and raises
  ``WorkspaceError`` on cycles or unknown names; ``internal_closure()``
  returns a member's transitive internal dependencies.

The CLI resolves targets with ``resolve_targets()`` and runs them with
``run_for_targets()``, which stops on the first failure, prints a header per
target when there is more than one, and always ends with a summary table
(package, version read from ``pyproject.toml``, result).

On the build side, ``BaseBuildEnvironment`` exposes ``workspace``,
``workspace_root_path`` and ``workspace_member``;
``BuildEnvironment`` adds ``internal_closure()``,
``_check_internal_constraints()`` (used by ``check_compliance()``) and
``internal_wheels_dir_path``.  ``build_internal_deps()`` (``common/build.py``,
called by ``WindowsBuilder`` and ``LinuxBuilder``) creates a builder of the
same platform per closure member, runs its ``clean``,
``run_cython`` and ``_build_wheel``, and copies the wheel to
``build/internal_wheels/``.  The module-level ``_BUILT_WHEELS`` cache
(cleared with ``reset_built_wheels()``) makes each member build once per
process; ``Compiler.build()`` registers a member's own wheel there too.

---

To extend the system with new modules, build steps, or a new platform builder,
see :ref:`extension_points`.  For the contributor workflow (cloning, testing,
publishing), see :ref:`contributing`.  For the design of the ``init`` project
scaffolding command, see :ref:`init_command_internals`.
