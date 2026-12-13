"""Unit tests of ``scaldys_project.common.build``: the build environment and the shared pipeline."""

import logging
import tomllib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from scaldys_project.common import build
from scaldys_project.common.build import BuildEnvironment, _staged_package_data
from scaldys_project.platforms.linux import LinuxBuildEnvironment
from scaldys_project.platforms.windows import WindowsBuildEnvironment, WindowsBuilder
from scaldys_project.windows.builder import Compiler, _remove_toml_sections
from tests.helpers import (
    FAKE_UV_EXE,
    PACKAGE_DATA_TOML,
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


def test_bundle_extras_in_the_environment(ws):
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
    assert env._check_internal_constraints() == []
    linux = LinuxBuildEnvironment(app, arch="x86_64")
    assert linux.script_values()["REQUIREMENT"] == "app[rotating]==1.0.0"


def test_an_unknown_bundled_extra_is_a_compliance_issue(ws):
    app = ws / "packages" / "app"
    write_config(app, '[app]\nbundle_extras = ["nope"]\n')
    issues = BuildEnvironment(app)._check_internal_constraints()
    assert any("bundle_extras names 'nope'" in i for i in issues)


def test_a_bundled_extra_constraint_is_checked(ws):
    app = ws / "packages" / "app"
    text = (
        (app / "pyproject.toml").read_text().replace('viz = ["viz==1.0.0"]', 'viz = ["viz==2.0.0"]')
    )
    write_file(app / "pyproject.toml", text)
    write_config(app, '[app]\nbundle_extras = ["viz"]\n')
    issues = BuildEnvironment(app)._check_internal_constraints()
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


def test_internal_constraint_met(tmp_workspace):
    """wslib>=0.1 is satisfied by wslib 0.1.0."""
    env = WindowsBuildEnvironment(tmp_workspace.app)
    assert env._check_internal_constraints() == []


def test_internal_constraint_not_met(tmp_workspace):
    """A constraint the dependency's current version does not meet is an issue."""
    pyproject = tmp_workspace.app / "pyproject.toml"
    pyproject.write_text(pyproject.read_text().replace("wslib>=0.1", "wslib>=1.0"))
    env = WindowsBuildEnvironment(tmp_workspace.app)
    issues = env._check_internal_constraints()
    assert len(issues) == 1
    assert "wslib>=1.0" in issues[0]
    assert "0.1.0" in issues[0]


def test_internal_constraint_missing_warns(tmp_workspace, caplog):
    """An internal dependency without a version constraint logs a warning only."""
    pyproject = tmp_workspace.app / "pyproject.toml"
    pyproject.write_text(pyproject.read_text().replace('"wslib>=0.1"', '"wslib"'))
    env = WindowsBuildEnvironment(tmp_workspace.app)
    with caplog.at_level(logging.WARNING):
        assert env._check_internal_constraints() == []
    assert any("no version" in r.message for r in caplog.records)


def test_remove_toml_sections_sub_tables_and_arrays():
    """Dotted sub-tables and arrays of tables are removed; other tables stay."""
    text = (
        "[project]\n"
        'name = "x"\n'
        "\n"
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
        "keep = 1\n"
    )
    out = _remove_toml_sections(text, "tool.uv.sources", "tool.uv.index")
    assert "workspace = true" not in out
    assert "example.invalid" not in out
    assert "internal" not in out
    assert "[tool.uv]\npackage = true" in out
    assert "[tool.uv.sourcesish]\nkeep = 1" in out
    assert '[project]\nname = "x"' in out


def test_remove_toml_sections_bracket_continuation_lines():
    """A multi-line array line starting with '[' does not end the section early."""
    text = (
        "[tool.uv.workspace]\n"
        "members = [\n"
        '["nested", "array"],\n'
        '"packages/*",\n'
        "]\n"
        "\n"
        "[project]\n"
        'name = "x"\n'
    )
    out = _remove_toml_sections(text, "tool.uv.workspace")
    assert out == '[project]\nname = "x"\n'


def test_remove_toml_sections_header_with_comment():
    """A header followed by a comment is still recognised."""
    text = "[tool.uv.sources]  # local\na = { workspace = true }\n[project]\nname = 'x'\n"
    assert _remove_toml_sections(text, "tool.uv.sources") == "[project]\nname = 'x'\n"


def _fake_uv_build(env: WindowsBuildEnvironment):
    """Return a run_command side effect that writes the expected wheel file."""

    def side_effect(cmd, err_msg, cwd=None):
        out_dir = Path(cmd[cmd.index("--out-dir") + 1])
        out_dir.mkdir(parents=True, exist_ok=True)
        name = env.project_name.replace("-", "_")
        (out_dir / f"{name}-{env.version}-py3-none-any.whl").write_bytes(b"")
        return "", ""

    return side_effect


def test_build_wheel_stages_member_pyproject(tmp_workspace):
    """The staged pyproject has no uv tables, license files are copied, --no-sources is used."""
    app = tmp_workspace.app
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
    env = WindowsBuildEnvironment(app)
    compiler = Compiler(env)
    compiler.run_cython()

    with (
        patch("scaldys_project.windows.builder.shutil.which", return_value=FAKE_UV_EXE),
        patch.object(env, "run_command", side_effect=_fake_uv_build(env)) as run_command,
    ):
        wheel = compiler._build_wheel()

    cmd = run_command.call_args.args[0]
    assert "--no-sources" in cmd
    assert wheel == env.dist_dir_path / "wsapp-0.2.0-py3-none-any.whl"
    staged = env.src_compiled_dir_path
    text = (staged / "pyproject.toml").read_text()
    assert "tool.uv.sources" not in text
    assert "workspace = true" not in text
    assert (staged / "LICENSE").read_text() == "MIT\n"
    assert (staged / "licenses" / "THIRD_PARTY.txt").exists()


def test_staged_package_data_keeps_the_project_entries():
    """The project's package data is kept; the compiled extensions are added to "*"."""
    text = _staged_package_data({"wsapp": ["templates/**/*"], "*": ["*.txt", "*.so"]})
    data = tomllib.loads(text)["tool"]["setuptools"]["package-data"]
    assert data == {"wsapp": ["templates/**/*"], "*": ["*.txt", "*.so", "*.pyd"]}
    assert tomllib.loads(_staged_package_data({}))["tool"]["setuptools"]["package-data"] == {
        "*": ["*.pyd", "*.so"]
    }


def test_build_wheel_keeps_the_package_data(tmp_workspace):
    """The staged pyproject keeps the member's package data (templates, data files)."""
    app = tmp_workspace.app
    pyproject = app / "pyproject.toml"
    pyproject.write_text(pyproject.read_text() + PACKAGE_DATA_TOML)
    env = WindowsBuildEnvironment(app)
    compiler = Compiler(env)
    compiler.run_cython()

    with (
        patch("scaldys_project.windows.builder.shutil.which", return_value=FAKE_UV_EXE),
        patch.object(env, "run_command", side_effect=_fake_uv_build(env)),
    ):
        compiler._build_wheel()

    staged = tomllib.loads((env.src_compiled_dir_path / "pyproject.toml").read_text())
    assert staged["tool"]["setuptools"]["package-data"] == {
        "wsapp": ["py.typed", "templates/**/*"],
        "wsapp.golden": ["configs/*.json"],
        "*": ["*.pyd", "*.so"],
    }


def _patch_dep_build(calls: list[Path]):
    """Patch the per-member build steps; _build_wheel writes a fake wheel."""

    def fake_build_wheel(self):
        calls.append(self.env.project_path)
        self.env.dist_dir_path.mkdir(parents=True, exist_ok=True)
        wheel = (
            self.env.dist_dir_path
            / f"{self.env.project_package_name}-{self.env.version}-py3-none-any.whl"
        )
        wheel.write_bytes(b"")
        return wheel

    return (
        patch.object(WindowsBuilder, "clean"),
        patch.object(Compiler, "run_cython"),
        patch.object(Compiler, "_build_wheel", autospec=True, side_effect=fake_build_wheel),
    )


def test_build_internal_deps_collects_and_caches(tmp_workspace):
    """Internal wheels land in build/internal_wheels; each member is built once per run."""
    calls: list[Path] = []
    p1, p2, p3 = _patch_dep_build(calls)
    with p1, p2, p3:
        builder = WindowsBuilder(tmp_workspace.app)
        wheels = builder.build_internal_deps()
        WindowsBuilder(tmp_workspace.app).build_internal_deps()

    assert calls == [tmp_workspace.lib]
    internal = tmp_workspace.app / "build" / "internal_wheels"
    assert wheels == [internal / "wslib-0.1.0-py3-none-any.whl"]
    assert wheels[0].exists()
    assert not (tmp_workspace.app / "dist").exists()


def test_member_own_build_is_reused_by_app(tmp_workspace):
    """A library built as its own target earlier in the run is not rebuilt for the app."""
    calls: list[Path] = []
    p1, p2, p3 = _patch_dep_build(calls)
    with p1, p2, p3:
        WindowsBuilder(tmp_workspace.lib).compiler.build()  # the library's own build
        WindowsBuilder(tmp_workspace.app).build_internal_deps()
    assert calls == [tmp_workspace.lib]


def test_standalone_environment_has_no_member(tmp_path):
    """workspace_member is None outside a workspace."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "solo"\nversion = "1.0"\n')
    write_config(tmp_path)
    assert WindowsBuildEnvironment(tmp_path).workspace_member is None


def test_license_files_legacy_table(tmp_workspace):
    """license = { file = ... } is staged as well as license-files globs."""
    (tmp_workspace.lib / "COPYING.txt").write_text("legal\n")
    env = WindowsBuildEnvironment(tmp_workspace.lib)
    files = Compiler(env)._license_files({"license": {"file": "COPYING.txt"}})
    assert files == [tmp_workspace.lib / "COPYING.txt"]
    assert Compiler(env)._license_files({"license-files": ["NOPE*"]}) == []


def test_find_wheel_normalises_name_and_version(tmp_path):
    """_find_wheel matches the PEP 427 file name of a dotted/hyphenated project."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "My.Pkg-Name"\nversion = "1.0"\n')
    write_config(tmp_path)
    env = WindowsBuildEnvironment(tmp_path)
    out = tmp_path / "dist"
    out.mkdir()
    (out / "other-1.0-py3-none-any.whl").write_bytes(b"")
    wheel = out / "my_pkg_name-1.0-cp313-cp313-win_amd64.whl"
    wheel.write_bytes(b"")
    assert Compiler(env)._find_wheel(out) == wheel
    wheel.unlink()
    with pytest.raises(RuntimeError, match="No wheel"):
        Compiler(env)._find_wheel(out)
