# uv workspaces

- Status: Implemented
- Last reviewed: 2026-12-13

## Context and goals

In a uv workspace, every command acts on one or more members: a library builds its wheel,
an application also bundles the members it depends on. scaldys-project must find the
members and their internal dependencies, build them in dependency order, and apply the
workspace root's configuration as defaults. How users select members is in the user guide,
[uv workspaces](https://scaldys.github.io/scaldys-project/topics/uv_workspaces.html).

Non-goal: running uv to learn about the workspace. scaldys-project reads the metadata
itself.

## Design

### Discovery

`common/workspace.py` reads uv workspace metadata; it never runs uv.

```text
find_workspace(start)  ──▶  Workspace
                            ├── root: Path
                            ├── is_virtual_root: bool
                            └── members: dict[canonical name, Member]
                                    name, path, version, package_name,
                                    internal_deps: dict[name, SpecifierSet | None],
                                    private: bool
```

- `find_workspace_root()` walks up to the nearest `pyproject.toml` with
  `[tool.uv.workspace]`. `find_workspace()` returns `None` when the nearest project is
  neither the root nor a member (it is excluded, for example).
- Members come from the `members` globs minus `exclude`, keeping directories with a
  `pyproject.toml`; a root with `[project]` is a member too.
- A dependency is internal when its name has a `{ workspace = true }` source in the
  member's or the root's `[tool.uv.sources]` and names a member.
- `topological_order()` puts dependencies first and raises `WorkspaceError` on cycles or
  unknown names; `internal_closure()` returns a member's transitive internal dependencies.

### Targets in the CLI

The CLI resolves the targets with `resolve_targets()` (`cli/utils.py`): the project root
outside a workspace, otherwise the members chosen with `--package` / `--all-packages`, or
the member at the working directory, in topological order. `run_for_targets()` runs a
command's action per target, stops at the first failure, prints a header per target when
there are several, and always ends with a summary table (package, version from
`pyproject.toml`, result).

### Building the internal dependencies

- `BaseBuildEnvironment` exposes `workspace`, `workspace_root_path` and `workspace_member`;
  `BuildEnvironment` adds `internal_closure()`, `_check_internal_constraints()` (used by
  `check_compliance()`: each internal dependency's version must satisfy its specifier, one
  without a specifier gets a warning, and every bundled extra must exist) and
  `internal_wheels_dir_path`.
- `build_internal_deps()` (`common/build.py`, called by `WindowsBuilder` and
  `LinuxBuilder`) creates a builder of the same platform for each member of the closure,
  runs its `clean`, `run_cython` and `_build_wheel`, and copies the wheel to
  `build/internal_wheels/`.
- The module-level `_BUILT_WHEELS` cache (cleared with `reset_built_wheels()`) builds each
  member once per process; `Compiler.build()` registers a member's own wheel there too, so
  `build all --all-packages` does not rebuild a library for each application.

### Configuration

The root `scaldys-project.toml` gives defaults that each member's file overrides, section by
section and key by key; `[format]` and `[ci]` are read from the root only. See
"Configuration loading" in [architecture.md](architecture.md).

## Key decisions

- Read the workspace metadata directly instead of calling uv: no subprocess per command,
  and the same answer offline.
- Build in topological order and stop at the first failure, so an application never builds
  against a library that failed.
- Cache the internal wheels per process, so each member is built once per run.
