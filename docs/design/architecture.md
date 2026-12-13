# Architecture: the build pipeline

- Status: Implemented
- Last reviewed: 2026-12-13

## Context and goals

`scaldys-project` turns a Python project into its distributions: documentation, optional
Cython compilation, then a wheel, a PyInstaller executable, a Windows installer or a Linux
archive, depending on the deployment mode. The same steps must work on Windows and Linux,
for a single project and for every member of a uv workspace, and each step must also run
on its own (`build docs`, `build windows`, `clean …`).

The overview of the packages and their dependency rules is in the developer guide,
[Architecture](https://scaldys.github.io/scaldys-project/developer_guide/developers/architecture.html).
uv workspace support is described in [uv-workspaces.md](uv-workspaces.md).

## Design

### Three cooperating responsibilities

- **Environment**: discovers tools and paths, runs pre-flight and compliance checks.
- **Builder**: orchestrates the pipeline steps.
- **Step classes** (`Compiler`, a `Packager`, `DocumentationBuilder`): each owns one slice of
  the work and gets its shared state from the environment.

The composition is the same on every platform. For Windows:

```text
WindowsBuilder
├── env: WindowsBuildEnvironment        (paths, tool discovery, checks)
├── doc_builder: DocumentationBuilder   (Sphinx)
├── compiler: Compiler                  (Cython → .pyd/.so, wheel, PyInstaller)
└── packager: WindowsPackager           (examples, helpers, Inno Setup)
```

and for Linux, `LinuxBuilder` with a `LinuxBuildEnvironment`, the same `Compiler` and a
`LinuxPackager` (the `.tar.gz` with `install.sh`).

**BuildEnvironment** (`common/build.py`) extends `BaseBuildEnvironment` with what every
platform shares: the staging and wheel paths, `pyinstaller_exe_path`, the internal
workspace dependencies, and the hooks a platform overrides: `platform_name` (its
configuration section, giving `platform_config`, `deployment_mode` and `exe_name` with the
`[app]` fallback, and `console`, always a console on Linux), `icon_file_path` and
`repair_wheel()`.

**WindowsBuildEnvironment** (`platforms/windows.py`) adds Inno Setup discovery
(`innosetup_exe_path`), the Windows packaging paths (`script_dir_path`,
`dist_setup_dir_path`, the `.ico`) and the Windows pre-flight and compliance checks.

**LinuxBuildEnvironment** (`platforms/linux.py`) adds the target architecture and glibc
baseline, the paths under `artifacts/linux-<arch>/`, the script templates, the Linux checks
and `repair_wheel()` with `auditwheel`.

**Compiler** (`common/build.py`) owns the Cython and PyInstaller sub-pipeline.
`run_cython()` stages the sources, compiles the declared modules (MSVC on Windows, the
default compiler elsewhere) and leaves out the `.py` originals of the compiled modules,
found by the platform's extension suffixes. `run_pyinstaller()` bundles the staged tree
into an executable. `_build_wheel()` builds the wheel from the staged tree, passes it to
`env.repair_wheel()` and returns its path.

**WindowsPackager** (`platforms/windows.py`; `Packager` is its former name, kept as an
alias and re-exported by `windows/builder.py`) owns the distribution layout and the
installer: `prepare_examples()` and `prepare_windows_files()` assemble the tree,
`run_innosetup()` runs `ISCC.exe`.

**LinuxPackager** (`platforms/linux.py`): `stage()` lays out the archive's directory in
`build/linux/`, rendering the scripts; `archive()` writes the `.tar.gz` with Unix
permissions.

**DocumentationBuilder** (`common/docs.py`) is shared by the platforms. It builds every
documentation unit under `docs/` (a folder with `source/conf.py`) with `sphinx-build`.

**WindowsBuilder** (`platforms/windows.py`; `LinuxBuilder` likewise) is a thin
orchestrator. `main()` runs an ordered list of `(label, callable)` steps with a Rich
progress bar. The step methods (`build_docs`, `build_internal_deps`, `build_exe`,
`build_installer`) are public, so the CLI can run them on their own.

### Execution flow of `build all`

1. **Module load.** `__main__.py` imports `app` from `cli/cli.py`, which sets up logging
   and wires the command modules. `app` uses `ConfigGuardGroup` (`cli/config_guard.py`):
   before any command runs, it resolves the targets from the arguments and calls
   `load_config()` for each. A missing or invalid `scaldys-project.toml` stops the run with
   exit code 1 and a message naming the file and the fix. `--help` at any level, a group
   without a subcommand, `init` and `config` skip the check. The arguments are saved in
   `parse_args()`, because Typer's group callback runs before a subcommand's `--help` is
   parsed. `build all` then calls `resolve_targets_or_exit()` (`cli/utils.py`): outside a
   uv workspace the one directory found by `find_project_root()` (the nearest
   `pyproject.toml` upwards), in a workspace the selected members in topological order.

1. **Builder construction.** `run_for_targets()` runs the command's action once per
   target: on a Windows host `WindowsBuilder(path, verbose=verbose).main(...)`, on a Linux
   host `LinuxBuilder(path, verbose=verbose).main()`, which is built likewise. For
   Windows:

   1. `WindowsBuilder.__init__` creates a `WindowsBuildEnvironment`.
   1. Its base, `BaseBuildEnvironment`, reads `name` and `version` from `pyproject.toml`,
      finds the uv workspace with `find_workspace()`, reads `scaldys-project.toml` with
      `load_config()` (merged over the workspace root's for a member), resolves
      `.python-version` (member first, then the workspace root) and finds `sphinx-build`.
   1. `BuildEnvironment` finds `pyinstaller` in the environment and sets the shared
      staging and wheel paths.
   1. `WindowsBuildEnvironment` then finds `ISCC.exe` and resolves the Windows paths from
      the configuration.
   1. `WindowsBuilder.__init__` creates `DocumentationBuilder(env)`, `Compiler(env)` and
      `WindowsPackager(env)`.

1. **Pipeline.** `main()` takes the steps of `_distribution_steps()` and runs them in
   order; the list depends on the deployment mode:

   ```python
   steps = [
       ("Checking project compliance", ...),
       ("Pre-flight checks", ...),
       ("Cleaning build directories", self.clean),
       ("Building documentation", self.build_docs),  # main() only, when docs/ exists
       ("Building internal dependencies", self.build_internal_deps),  # workspace apps only
       ("Building executable", self.build_exe),  # "Building distribution" unless pyinstaller
       ("Building installer", self.build_installer),  # "Distributing documentation" in wheel_only
   ]
   ```

   An exception in a step stops the pipeline and is reported on the console.

1. **Single steps.** `build docs` and `build windows` create a `WindowsBuilder`, run
   `env.pre_flight_checks()` with the tools they need, and call the step methods directly.
   The `clean` commands call `clean_docs()`, `clean_windows()` or `clean_all()`.

### Configuration loading

`common/config.py` provides one function, `load_config(project_path, workspace_root=None)`,
called once in `BaseBuildEnvironment.__init__`; its result is `self.config`.

```text
scaldys-project.toml  ──▶  load_config()  ──▶  BuildConfig
                                              ├── cython: CythonConfig    compiled_modules, source_root
                                              ├── app: AppConfig          deployment_mode, bundle_pyruntime,
                                              │                           exe_name, console, bundle_extras
                                              ├── windows: WindowsConfig  script_dir + the [app] keys
                                              ├── linux: LinuxConfig      script_dir, archive, architectures,
                                              │                           manylinux + the [app] keys
                                              ├── docs: DocsConfig        public_doc_dirs
                                              ├── format: FormatConfig    markdown_targets
                                              └── ci: CiConfig            typecheck_platforms
```

- `read_config_data()` reads the project's file and, for a workspace member, the root's.
  When neither exists it raises `ConfigNotFoundError`: there are no implicit defaults for
  the whole file. Each section maps to its dataclass; a missing key takes the dataclass
  default. Every validation error is a `ConfigError` (a `RuntimeError`).
- After the value checks, `_check_deployment_mode_set()` requires `deployment_mode` in
  `[app]` or in both `[windows]` and `[linux]`, except at a virtual workspace root.
- For a workspace member, the root file is read first and the member's file is merged over
  it, section by section and key by key (`_merge_config()`). The workspace-wide sections
  `[format]` and `[ci]` (`WORKSPACE_SECTIONS`) always come from the root. The merged result
  is validated like a single file.
- `setting_source()` tells where a merged value comes from (the project, the workspace
  root, `[app]` or the default); the `config` command shows it.
- `ci typecheck` reads `[ci]` of the root and, when `typecheck_platforms` is unset, the raw
  files of the root and every member (`common/typecheck.py`, `declared_platforms()`): a
  `[windows]` or `[linux]` section declares a platform. `typecheck_platforms()` returns the
  platforms, this computer's first; `pyright_platform_args()` gives `--pythonplatform` for
  the others. `cmd_ci._run(check=False)` lets every platform run before the step fails.

The configuration is read once, at construction. Components use `self.env.config` (step
classes) or `self.config` (environments) and never re-read the file.

### Why compile_runner.py runs as a subprocess

`setuptools.setup()` is meant to be called once, as a script's entry point: it reads
`sys.argv`, changes global `distutils` and `sys.modules` state, and is not safe inside a
long-running process. Called in the `scaldys-project` process, it would corrupt that
process's `sys.argv` and imports. So it runs in a child process:

```text
python -P -m scaldys_project.common.compile_runner build_ext --build-lib <path> --compiler=msvc
```

The child gets a controlled `sys.argv` and a clean import state, and exits after
`setup()`. `-P` keeps the working directory out of `sys.path`, so only installed packages
and the staging directory affect the build. The child reads `compiled_modules` and
`source_root` through the same `load_config()` (with the workspace root from
`find_workspace()`), so a member's Cython settings match the parent's.

Cython is imported inside `if __name__ == "__main__":`, so tools and test runners can
import the module without the `[cython]` extra installed.

## Key decisions

- Composition (environment, step classes, thin builder), not an inheritance hierarchy of
  builders: a new platform adds an environment and a packager and reuses the rest.
- The pipeline is data (a list of labelled callables): easy to reorder, adapt to the mode,
  and show with progress.
- The configuration is loaded once and validated completely before any command runs.
- Cython runs in a subprocess (above).
