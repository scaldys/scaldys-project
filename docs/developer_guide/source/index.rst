.. scaldys-project developer guide master file

Welcome to scaldys-project's Developer Guide!
==============================================

This guide is for developers who maintain or extend ``scaldys-project``
itself: how the code is organised, how to set up a development environment,
run the checks, and release.  To *use* ``scaldys-project`` in your own
project, see the `User Guide <https://scaldys.github.io/scaldys-project/>`_.

Start with :ref:`architecture` for the structure of the code.  The detailed
design — how and why the build pipeline, uv workspace support, ``init`` and
the Markdown formatting work as they do — is in the design documents in
`docs/design/ <https://github.com/scaldys/scaldys-project/tree/main/docs/design>`_.

Documentation Contents
----------------------

.. toctree::
   :maxdepth: 2
   :caption: Developers

   developers/architecture
   developers/extension_points
   developers/contributing
   developers/publishing

.. toctree::
   :maxdepth: 1
   :caption: About

   changelog
   authors
   license


Indices and tables
==================

* :ref:`genindex`
* :ref:`search`
