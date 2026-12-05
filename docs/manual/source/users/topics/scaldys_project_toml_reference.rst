.. _scaldys_project_toml_reference:

*************************************
scaldys-project.toml — Full Reference
*************************************

The annotated file below lists every available ``scaldys-project.toml`` setting in
one place.  Each option is accompanied by an inline comment that describes
its purpose, accepted values, and default.  It is scaldys-project's own
``scaldys-project.toml``, included here as it is: the options that do not apply
to scaldys-project are commented out.  Copy it into your project root, adjust the
values to suit your project, and delete any comments or sections you do not need.

For narrative explanations of each section see :ref:`configuration`.

In a uv workspace, the same file can also sit at the workspace root.  There
it provides defaults: each member's file is merged over it section by
section, key by key, and ``[format]`` is read from the root file only.  See
:ref:`uv_workspaces`.

.. literalinclude:: ../../../../../scaldys-project.toml
   :language: toml
