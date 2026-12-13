"""Unit tests of ``scaldys_project.common.build``: the build environment and the shared pipeline."""

import os
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from scaldys_project.common import build
from scaldys_project.common.base import BaseBuildEnvironment
from scaldys_project.common.build import (
    BuildEnvironment,
    Compiler,
)
from scaldys_project.platforms.linux import LinuxBuildEnvironment
from scaldys_project.platforms.windows import WindowsBuildEnvironment, WindowsBuilder
from tests.helpers import (
    PACKAGE_DATA_TOML,
    build_windows,
    compliance_issues,
    declare_compiled_modules,
    write_config,
    write_file,
)

pytestmark = pytest.mark.unit


def test_strip_sphinx_build_files(tmp_path):
    """A shipped guide keeps its pages, not Sphinx's build files (the .doctrees cache)."""
    from scaldys_project.common.build import SPHINX_BUILD_FILES, strip_sphinx_build_files

    for name in (
        "index.html",
        "_static/a.css",
        "_sources/index.rst.txt",
        "objects.inv",
        ".buildinfo",
        ".doctrees/index.doctree",
        ".doctrees/environment.pickle",
    ):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x")
    strip_sphinx_build_files(tmp_path)
    assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*")) == [
        "_static",
        "_static/a.css",
        "index.html",
    ]
    assert ".doctrees" in SPHINX_BUILD_FILES


def test_compiled_sources_finds_the_extensions_of_the_platform(tmp_path):
    import importlib.machinery

    suffix = importlib.machinery.EXTENSION_SUFFIXES[0]  # e.g. .cp313-win_amd64.pyd
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / f"fast{suffix}").write_bytes(b"")
    (tmp_path / "pkg" / "slow.py").write_text("")
    assert build.compiled_sources(tmp_path) == {
        str(tmp_path.joinpath("pkg", "fast.py").relative_to(tmp_path))
    }


def test_the_cython_command_uses_msvc_on_windows_only(tmp_path, monkeypatch):
    from typing import cast

    env = SimpleNamespace(python_exe_path="python", src_compiled_dir_path=tmp_path)
    compiler = build.Compiler(cast(build.BuildEnvironment, env))
    monkeypatch.setattr(build.sys, "platform", "win32")
    assert compiler.cython_command()[-1] == "--compiler=msvc"
    monkeypatch.setattr(build.sys, "platform", "linux")
    assert "--compiler=msvc" not in compiler.cython_command()


def test_bundle_extras_in_the_environment(ws, caplog):
    app = ws / "packages" / "app"
    write_file(
        app / "scaldys-project.toml",
        '[app]\ndeployment_mode = "pyinstaller"\nbundle_extras = ["rotating"]\n',
    )
    env = BuildEnvironment(app)
    assert [m.name for m in env.internal_closure()] in (
        ["store", "core", "report"],
        ["store", "report", "core"],
    )
    assert env.requirement == "app[rotating]"
    assert compliance_issues(WindowsBuildEnvironment(app), caplog) == []
    linux = LinuxBuildEnvironment(app, arch="x86_64")
    assert linux.script_values()["REQUIREMENT"] == "app[rotating]==1.0.0"


def test_an_unknown_bundled_extra_is_a_compliance_issue(ws, caplog):
    app = ws / "packages" / "app"
    write_config(app, '[app]\nbundle_extras = ["nope"]\n')
    issues = compliance_issues(WindowsBuildEnvironment(app), caplog)
    assert any("bundle_extras names 'nope'" in i for i in issues)


def test_a_bundled_extra_constraint_is_checked(ws, caplog):
    app = ws / "packages" / "app"
    text = (
        (app / "pyproject.toml").read_text().replace('viz = ["viz==1.0.0"]', 'viz = ["viz==2.0.0"]')
    )
    write_file(app / "pyproject.toml", text)
    write_config(app, '[app]\nbundle_extras = ["viz"]\n')
    issues = compliance_issues(WindowsBuildEnvironment(app), caplog)
    assert any("viz==2.0.0" in i for i in issues)


def test_without_bundle_extras_the_requirement_is_the_name(ws):
    assert BuildEnvironment(ws / "packages" / "app").requirement == "app"


def test_no_compiled_modules_needs_no_compiler(tmp_workspace):
    assert not WindowsBuildEnvironment(tmp_workspace.app).needs_c_compiler
    assert not WindowsBuildEnvironment(tmp_workspace.lib).needs_c_compiler


def test_own_compiled_modules_need_a_compiler(tmp_workspace):
    declare_compiled_modules(tmp_workspace.lib, "wheel_only")
    assert WindowsBuildEnvironment(tmp_workspace.lib).needs_c_compiler
    assert LinuxBuildEnvironment(tmp_workspace.lib, arch="x86_64").needs_c_compiler


