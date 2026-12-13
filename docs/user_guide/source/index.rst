.. scaldys-project user guide master file

Welcome to scaldys-project's User Guide!
=========================================

``scaldys-project`` automates the complete distribution pipeline of Python
projects on Windows and Linux — from Sphinx documentation through Cython
compilation to PyInstaller bundling, Inno Setup installers and Linux archives —
all driven by a single command.

If you are starting a new project, `scaldys-template
<https://github.com/scaldys/scaldys-template>`_ gives you a ready-to-use
project scaffold with ``scaldys-project`` already integrated: packaging
scripts, Sphinx documentation, CI/CD workflows, and a working
``scaldys-project.toml`` — nothing to wire up manually.

Start with the :ref:`overview` for a high-level picture, or jump straight to
:ref:`installation` and :ref:`quickstart` to get up and running.

This guide is for users of ``scaldys-project``.  To work on ``scaldys-project``
itself, see the `Developer Guide
<https://scaldys.github.io/scaldys-project/developer_guide/>`_.

Documentation Contents
----------------------

.. toctree::
   :maxdepth: 2
   :caption: Users

   overview
   installation
   quickstart
   cli_usage
   topics/index

.. toctree::
   :maxdepth: 1
   :caption: About

   changelog
   authors
   license
   help


Indices and tables
==================

* :ref:`genindex`
* :ref:`search`
