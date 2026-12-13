.. _architecture:

************
Architecture
************

This page is the overview of the code of ``scaldys-project``.  The detailed
design — how the parts work and why — is in the design documents in
`docs/design/ <https://github.com/scaldys/scaldys-project/tree/main/docs/design>`_:

* `architecture.md <https://github.com/scaldys/scaldys-project/blob/main/docs/design/architecture.md>`_ — the build pipeline: environments,
  step classes and builders, the execution flow of ``build all``,
  configuration loading, and why Cython runs in a subprocess.
* `uv-workspaces.md <https://github.com/scaldys/scaldys-project/blob/main/docs/design/uv-workspaces.md>`_ — workspace discovery, internal
  dependencies, target selection and the internal wheels.
* `init-command.md <https://github.com/scaldys/scaldys-project/blob/main/docs/design/init-command.md>`_ — how ``init`` downloads, copies and
  renames scaldys-template.
* `markdown-formatting.md <https://github.com/scaldys/scaldys-project/blob/main/docs/design/markdown-formatting.md>`_ — mdformat, the
  selection of Markdown files and CI drift detection.


Packages and dependency rules
-----------------------------

The packages under ``src/scaldys_project/``, from the outside in:

* ``cli/`` — commands and argument handling only; may import every package
  below.
* ``windows/`` — the Windows build pipeline (``builder.py`` re-exports
  ``platforms/windows.py`` for older imports); may import ``platforms/`` and
  ``common/``.
* ``platforms/`` — the platform targets (Windows, Linux, manylinux container)
  and their templates; may import ``common/`` only.
* ``common/`` — configuration, workspace, documentation, compilation and
  type-check steps; imports no other package of the project.

The module layout:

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


Three cooperating responsibilities
----------------------------------

The build commands are built from three kinds of classes:

* **Environment** (``WindowsBuildEnvironment``, ``LinuxBuildEnvironment``) —
  discovers tools and paths and runs the pre-flight and compliance checks.
* **Step classes** (``Compiler``, ``WindowsPackager`` / ``LinuxPackager``,
  ``DocumentationBuilder``) — each owns one slice of the work and gets its
  shared state from the environment.
* **Builder** (``WindowsBuilder``, ``LinuxBuilder``) — a thin orchestrator:
  ``main()`` runs an ordered list of ``(label, callable)`` steps, and the CLI
  can also call each step on its own.

The configuration (``scaldys-project.toml``) is loaded and validated once,
before any command runs, and then passed down through the environment.

---

To extend the system with new modules, build steps or a new platform, see
:ref:`extension_points`.  For the contributor workflow (setup, tests,
publishing), see :ref:`contributing`.
