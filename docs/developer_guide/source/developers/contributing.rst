.. _contributing:

************
Contributing
************

This guide covers how to set up a development environment for contributing to
``scaldys-project`` itself: cloning, testing, linting, and publishing.

For extending ``scaldys-project`` with new modules, build steps, or a new
platform builder, see :ref:`extension_points` instead.

.. contents:: On this page
   :local:
   :depth: 2


Development Setup
=================

Clone the repository and create the virtual environment with `uv
<https://docs.astral.sh/uv/>`_::

    git clone https://github.com/scaldys/scaldys-project.git
    cd scaldys-project
    uv sync --group dev

This installs the package in editable mode together with all development
dependencies (pytest, ruff, pyright, Sphinx, mdformat, etc.).

Running the Tests
-----------------

Use the ``test`` command to run the full test suite the same way CI does.
The command displays the exact syntax being executed before starting the
tests::

    scaldys-project test

This is equivalent to::

    uv run pytest -v --durations=0 --cov --cov-report=xml

For a quicker local run with terminal coverage output::

    uv run pytest --cov=scaldys_project --cov-report=term-missing

Test Layout
-----------

The tests are split in two folders:

- ``tests/unit/`` mirrors the package one module to one test module:
  ``src/scaldys_project/common/config.py`` is tested in
  ``tests/unit/common/test_config.py``.  A unit test calls the functions and
  classes of its module directly; small projects in ``tmp_path``, external
  programs replaced by mocks, and short runs of the test's own Python
  interpreter (``sys.executable``) are fine.
- ``tests/integration/`` holds the tests that go through the command line
  (``CliRunner``), run a real external program (``sh``, ``uv build``,
  PyInstaller, Docker, the host's C compiler) or a whole build.

Every test module marks its tests with ``pytestmark = pytest.mark.unit`` or
``pytest.mark.integration``; unregistered markers fail the run
(``--strict-markers``).  Run one kind only with ``uv run pytest -m unit`` or
``uv run pytest -m integration``.

Tests marked ``slow`` run a real build (``uv build``, PyInstaller), with ``uv``
on ``PATH``.  Skip them with ``uv run pytest -m "not slow"``.  Tests marked
``docker`` build in a Linux container and are skipped when Docker does not run.

Fixtures and helpers:

- ``tests/conftest.py`` holds the fixtures every test can use, such as
  ``tmp_workspace``, a virtual workspace with a library and an app member, and
  ``info_logs``, which captures log records from INFO up.  A sub-folder's
  ``conftest.py`` holds the fixtures only its tests use.
- ``fake_uv`` (in ``tests/conftest.py``) patches ``shutil.which`` so that
  only a fake ``uv`` is found (every other tool is not), and records the
  commands of every build environment instead of running them; with
  ``build_windows(project, monkeypatch)`` of ``tests/helpers.py`` a unit test
  runs a whole ``build_distribution()`` and checks the commands it ran.
- ``tests/helpers.py`` holds the plain helper functions, such as
  ``make_member``, ``write_file`` and the sample Linux applications.

Every command needs a valid ``scaldys-project.toml``, so a test that runs a
command on a project it creates must write one: ``write_config(path, text)``
of ``tests/helpers.py`` writes *text* with ``[app] deployment_mode`` added
when it sets none.  ``tests/integration/test_cli_config.py`` covers the startup
check, ``config`` and ``config new``; ``tests/integration/test_cli_init.py``
covers ``init``.

Linting, Type Checking, and Formatting
----------------------------------------

Use the ``ci`` commands to run all quality checks locally.  These are
**check-only**: they detect problems but never modify files, mirroring the
GitHub Actions pipeline exactly. Each command logs the complete subprocess
syntax before execution::

    scaldys-project ci all          # run every step; continues on error
    scaldys-project ci lint         # ruff check only (Python lint)
    scaldys-project ci format       # ruff format --diff (check, no rewrite)
    scaldys-project ci typecheck    # pyright only (Python type check)
    scaldys-project ci markdown     # mdformat --check (check, no rewrite)
    scaldys-project ci doclint      # sphinx-lint on docs/ (RST lint)
    scaldys-project ci audit        # uv audit on uv.lock (not in ci all)

Run these from the root of the ``scaldys-project`` repository.  If
``scaldys-project ci all`` passes, the GitHub Actions run will too, except for
the dependency audit, which ``ci all`` leaves out on purpose: a newly published
advisory can fail it without any code change, and it sends the locked package
names and versions to the OSV service.  After adding or upgrading a dependency,
run it yourself::

    scaldys-project ci audit         # known vulnerabilities in uv.lock (OSV)
    uv tree --outdated --depth 1     # newer versions of the direct dependencies

``ci audit`` runs ``uv audit --locked --preview-features audit-command``, the
command of the ``audit`` job in ``.github/workflows/ci.yml``.

A finding is fixed by upgrading (``uv lock --upgrade-package <package>``);
ignoring one (``--ignore``, ``--ignore-until-fixed`` in the CI job) needs a
reason and a review date.

When a ``ci`` step reports failures, use the corresponding ``format`` command
to fix the files in place::

    scaldys-project format python   # rewrite Python files with ruff format
    scaldys-project format markdown # rewrite Markdown files with mdformat
    scaldys-project format all      # rewrite both (continues on error)

After formatting, stage and commit the changes, then re-run ``ci all`` to
confirm everything is clean.

See `Markdown formatting <https://scaldys.github.io/scaldys-project/topics/markdown_formatting.html>`_ in the User Guide for the full technical explanation of
how ``ci markdown`` and ``format markdown`` work, how target markdown files
are discovered (``README.md`` and MkDocs documentation), and how local behaviour
compares to GitHub Actions.

Building the Documentation Locally
------------------------------------

The documentation has three parts:

* ``docs/user_guide/`` — the User Guide (Sphinx), published at the site root
  and shipped with the builds (``public_doc_dirs``);
* ``docs/developer_guide/`` — this Developer Guide (Sphinx), published under
  ``/developer_guide/``;
* ``docs/design/`` — the design documents (Markdown, formatted with
  ``mdformat``), linked from :ref:`architecture`.

Build both guides, with warnings as errors as in CI::

    uv run sphinx-build -W -b html docs/user_guide/source build/user_guide/html
    uv run sphinx-build -W -b html docs/developer_guide/source build/developer_guide/html

or with ``scaldys-project`` itself, which builds every documentation unit
under ``docs/``::

    uv run scaldys-project build docs

Or via the convenience wrapper of one guide::

    cd docs/user_guide && make html

Versioning, Building, and Publishing
--------------------------------------

For the complete release procedure — PyPI Trusted Publishing setup, GitHub
environment configuration, workflow files, version bump, and TestPyPI dry run
— see :ref:`publishing`.

Quick reference for a local build::

    uv build

Testing Changes Against a Consuming Project
--------------------------------------------

When developing a feature in ``scaldys-project``, you can validate it against
a real consuming project without publishing to PyPI.  From inside the consuming
project, point it at your local ``scaldys-project`` checkout::

    # From inside the consuming project
    uv add --dev "scaldys-project @ path/to/scaldys-project"

Or install in editable mode so any change to ``scaldys-project`` source is
picked up immediately without reinstalling::

    uv add --dev --editable "path/to/scaldys-project"


Reporting Issues
================

Please report bugs and feature requests on the GitHub issue tracker:

https://github.com/scaldys/scaldys-project/issues