def test_a_compiled_internal_dependency_needs_a_compiler(tmp_workspace):
    """The app compiles nothing itself, but builds the wheel of wslib, which does."""
    declare_compiled_modules(tmp_workspace.lib, "wheel_only")
    declare_compiled_modules(tmp_workspace.app, "pyinstaller", modules="")
    assert WindowsBuildEnvironment(tmp_workspace.app).needs_c_compiler


def test_wheel_only_does_not_build_its_dependencies(tmp_workspace):
    declare_compiled_modules(tmp_workspace.lib, "wheel_only")
    declare_compiled_modules(tmp_workspace.app, "wheel_only", modules="")
    assert not WindowsBuildEnvironment(tmp_workspace.app).needs_c_compiler


def test_environment_workspace_attributes(tmp_workspace):
    """The environment knows its workspace, and .python-version falls back to the root."""
    env = WindowsBuildEnvironment(tmp_workspace.app)
    assert env.workspace is not None
    assert env.workspace_root_path == tmp_workspace.root
    assert env.python_version_file_path == tmp_workspace.root / ".python-version"
    assert env.config.docs.public_doc_dirs == ["manual"]  # root default
    assert [m.name for m in env.internal_closure()] == ["wslib"]

    (tmp_workspace.app / ".python-version").write_text("3.14\n")
    env = WindowsBuildEnvironment(tmp_workspace.app)
    assert env.python_version_file_path == tmp_workspace.app / ".python-version"


def test_standalone_environment_unchanged(tmp_path):
    """Outside a workspace the environment behaves as before."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "solo"\nversion = "1.0"\n')
    write_config(tmp_path)
    env = WindowsBuildEnvironment(tmp_path)
    assert env.workspace is None
    assert env.workspace_root_path == env.project_path
    assert env.python_version_file_path == env.project_path / ".python-version"
    assert env.internal_closure() == []


def test_internal_constraint_met(tmp_workspace, caplog):
    """wslib>=0.1 is satisfied by wslib 0.1.0."""
    env = WindowsBuildEnvironment(tmp_workspace.app)
    assert compliance_issues(env, caplog) == []


def test_internal_constraint_not_met(tmp_workspace, caplog):
    """A constraint the dependency's current version does not meet is an issue."""
    pyproject = tmp_workspace.app / "pyproject.toml"
    pyproject.write_text(pyproject.read_text().replace("wslib>=0.1", "wslib>=1.0"))
    env = WindowsBuildEnvironment(tmp_workspace.app)
    issues = compliance_issues(env, caplog)
    assert len(issues) == 1
    assert "wslib>=1.0" in issues[0]
    assert "0.1.0" in issues[0]


def test_internal_constraint_missing_warns(tmp_workspace, caplog):
    """An internal dependency without a version constraint logs a warning only."""
    pyproject = tmp_workspace.app / "pyproject.toml"
    pyproject.write_text(pyproject.read_text().replace('"wslib>=0.1"', '"wslib"'))
    env = WindowsBuildEnvironment(tmp_workspace.app)
    assert compliance_issues(env, caplog) == []
    assert any("no version" in r.message for r in caplog.records)


def _staged_pyproject(root: Path, monkeypatch: pytest.MonkeyPatch, tables: str = "") -> str:
    """
    Build the wheel of a standalone project ``x`` whose pyproject.toml ends with *tables*.

    Returns the pyproject.toml staged in build/compiled/ for ``uv build``.
    """
    write_file(root / "pyproject.toml", '[project]\nname = "x"\nversion = "1.0.0"\n\n' + tables)
    write_file(root / ".python-version", "3.13\n")
    write_file(root / "src" / "x" / "__init__.py")
    write_config(root, '[app]\ndeployment_mode = "wheel_only"\n')
    env = build_windows(root, monkeypatch).env
    return (env.src_compiled_dir_path / "pyproject.toml").read_text(encoding="utf-8")


def test_the_staged_pyproject_drops_uv_sub_tables_and_arrays(tmp_path, monkeypatch, fake_uv):
    """Dotted sub-tables and arrays of tables are removed; other tables stay."""
    staged = _staged_pyproject(
        tmp_path / "x",
        monkeypatch,
        "[tool.uv.sources]\n"
        "a = { workspace = true }\n"
        "\n"
        '[tool.uv.sources."b-c"]\n'
        'git = "https://example.invalid/b"\n'
        "\n"
        "[[tool.uv.index]]\n"
        'name = "internal"\n'
        "\n"
        "[tool.uv]\n"
        "package = true\n"
        "\n"
        "[tool.uv.sourcesish]\n"
        "keep = 1\n",
    )
    assert "workspace = true" not in staged
    assert "example.invalid" not in staged
    assert "internal" not in staged
    assert "[tool.uv]\npackage = true" in staged
    assert "[tool.uv.sourcesish]\nkeep = 1" in staged
    assert staged.startswith('[project]\nname = "x"')


