# The init command

- Status: Implemented
- Last reviewed: 2026-12-13

## Context and goals

`scaldys-project init` creates a new project from
[scaldys-template](https://github.com/scaldys/scaldys-template): it asks for the project's
names and settings, copies the template and replaces its placeholder names. This document
describes how `src/scaldys_project/cli/commands/cmd_init.py` does it, for contributors who
maintain or extend the command. The user's view is in the user guide,
[Project initialization](https://scaldys.github.io/scaldys-project/topics/project_initialization.html).

Non-goal: adding members to an existing uv workspace. `init` refuses to run inside one.

## Design

`init` is a self-contained command. Unlike the build commands it does not create a
`WindowsBuilder` or call `find_project_root()`, because it works on a directory that does
not exist yet. All file work uses the standard library only (`pathlib`, `shutil`,
`tempfile`, `zipfile`, `urllib.request`, `subprocess`, `datetime`, `re`).

It is registered as one top-level command in `cli/cli.py`:

```python
app.command("init")(cmd_init.init)
```

### Module structure

Private helpers, called in sequence by the public `init()`:

```text
cmd_init.py
│
├── _to_package_name(s)            "My App" → "my_app"
├── _to_project_slug(s)            "My App" → "my-app"
│
├── _collect_params()              interactive wizard → dict[str, Any]
├── _print_summary(params)         Rich panel before confirmation
│
├── _download_template(ref, tmp)   GitHub ZIP → extracted root Path
├── _copy_filtered(src, dst)       copy tree, skipping excluded items
│
├── _build_replacements(params)    ordered list of (find, replace) pairs
├── _is_binary(path)               files to skip for text replacement
├── _replace_in_file(path, repls)  apply replacements to one text file
├── _replace_content(root, repls)  walk tree, call _replace_in_file on each
│
├── _rename_component(name, ...)   apply name substitutions to one path component
├── _rename_paths(root, ...)       post-order rename of all matching paths
│
├── _post_process(root, params)    targeted fixes: conf.py, pyproject.toml, scaldys-project.toml
├── _run_post_init(dir, git, sync) git init + commit, uv sync
│
└── init(...)                      CLI entry point: orchestrates the above
```

### Template acquisition

Without `--local`, the command downloads a ZIP archive from GitHub:

```text
https://github.com/scaldys/scaldys-template/archive/refs/heads/<ref>.zip
```

If that fails (the ref is a tag, for example), it tries:

```text
https://github.com/scaldys/scaldys-template/archive/refs/tags/<ref>.zip
```

The archive is extracted into a `tempfile.mkdtemp()` directory. GitHub's ZIP files hold
everything in one root folder, `<repo>-<ref>/`; `_download_template` checks that there is
exactly one and returns it as the template source. `init()` removes the temporary
directory in a `finally` block, so it is cleaned up even when the run fails.

With `--local PATH`, `PATH` is the template source and no temporary directory is made.

### Exclusion list

`_copy_filtered` skips these during the copy:

| Pattern | Matched by |
|---|---|
| `.git`, `.idea`, `build`, `app_data`, `dist`, `artifacts`, `__pycache__` | `_EXCLUDE_NAMES`: exact directory or file name |
| `uv.lock` | `_EXCLUDE_EXACT`: exact file name |
| `*.egg-info` | `_EXCLUDE_SUFFIXES`: `name.endswith()` |

It recurses through the source tree, creating the matching subtree in the target and
skipping every entry whose name matches.

### Replacement ordering

`_build_replacements()` returns `(find, replace)` pairs in a fixed order. The order is
critical: a pattern must be replaced before any pattern that is a substring of it.

| # | Find | Replace with | Why this position |
|---|---|---|---|
| 1 | `Scaldys-Template` | project name | Contains `Scaldys`: before the bare `Scaldys` (5). |
| 2 | `scaldys_template` | package name | Underscored form; does not overlap with 3. |
| 3 | `scaldys-template` | project slug | Hyphenated form. |
| 4 | `scaldys@scaldys.net` | author email | Before `Scaldys`, so the domain is not changed first. |
| 5 | `Scaldys` | organization name | The most general, last of the core replacements. |
| 6 | `github.com/scaldys/` | `github.com/<github_username>/` | Only when a GitHub username is given. |

All replacements are case-sensitive `str.replace` calls, applied in order to the whole text
of each file.

### Binary file detection

`_is_binary(path)` returns `True` (no content replacement) when:

1. the file's suffix, lowercased, is in `_BINARY_EXTENSIONS` (`.ico`, `.png`, `.jpg`,
   `.jpeg`, `.gif`, `.bmp`, `.exe`, `.dll`, `.pyd`, `.whl`, `.zip`, `.tar`), or
1. the first 1024 bytes do not decode as UTF-8.

Binary files are still renamed (their name may contain a placeholder); only their content
is left unchanged.

### Path renaming

`_rename_paths()` renames every file and directory whose name contains `scaldys_template`
or `scaldys-template`. The walk is post-order: paths are sorted by depth
(`len(path.parts)`), deepest first, so that renaming a directory does not invalidate the
recorded path of a child not yet renamed. Each path is checked with `path.exists()` first.

`_rename_component(name, package_name, project_slug)` applies the two substitutions in
order: `scaldys_template` → package name, then `scaldys-template` → project slug.

### Targeted post-processing

After the replacements and renames, `_post_process()` applies three fixes that are not
plain string substitutions.

**Sphinx `conf.py`: copyright and author.** The replacements turn
`"2024-2026, scaldys_template"` into `"2024-2026, <package_name>"`. In every `conf.py` of
the new project, `_post_process` then replaces `copyright = "<year>-<year>, <package_name>"`
with `copyright = "<current year>, <author name>"` (`re.sub`; the year from
`datetime.now(UTC)`) and `author = "<package_name>"` with `author = "<author name>"`. A
blank author name falls back to the package name, so the field is never empty.

**`pyproject.toml`: description and version.** The replacements cannot tell the
placeholder description (`"A skeleton for Python projects by Scaldys."`) from other text
with `Scaldys`, so it is replaced as an exact string. The template version line
`version = "0.9.0"` is replaced with `re.sub` in `MULTILINE` mode.

**`scaldys-project.toml`: deployment mode.** `_set_deployment_mode()` writes the chosen
mode, since `deployment_mode` is required. It replaces every active
`deployment_mode = "..."` line. If `[app]` does not set the mode, it adds the line after
the `[app]` header, or adds an `[app]` section at the top. Without a `scaldys-project.toml`
in the template, it writes one with `[app] deployment_mode` only.

### Error handling and cleanup

- **Partial output.** When a `typer.Exit` is raised during processing (a missing `--local`
  path, a failed download), the `except typer.Exit` block removes the partly created
  project before re-raising.
- **Post-init failures are warnings.** `_run_post_init()` treats `git` and `uv sync`
  failures as warnings: the project files already exist, so a missing `git` or a network
  error does not invalidate them. The warning tells the user to run the step by hand.
- **Force overwrite.** With `--force` and an existing target directory,
  `shutil.rmtree(target_dir)` removes it before processing starts, without another prompt.

## Extending the command

**A new wizard prompt.**

1. Add the `typer.prompt()` or `typer.confirm()` call to `_collect_params()` and return its
   value in the dict.
1. If the value is a string substitution, add a `(find, replace)` pair to
   `_build_replacements()`, following the [replacement ordering](#replacement-ordering).
1. If it needs a targeted fix, add it to `_post_process()`.
1. Update `_print_summary()` and the user guide page on project initialization.

**A new exclusion.** Exact names go to `_EXCLUDE_NAMES` or `_EXCLUDE_EXACT`, suffixes to
`_EXCLUDE_SUFFIXES`. Extensions that are copied but not edited go to `_BINARY_EXTENSIONS`.

**Another template repository.** Change the two module constants `_GITHUB_ZIP_HEADS` and
`_GITHUB_ZIP_TAGS`; nothing else depends on the repository.
