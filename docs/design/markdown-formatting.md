# Markdown formatting

- Status: Implemented
- Last reviewed: 2026-12-13

## Context and goals

Ruff and pyright check Python files but leave Markdown alone, while a project's
`README.md`, design documents and MkDocs pages benefit from the same automatic,
deterministic formatting. `scaldys-project format markdown` formats them and
`scaldys-project ci markdown` checks them, locally and in CI, with the same targets. How
users configure the targets is in the user guide,
[Markdown formatting](https://scaldys.github.io/scaldys-project/topics/markdown_formatting.html).

Non-goals: formatting reStructuredText (Sphinx sources are checked by `sphinx-lint`),
release notes (`RELEASES.md`) and notes kept in the repository.

## Design

### The tool: mdformat, run with uv

`format markdown` runs `uv run mdformat <targets>`; `ci markdown` runs
`uv run mdformat --check <targets>`, which fails on unformatted files without changing
them. Both use the commands of `cmd_format.py` and `cmd_ci.py`, which run at the workspace
(or project) root and show the command before it runs.

### Target selection

`get_markdown_target_files()` (`common/docs.py`) returns the sorted, unique files, relative
to the project root:

- With `[format] markdown_targets` set, each entry is a file (taken as is) or a directory
  (searched recursively for `*.md`). An empty list means no Markdown formatting.
- Without it, auto-discovery: `README.md` at the root, and the `*.md` files of the MkDocs
  projects under `docs/` (a `mkdocs.yml`). `RELEASES.md`, other root Markdown files and
  Sphinx projects are left out.

In a uv workspace, `[format]` is read from the root only, and the commands run at the root.

### CI drift detection

The CI workflow has its own `mdformat --check` step, which can drift from
`markdown_targets`. `check_ci_markdown_drift()` (`common/docs.py`) reads
`.github/workflows/ci.yml`, takes the arguments of the first line that runs `mdformat`
(without options and shell operators), and compares them, as sorted lists of POSIX paths
(a repeated argument counts), with the configured targets (or the discovered files when
none are configured). When they differ,
`ci markdown` logs a warning naming both lists; the check itself still runs. A project
without the workflow, or without an `mdformat` step, gets no warning.

## Key decisions

- mdformat: pure Python, runs with `uv run`, enforces CommonMark, and gives deterministic
  diffs (list numbering, code fences, indentation, blank lines).
- Markdown is checked and fixed with the same command idioms as Python (`ci …` /
  `format …`), so the local workflow is the same for both.
- Explicit targets, with a drift warning instead of generating the CI step: the workflow
  stays a plain file the project owns.

## Alternatives considered

- Prettier run through `pre-commit`, used before mdformat (see the CHANGELOG): it needs
  Node.js and npm, and a second tool chain beside uv for one file type.