def test_the_staged_pyproject_drops_a_table_with_bracket_continuation_lines(
    tmp_path, monkeypatch, fake_uv
):
    """A multi-line array line starting with '[' does not end the removed table early."""
    staged = _staged_pyproject(
        tmp_path / "x",
        monkeypatch,
        "[tool.setuptools.packages.find]\n"
        "exclude = [\n"
        '"tests*",\n'
        '["nested", "array"]\n'
        "]\n"
        "\n"
        "[tool.other]\n"
        "kept = true\n",
    )
    assert "nested" not in staged
    assert '"tests*"' not in staged
    assert "[tool.other]\nkept = true" in staged


def test_the_staged_pyproject_drops_a_table_whose_header_has_a_comment(
    tmp_path, monkeypatch, fake_uv
):
    """A header followed by a comment is still recognised."""
    staged = _staged_pyproject(
        tmp_path / "x", monkeypatch, "[tool.uv.sources]  # local\na = { workspace = true }\n"
    )
    assert "tool.uv.sources" not in staged
    assert "workspace = true" not in staged


def _wheel_only(member: Path) -> None:
    """Make a workspace member wheel_only, so that its build is the wheel alone."""
    write_file(member / "scaldys-project.toml", '[app]\ndeployment_mode = "wheel_only"\n')


def test_build_wheel_stages_member_pyproject(tmp_workspace, monkeypatch, fake_uv):
    """The staged pyproject has no uv tables, license files are copied, --no-sources is used."""
    app = tmp_workspace.app
    _wheel_only(app)
    (app / "LICENSE").write_text("MIT\n")
    (app / "licenses").mkdir()
    (app / "licenses" / "THIRD_PARTY.txt").write_text("3rd\n")
    pyproject = app / "pyproject.toml"
    pyproject.write_text(
        pyproject.read_text().replace(
            "dependencies = [",
            'license-files = ["LICEN[CS]E*", "licenses/*.txt"]\ndependencies = [',
        )
    )

    env = build_windows(app, monkeypatch).env

    (cmd,) = [c for c in fake_uv.commands() if "build" in c]
    assert "--no-sources" in cmd
    assert (env.dist_dir_path / "wsapp-0.2.0-py3-none-any.whl").exists()
    staged = env.src_compiled_dir_path
    text = (staged / "pyproject.toml").read_text()
    assert "tool.uv.sources" not in text
    assert "workspace = true" not in text
    assert (staged / "LICENSE").read_text() == "MIT\n"
    assert (staged / "licenses" / "THIRD_PARTY.txt").exists()


def test_staged_package_data_keeps_the_project_entries(tmp_path, monkeypatch, fake_uv):
    """The project's package data is kept; the compiled extensions are added to "*"."""
    staged = _staged_pyproject(
        tmp_path / "x",
        monkeypatch,
        '[tool.setuptools.package-data]\nx = ["templates/**/*"]\n"*" = ["*.txt", "*.so"]\n',
    )
    data = tomllib.loads(staged)["tool"]["setuptools"]["package-data"]
    assert data == {"x": ["templates/**/*"], "*": ["*.txt", "*.so", "*.pyd"]}


def test_staged_package_data_without_project_entries(tmp_path, monkeypatch, fake_uv):
    """Without package data of its own, the staged project gets the compiled extensions."""
    staged = _staged_pyproject(tmp_path / "x", monkeypatch)
    assert tomllib.loads(staged)["tool"]["setuptools"]["package-data"] == {"*": ["*.pyd", "*.so"]}


def test_build_wheel_keeps_the_package_data(tmp_workspace, monkeypatch, fake_uv):
    """The staged pyproject keeps the member's package data (templates, data files)."""
    app = tmp_workspace.app
    _wheel_only(app)
    pyproject = app / "pyproject.toml"
    pyproject.write_text(pyproject.read_text() + PACKAGE_DATA_TOML)

    env = build_windows(app, monkeypatch).env

    staged = tomllib.loads((env.src_compiled_dir_path / "pyproject.toml").read_text())
    assert staged["tool"]["setuptools"]["package-data"] == {
        "wsapp": ["py.typed", "templates/**/*"],
        "wsapp.golden": ["configs/*.json"],
        "*": ["*.pyd", "*.so"],
    }


