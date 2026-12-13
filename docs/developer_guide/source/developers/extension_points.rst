.. _extension_points:

****************
Extension Points
****************

This page describes how to extend ``scaldys-project`` — either by configuring
new behaviour from a consuming project, or by modifying the codebase itself.

Before reading this page, the :ref:`architecture` page provides the structural
context that makes the extension points below easier to follow.

.. contents:: On this page
   :local:
   :depth: 2


Design Conventions
==================

Understanding these patterns before modifying the code prevents accidentally
breaking the design:

- **Three-class composition, not inheritance.**  Each platform has an
  ``Environment`` class (paths + tool discovery), one or more step classes
  (``Compiler``, ``Packager``), and a thin ``Builder`` orchestrator.  Logic
  is added to the appropriate class, not to the orchestrator.

- **Steps list as data.**  ``WindowsBuilder.main()`` keeps its pipeline as a
  plain ``list`` of ``(label, callable)`` pairs.  This makes the sequence
  explicit and easy to extend without subclassing.

- **Config is loaded once per build.**  ``load_config()`` is called inside
  ``BaseBuildEnvironment.__init__`` and stored as ``self.config``.  No build
  component re-reads ``scaldys-project.toml`` at runtime.  (The startup
  check of ``ConfigGuardGroup`` validates it once before the command runs.)
  Extend ``config.py`` if new configuration keys are needed.  New keys are
  merged over the workspace root's file automatically; a workspace-wide
  section is added to ``WORKSPACE_SECTIONS``, like ``[format]`` and ``[ci]``.
  A new key of an existing section appears in ``scaldys-project config``
  automatically (it lists the dataclass fields); add it to
  ``render_config()`` in ``common/config_file.py`` (commented out, with its
  default) so ``config new`` documents it, and to ``scaldys-project.toml``.

- **Platform code stays in its module.**  The pipeline shared by every
  platform is ``common/build.py``; Windows-specific logic lives in
  ``platforms/windows.py``, Linux-specific logic in ``platforms/linux.py`` and
  ``platforms/container.py``.  ``windows/builder.py`` only re-exports, for
  older imports.  Adding a platform means adding a module, without touching
  the others (see *Adding a New Platform*).

- **External tools are validated early.**  ``pre_flight_checks()`` is always
  the first step in the pipeline.  New steps that require external tools must
  add the corresponding validation there, not inline.


Adding a New Cython Module to a Consuming Project
==================================================

Compiled modules are declared in the consuming project's ``scaldys-project.toml``,
not in ``scaldys-project`` itself.  To add a module:

1. Add the dotted module name to the ``compiled_modules`` list::

       [cython]
       compiled_modules = ["mypackage.hot_path", "mypackage.parser"]

2. ``Compiler.run_cython()`` reads this list at build time and passes it to
   ``compile_runner.py`` via ``setup()`` → ``cythonize()``.  No changes to
   ``scaldys-project`` are needed.

The ``source_root`` key (default ``src``) tells the compiler where your
package lives relative to the project root::

    [cython]
    source_root = "src"
    compiled_modules = ["mypackage.fast_module"]

See `Configuration <https://scaldys.github.io/scaldys-project/topics/configuration.html>`_ in the User Guide for the full ``scaldys-project.toml`` reference.


Adding a New Build Step to ``WindowsBuilder.main()``
=====================================================

``main()`` keeps its pipeline in a plain list of ``(description, callable)``
pairs (``platforms/windows.py``, the ``steps`` list of ``_distribution_steps()``):

.. code-block:: python

    steps = [
        ("Pre-flight checks", lambda: self.env.pre_flight_checks(...)),
        ("Cleaning build directories", self.clean),
        ("Building documentation", self.build_docs),
        ("Building executable", self.build_exe),
        ("Building installer", self.build_installer),
    ]

To insert a new step:

1. Implement the logic as a method on ``WindowsBuilder`` (or delegate to a
   new helper class that holds a reference to ``self.env``).
2. Append or insert a ``(label, self.new_step)`` tuple in the ``steps`` list
   at the appropriate position.
3. If the step requires an external tool, add a corresponding
   ``require_<tool>=True`` kwarg to the ``pre_flight_checks()`` call at the
   top of ``steps``, and teach ``WindowsBuildEnvironment.pre_flight_checks()``
   to validate it.


Adding a New Platform
=====================

The shared pipeline (``common/build.py``: staging, Cython, the wheel,
PyInstaller) is the same on every platform; a platform adds an environment, a
packager and a builder in ``platforms/<platform>.py``.  Linux
(``platforms/linux.py``) is the worked example; macOS is expected to plug in
the same way (an ``.app`` from PyInstaller, a ``.dmg`` or ``.pkg``, signing and
notarisation).

1. **A** ``BuildEnvironment`` **subclass** with ``platform_name`` set to the
   name of its configuration section.  ``platform_config``,
   ``deployment_mode`` and ``exe_name`` then come from that section, with
   ``[app]`` as the fallback::

       class MacosBuildEnvironment(BuildEnvironment):
           platform_name = "macos"

           def pre_flight_checks(self, **kwargs) -> None: ...   # hdiutil, codesign
           def check_compliance(self, require_exe: bool = False) -> None: ...

   Override ``icon_file_path`` (``.icns``) if PyInstaller needs an icon, and
   ``repair_wheel()`` if compiled wheels need a fix-up (``delocate`` on macOS,
   as ``auditwheel`` on Linux).  Point ``dist_exe_dir_path`` at a directory of
   the platform (``artifacts/macos-<arch>/portable``) so its build does not
   overwrite another platform's.

2. **A packager** that turns the output of the pipeline into what the
   platform installs.  It satisfies the ``platforms.Packager`` protocol: a
   ``build()`` method.  Platform files that a project may replace are
   templates in ``platforms/templates/<platform>/`` (package data), rendered
   with ``@KEY@`` placeholders like the Linux scripts.

3. **A builder** (``BaseBuilder`` subclass) with ``compiler = Compiler(env)``,
   the packager, a ``clean_<platform>()`` that leaves other platforms'
   artifacts alone, ``build_internal_deps()`` delegating to
   ``common.build.build_internal_deps`` with a builder of the same platform,
   and ``build_distribution()`` / ``main()`` running a ``steps`` list.

4. **The configuration**: a ``<Platform>Config`` dataclass in
   ``common/config.py``, registered on ``BuildConfig`` and in
   ``BuildConfig.platform()``, read with the ``[app]`` fallback in
   ``load_config()``.  Add the section to ``SECTIONS`` and to the platforms
   of ``_check_deployment_mode_set()`` (``deployment_mode`` is required in
   ``[app]`` or in every platform section) and ``setting_source()``, to
   ``_DEFAULTS`` of ``cli/commands/cmd_config.py``, and to
   ``render_config()``.

5. **The commands** in ``cli/commands/cmd_build.py`` (``build <platform>``,
   ``build all`` for the host, ``build platforms``) and ``cmd_clean.py``;
   ``host_platform()`` in ``platforms/__init__.py`` already names ``macos``.

Tests: the configuration, the layout of the package from a fake PyInstaller
output (``tests/unit/platforms/test_linux.py`` shows how), the command line with the
builders patched, and a real build marked ``slow`` that runs on the platform
only.

---

For the contributor workflow (cloning, testing, publishing), see
:ref:`contributing`.
