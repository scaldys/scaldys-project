# Design documents

How and why the parts of scaldys-project are built. They are living documents, updated in
the same change as the design. The developer guide gives the overview and links here.

| Document | Content |
|---|---|
| [architecture.md](architecture.md) | The build pipeline: environments, step classes and builders, the execution flow, configuration loading, why Cython runs in a subprocess |
| [uv-workspaces.md](uv-workspaces.md) | Workspace discovery, internal dependencies, target selection and building the internal wheels |
| [init-command.md](init-command.md) | How `init` downloads, copies and renames scaldys-template |
| [markdown-formatting.md](markdown-formatting.md) | mdformat, the selection of Markdown files and CI drift detection |

The decisions behind them are listed in each document's "Key decisions"; there are no
Architecture Decision Records (`docs/adr/`) yet. Record new significant decisions there.