def test_build_internal_deps_collects_and_caches(tmp_workspace, fake_uv):
    """Internal wheels land in build/internal_wheels; each member is built once per run."""
    builder = WindowsBuilder(tmp_workspace.app)
    wheels = builder.build_internal_deps()
    WindowsBuilder(tmp_workspace.app).build_internal_deps()

    assert fake_uv.wheel_builds() == [tmp_workspace.lib]
    internal = tmp_workspace.app / "build" / "internal_wheels"
    assert wheels == [internal / "wslib-0.1.0-py3-none-any.whl"]
    assert wheels[0].exists()
    assert not (tmp_workspace.app / "dist").exists()


def test_member_own_build_is_reused_by_app(tmp_workspace, fake_uv):
    """A library built as its own target earlier in the run is not rebuilt for the app."""
    WindowsBuilder(tmp_workspace.lib).compiler.build()  # the library's own build
    WindowsBuilder(tmp_workspace.app).build_internal_deps()
    assert fake_uv.wheel_builds() == [tmp_workspace.lib]


def test_standalone_environment_has_no_member(tmp_path):
    """workspace_member is None outside a workspace."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "solo"\nversion = "1.0"\n')
    write_config(tmp_path)
    assert WindowsBuildEnvironment(tmp_path).workspace_member is None


def test_license_files_legacy_table(tmp_workspace):
    """license = { file = ... } is staged as well as license-files globs."""
    lib = tmp_workspace.lib
    (lib / "COPYING.txt").write_text("legal\n")
    pyproject = lib / "pyproject.toml"
    text = pyproject.read_text()
    pyproject.write_text(
        text.replace("dependencies = [", 'license = { file = "COPYING.txt" }\ndependencies = [')
    )
    compiler = Compiler(WindowsBuildEnvironment(lib))
    assert compiler.license_files() == [lib / "COPYING.txt"]
    pyproject.write_text(
        text.replace("dependencies = [", 'license-files = ["NOPE*"]\ndependencies = [')
    )
    assert compiler.license_files() == []


def _dotted_project(root: Path) -> Path:
    """A wheel_only project whose name, ``My.Pkg-Name``, its wheel file normalises."""
    write_file(root / "pyproject.toml", '[project]\nname = "My.Pkg-Name"\nversion = "1.0"\n')
    write_file(root / ".python-version", "3.13\n")
    write_file(root / "src" / "My.Pkg_Name" / "__init__.py")
    write_config(root, '[app]\ndeployment_mode = "wheel_only"\n')
    return root


def test_the_wheel_of_a_dotted_hyphenated_name_is_found(tmp_path, monkeypatch, fake_uv):
    """The build finds the PEP 427 file name of a dotted/hyphenated project."""
    project = _dotted_project(tmp_path / "pkg")

    def uv_build(env, cmd, err_msg, cwd=None):
        # What uv writes for My.Pkg-Name 1.0 (PEP 427: runs of -_. become _, lower case).
        write_file(project / "dist" / "my_pkg_name-1.0-py3-none-any.whl")
        return "", ""

    monkeypatch.setattr(BaseBuildEnvironment, "run_command", uv_build)
    build_windows(project, monkeypatch)  # raises "No wheel" when the name does not match


def test_the_member_wheel_is_taken_among_other_wheels(tmp_workspace, fake_uv, monkeypatch):
    """A wheel of another project next to the member's own is not collected."""

    def uv_build_next_to_another(env, cmd, err_msg, cwd=None):
        result = fake_uv.run_command(env, cmd, err_msg, cwd)
        # The newest wheel in dist/ is another project's.
        other = write_file(env.project_path / "dist" / "other-0.1.0-py3-none-any.whl")
        os.utime(other, (other.stat().st_mtime + 60, other.stat().st_mtime + 60))
        return result

    monkeypatch.setattr(BaseBuildEnvironment, "run_command", uv_build_next_to_another)
    wheels = WindowsBuilder(tmp_workspace.app).build_internal_deps()
    assert [w.name for w in wheels] == ["wslib-0.1.0-py3-none-any.whl"]


def test_a_build_without_the_project_wheel_fails(tmp_path, monkeypatch, fake_uv):
    """A wheel of another project in dist/ is not taken for the project's own."""
    project = _dotted_project(tmp_path / "pkg")

    def build_another_wheel(env, cmd, err_msg, cwd=None):
        write_file(project / "dist" / "other-1.0-py3-none-any.whl")
        return "", ""

    monkeypatch.setattr(BaseBuildEnvironment, "run_command", build_another_wheel)
    with pytest.raises(RuntimeError, match="No wheel"):
        build_windows(project, monkeypatch)
