<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="media/branding/scaldys-project_logo_light.svg">
    <img src="media/branding/scaldys-project_logo_dark.svg" alt="Scaldys Project logo" width="420">
  </picture>
</p>

# scaldys-project

`scaldys-project` automates the complete Windows and Linux distribution
pipeline for Python projects. A single command takes your source code through Sphinx
documentation, optional Cython compilation, and — depending on the chosen
deployment mode — one of three distribution strategies:

- **wheel_only** — binary wheel only, no installer (for
  pip-installable apps)
- **pyinstaller** — PyInstaller exe + Inno Setup installer
- **pyruntime** — binary wheel + Inno Setup installer with a managed Python
  runtime (for apps that coexist with Quarto/Jupyter)

On Linux (x86_64 and aarch64, natively or in a manylinux container from
Windows), `scaldys-project build linux` produces a `.tar.gz` with an
`install.sh` in the `pyinstaller` and `pyruntime` modes, and the wheel alone in
`wheel_only` mode.

If you are starting a new project, use `scaldys-project init` to scaffold one
from [scaldys-template](https://github.com/scaldys/scaldys-template) in a single
command. The interactive wizard collects your project name, author details, and
deployment mode, then downloads the template, substitutes all placeholder names,
and optionally runs `git init` and `uv sync`:

```bash
scaldys-project init
```

`scaldys-template` provides a ready-to-use scaffold with `scaldys-project`
already integrated: packaging scripts, Sphinx documentation, CI/CD workflows,
and a working `scaldys-project.toml`.

Every command needs a `scaldys-project.toml`, which sets at least the deployment
mode. In an existing project, create it interactively with
`scaldys-project config new`; `scaldys-project config` shows the settings that
apply.

For a full guide on using and integrating `scaldys-project` in your project, see
the [user documentation](https://scaldys.github.io/scaldys-project/).

______________________________________________________________________

## Development

This section is for contributors working on `scaldys-project` itself.

Project repository and issue tracker: https://github.com/scaldys/scaldys-project

### Quick start

```bash
git clone https://github.com/scaldys/scaldys-project.git
cd scaldys-project
uv sync --group dev
uv run pytest
uv run ruff check src tests && uv run pyright
```

### Upgrading dependencies

To automatically "bump" the version constraints in `pyproject.toml` to their
latest versions, you have two primary options:

1. **Recommended: `uv-upgrade`**\
   The community-developed `uv-upgrade` tool specifically handles this workflow.
   You can run it without permanent installation using `uvx`:

   ```bash
   uvx --from uv-upgrade uvup.exe
   ```

1. **Native `uv` Workflow**\
   You can update specific packages manually using `uv add <package>`. To update
   the lockfile (`uv.lock`) while respecting your current constraints, use:

   ```bash
   uv lock --upgrade
   ```

### Further reading

The [Developer Guide](https://scaldys.github.io/scaldys-project/developer_guide/) covers
everything else a contributor needs, and the [design documents](docs/design/) explain how
and why the parts are built:

- [Architecture](https://scaldys.github.io/scaldys-project/developer_guide/developers/architecture.html) — module
  layout, three-class composition pattern, execution flow, configuration
  loading, and why `compile_runner.py` runs as a subprocess
- [Extension Points](https://scaldys.github.io/scaldys-project/developer_guide/developers/extension_points.html) —
  design conventions and how to add Cython modules, build steps, or a new
  platform builder
- [Contributing](https://scaldys.github.io/scaldys-project/developer_guide/developers/contributing.html) — linting, type
  checking, building docs, versioning, and publishing
