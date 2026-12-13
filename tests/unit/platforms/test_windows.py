"""Unit tests of ``scaldys_project.platforms.windows``: environment, packager, builder."""

import logging
import shutil
from collections.abc import Callable
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from scaldys_project.common import build
from scaldys_project.common.build import Compiler
from scaldys_project.platforms import windows as windows_platform
from scaldys_project.platforms.windows import Packager, WindowsBuildEnvironment, WindowsBuilder
from tests.helpers import (
    build_windows,
    declare_compiled_modules,
    pre_flight_arguments,
    stub_build_work,
    write_file,
)

pytestmark = pytest.mark.unit


def test_the_windows_environment_is_a_build_environment():
    assert issubclass(windows_platform.WindowsBuildEnvironment, build.BuildEnvironment)


def test_windows_pre_flight_fails_without_msvc(tmp_workspace, monkeypatch, caplog):
    monkeypatch.setattr(windows_platform, "find_msvc", lambda: None)
    env = WindowsBuildEnvironment(tmp_workspace.lib)
    with pytest.raises(RuntimeError, match="Pre-flight"):
        env.pre_flight_checks(require_c_compiler=True)
    assert "Desktop development with C++" in caplog.text


def test_windows_pre_flight_with_msvc(tmp_workspace, monkeypatch, caplog):
    monkeypatch.setattr(windows_platform, "find_msvc", lambda: r"C:\VS\BuildTools")
    with caplog.at_level(logging.INFO):
        WindowsBuildEnvironment(tmp_workspace.lib).pre_flight_checks(require_c_compiler=True)
    assert "MSVC found" in caplog.text


def test_windows_pre_flight_does_not_look_for_msvc_unless_asked(tmp_workspace, monkeypatch):
    find = MagicMock(return_value=None)
    monkeypatch.setattr(windows_platform, "find_msvc", find)
    WindowsBuildEnvironment(tmp_workspace.lib).pre_flight_checks()
    find.assert_not_called()


@pytest.mark.parametrize("compiled", [True, False])
def test_windows_build_asks_for_msvc_when_it_compiles(tmp_workspace, monkeypatch, compiled):
    if compiled:
        declare_compiled_modules(tmp_workspace.lib, "wheel_only")
    builder = WindowsBuilder(tmp_workspace.lib)
    assert pre_flight_arguments(builder, monkeypatch)["require_c_compiler"] is compiled


def test_windows_build_without_msvc_builds_nothing(tmp_workspace, monkeypatch):
    declare_compiled_modules(tmp_workspace.lib, "wheel_only")
    monkeypatch.setattr(windows_platform, "find_msvc", lambda: None)
    builder = WindowsBuilder(tmp_workspace.lib)
    work = stub_build_work(builder, monkeypatch)
    with pytest.raises(RuntimeError, match="Pre-flight"):
        builder.build_distribution()
    assert work.mock_calls == []


def _pyruntime_project(root: Path, app: str = "") -> Path:
    """A standalone ``my-app`` 1.2.3 for Windows pyruntime with an offline installer."""
    write_file(root / "pyproject.toml", '[project]\nname = "my-app"\nversion = "1.2.3"\n')
    write_file(root / ".python-version", "3.13\n")
    write_file(root / "src" / "my_app" / "__init__.py")
    write_file(
        root / "scaldys-project.toml",
        f'[app]\ndeployment_mode = "wheel_only"\n{app}'
        '[windows]\ndeployment_mode = "pyruntime"\nbundle_pyruntime = true\n',
    )
    return root


def test_build_pyruntime_installs_project_wheel(tmp_path, monkeypatch, fake_uv):
    """The install step installs the project's own package and pyyaml from dist/."""
    builder = build_windows(_pyruntime_project(tmp_path / "my-app"), monkeypatch)

    cmd = fake_uv.pip_install()
    python_exe = builder.env.pyruntime_dir_path / "Scripts" / "python.exe"
    assert cmd[:3] == [fake_uv.exe, "pip", "install"]
    assert cmd[cmd.index("--python") + 1] == str(python_exe)
    assert cmd[cmd.index("--find-links") + 1] == str(builder.env.dist_wheels_dir_path)
    assert cmd[-2:] == ["my-app", "pyyaml"]
    assert "softspin" not in cmd


def test_build_pyruntime_installs_the_bundled_extras(tmp_path, monkeypatch, fake_uv):
    project = _pyruntime_project(tmp_path / "my-app", 'bundle_extras = ["report", "demos"]\n')
    build_windows(project, monkeypatch)
    assert fake_uv.pip_install()[-2:] == ["my-app[report,demos]", "pyyaml"]


def test_build_pyruntime_without_uv_raises(tmp_path, monkeypatch, fake_uv):
    """uv gone when the PythonRuntime is pre-built: RuntimeError before any of its commands."""
    project = _pyruntime_project(tmp_path / "my-app")
    dist = project / "dist"
    # uv builds the wheel, then is no longer on PATH.
    monkeypatch.setattr(
        shutil,
        "which",
        lambda name: fake_uv.exe if name == "uv" and not any(dist.glob("*.whl")) else None,
    )
    with pytest.raises(RuntimeError, match="Cannot pre-build the PythonRuntime"):
        build_windows(project, monkeypatch)
    assert fake_uv.wheel_builds() == [project]
    assert [cmd for cmd in fake_uv.commands() if "venv" in cmd or "python" in cmd[1:2]] == []


def test_build_pyruntime_uses_name_from_pyproject(tmp_path, monkeypatch, fake_uv):
    """The package name flows from pyproject.toml through the environment to uv."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "my-app"\nversion = "1.2.3"\n', encoding="utf-8"
    )
    (tmp_path / "scaldys-project.toml").write_text(
        '[app]\ndeployment_mode = "wheel_only"\n[windows]\ndeployment_mode = "pyruntime"\nbundle_pyruntime = true\n',
        encoding="utf-8",
    )
    (tmp_path / ".python-version").write_text("3.13\n")
    write_file(tmp_path / "src" / "my_app" / "__init__.py")

    builder = build_windows(tmp_path, monkeypatch)
    assert builder.env.config.windows.bundle_pyruntime is True

    pyruntime_dir = tmp_path / "artifacts" / "windows-x86_64" / "pyruntime"
    assert fake_uv.commands()[-3:] == [
        [fake_uv.exe, "python", "install", "3.13"],
        [fake_uv.exe, "venv", str(pyruntime_dir), "--python", "3.13"],
        [
            fake_uv.exe,
            "pip",
            "install",
            "--python",
            str(pyruntime_dir / "Scripts" / "python.exe"),
            "--find-links",
            str(tmp_path / "dist"),
            "my-app",
            "pyyaml",
        ],
    ]
    assert pyruntime_dir.is_dir()


def _setup_mock_project(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "my-app"\nversion = "1.0.0"\n', encoding="utf-8"
    )
    (tmp_path / "scaldys-project.toml").write_text(
        '[app]\ndeployment_mode = "wheel_only"\n[windows]\ndeployment_mode = "wheel_only"\n',
        encoding="utf-8",
    )
    # Docs
    (tmp_path / "docs" / "manual" / "source").mkdir(parents=True)
    (tmp_path / "docs" / "manual" / "source" / "conf.py").write_text("", encoding="utf-8")
    (tmp_path / "build" / "manual" / "html").mkdir(parents=True)
    (tmp_path / "build" / "manual" / "html" / "index.html").write_text("docs", encoding="utf-8")

    # Windows compilation & outputs
    (tmp_path / "build" / "compiled").mkdir(parents=True)
    (tmp_path / "build" / "compiled" / "mod.pyd").write_text("binary", encoding="utf-8")
    (tmp_path / "build" / "internal_wheels").mkdir(parents=True)
    (tmp_path / "build" / "internal_wheels" / "dep.whl").write_text("wheel", encoding="utf-8")
    (tmp_path / "build" / "pyinstaller").mkdir(parents=True)
    (tmp_path / "build" / "pyinstaller" / "out.txt").write_text("cache", encoding="utf-8")
    (tmp_path / "build" / "app.spec").write_text("spec", encoding="utf-8")
    (tmp_path / "dist").mkdir(parents=True)
    (tmp_path / "dist" / "my_app-1.0.0-cp313-cp313-win_amd64.whl").write_text(
        "whl", encoding="utf-8"
    )
    (tmp_path / "dist" / "my_app-1.0.0-cp313-cp313-manylinux_2_28_x86_64.whl").write_text(
        "whl", encoding="utf-8"
    )
    for name in (
        "windows-x86_64/installer/setup.exe",
        "linux-x86_64/my-app-1.0.0-linux-x86_64.tar.gz",
        "documentation/manual/index.html",
        "installer/setup.exe",
        "portable/bin/my-app.exe",
    ):
        (tmp_path / "artifacts" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "artifacts" / name).write_text("x", encoding="utf-8")
    (tmp_path / "src" / "my_app").mkdir(parents=True)
    (tmp_path / "src" / "my_app" / "mod.c").write_text("c source", encoding="utf-8")


def test_clean_docs(tmp_path):
    """clean_docs empties build/<doc_unit> but preserves windows and dist artifacts."""
    _setup_mock_project(tmp_path)

    builder = WindowsBuilder(tmp_path)
    builder.clean_docs()

    # Docs output cleaned
    assert not (tmp_path / "build" / "manual" / "html" / "index.html").exists()

    # Windows outputs preserved
    assert (tmp_path / "build" / "compiled" / "mod.pyd").exists()
    assert (tmp_path / "build" / "internal_wheels" / "dep.whl").exists()
    assert (tmp_path / "build" / "pyinstaller" / "out.txt").exists()
    assert (tmp_path / "build" / "app.spec").exists()
    assert (tmp_path / "dist" / "my_app-1.0.0-cp313-cp313-win_amd64.whl").exists()
    assert (tmp_path / "artifacts" / "windows-x86_64" / "installer" / "setup.exe").exists()
    assert (tmp_path / "src" / "my_app" / "mod.c").exists()


def test_clean_windows(tmp_path):
    """clean_windows empties compiled, dist, the Windows artifacts and .c files; Linux and docs stay."""
    _setup_mock_project(tmp_path)

    builder = WindowsBuilder(tmp_path)
    builder.clean_windows()

    # Docs preserved
    assert (tmp_path / "build" / "manual" / "html" / "index.html").exists()

    # Windows outputs removed
    assert not (tmp_path / "build" / "compiled" / "mod.pyd").exists()
    assert not (tmp_path / "build" / "internal_wheels" / "dep.whl").exists()
    assert not (tmp_path / "build" / "pyinstaller" / "out.txt").exists()
    assert not (tmp_path / "build" / "app.spec").exists()
    assert not (tmp_path / "dist" / "my_app-1.0.0-cp313-cp313-win_amd64.whl").exists()
    assert not (tmp_path / "artifacts" / "windows-x86_64" / "installer" / "setup.exe").exists()
    assert not (tmp_path / "src" / "my_app" / "mod.c").exists()
    # The layout before 0.40 is removed
    assert not (tmp_path / "artifacts" / "installer").exists()
    assert not (tmp_path / "artifacts" / "portable").exists()
    # Linux and the shared documentation stay
    assert (tmp_path / "artifacts" / "linux-x86_64" / "my-app-1.0.0-linux-x86_64.tar.gz").exists()
    assert (tmp_path / "artifacts" / "documentation" / "manual" / "index.html").exists()
    assert (tmp_path / "dist" / "my_app-1.0.0-cp313-cp313-manylinux_2_28_x86_64.whl").exists()


def test_clean_all(tmp_path):
    """clean_all removes all build, dist, artifacts and .c files."""
    _setup_mock_project(tmp_path)

    builder = WindowsBuilder(tmp_path)
    builder.clean_all()

    # Everything removed
    assert not (tmp_path / "build" / "manual" / "html" / "index.html").exists()
    assert not (tmp_path / "build" / "compiled" / "mod.pyd").exists()
    assert not (tmp_path / "build" / "internal_wheels" / "dep.whl").exists()
    assert not (tmp_path / "build" / "pyinstaller" / "out.txt").exists()
    assert not (tmp_path / "build" / "app.spec").exists()
    assert not (tmp_path / "dist" / "my_app-1.0.0-cp313-cp313-win_amd64.whl").exists()
    assert not (tmp_path / "artifacts" / "windows-x86_64").exists()
    assert not (tmp_path / "artifacts" / "linux-x86_64").exists()
    assert not (tmp_path / "src" / "my_app" / "mod.c").exists()


def test_windows_artifacts_have_a_folder_of_their_own(tmp_path):
    """Windows builds under artifacts/windows-x86_64/, as Linux under linux-<arch>/."""
    _setup_mock_project(tmp_path)

    env = WindowsBuildEnvironment(tmp_path)
    windows = tmp_path / "artifacts" / "windows-x86_64"
    assert env.windows_artifacts_dir_path == windows
    assert env.dist_exe_dir_path == windows / "portable"
    assert env.dist_setup_dir_path == windows / "installer"
    assert env.pyruntime_dir_path == windows / "pyruntime"


def test_a_windows_build_cleans_only_windows(tmp_path):
    """The first step of a Windows build (clean) leaves Linux and the guides alone."""
    _setup_mock_project(tmp_path)

    WindowsBuilder(tmp_path).clean()

    assert not (tmp_path / "artifacts" / "windows-x86_64" / "installer" / "setup.exe").exists()
    assert not (tmp_path / "build" / "compiled" / "mod.pyd").exists()
    assert (tmp_path / "artifacts" / "linux-x86_64" / "my-app-1.0.0-linux-x86_64.tar.gz").exists()
    assert (tmp_path / "build" / "manual" / "html" / "index.html").exists()
    assert (tmp_path / "dist" / "my_app-1.0.0-cp313-cp313-manylinux_2_28_x86_64.whl").exists()


def test_library_without_main_is_compliant(tmp_workspace):
    """A wheel_only member needs no __main__.py and uses the root .python-version."""
    env = WindowsBuildEnvironment(tmp_workspace.lib)
    env.check_compliance(require_exe=True, require_installer=False)  # no SystemExit


def test_app_without_main_is_not_compliant(tmp_workspace):
    """An app member (not wheel_only) still requires __main__.py."""
    (tmp_workspace.app / "src" / "wsapp" / "__main__.py").unlink()
    env = WindowsBuildEnvironment(tmp_workspace.app)
    with (
        patch("importlib.metadata.distribution"),
        pytest.raises(SystemExit),
    ):
        env.check_compliance(require_exe=True, require_installer=False)


def test_missing_dist_hint_mentions_all_packages(tmp_workspace, caplog):
    """In a workspace, a missing dist-info points at 'uv sync --all-packages'."""
    env = WindowsBuildEnvironment(tmp_workspace.app)
    with caplog.at_level(logging.ERROR), pytest.raises(SystemExit):
        env.check_compliance(require_exe=True, require_installer=False)
    assert any("uv sync --all-packages" in r.message for r in caplog.records)


def test_pyinstaller_args_include_internal_closure(tmp_workspace):
    """The app's PyInstaller command bundles its internal dependencies."""
    env = WindowsBuildEnvironment(tmp_workspace.app)
    with patch.object(env, "run_command", return_value=("", "")) as run_command:
        Compiler(env).run_pyinstaller()

    cmd = run_command.call_args.args[0]
    lib_compiled = str(tmp_workspace.lib / "build" / "compiled")
    app_compiled = str(env.src_compiled_dir_path)
    paths = [cmd[i + 1] for i, a in enumerate(cmd) if a == "--paths"]
    assert paths == [lib_compiled, app_compiled]
    assert cmd[cmd.index("--copy-metadata") + 1] == "wslib"
    collected = [cmd[i + 1] for i, a in enumerate(cmd) if a == "--collect-submodules"]
    assert collected == ["wsapp", "wslib"]
    # Hooks come from the packages (entry point pyinstaller40), never from a folder.
    assert "--additional-hooks-dir" not in cmd


def test_pyinstaller_warns_about_hooks_left_in_packaging(tmp_workspace, caplog):
    """A hook in packaging/hooks/ is no longer passed to PyInstaller: a warning names it."""
    for member in (tmp_workspace.app, tmp_workspace.lib):
        hooks = member / "packaging" / "hooks"
        hooks.mkdir(parents=True)
        (hooks / f"hook-{member.name}.py").write_text("", encoding="utf-8")
    (tmp_workspace.app / "packaging" / "hooks" / "README.md").write_text("", encoding="utf-8")
    env = WindowsBuildEnvironment(tmp_workspace.app)
    with (
        patch.object(env, "run_command", return_value=("", "")) as run_command,
        caplog.at_level(logging.WARNING),
    ):
        Compiler(env).run_pyinstaller()

    assert "--additional-hooks-dir" not in run_command.call_args.args[0]
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 2
    assert any("hook-wsapp.py" in w for w in warnings)
    assert any("hook-wslib.py" in w for w in warnings)
    assert all("_pyinstaller/hooks" in w and "README.md" not in w for w in warnings)


def test_pyinstaller_args_standalone_unchanged(tmp_workspace):
    """A member without internal dependencies gets no extra PyInstaller arguments."""
    env = WindowsBuildEnvironment(tmp_workspace.lib)
    with patch.object(env, "run_command", return_value=("", "")) as run_command:
        Compiler(env).run_pyinstaller()
    cmd = run_command.call_args.args[0]
    assert "--copy-metadata" not in cmd
    assert cmd.count("--paths") == 1


@pytest.mark.parametrize(
    ("setting", "flag", "other"),
    [
        ("", "--console", "--windowed"),  # the default
        ("console = true\n", "--console", "--windowed"),
        ("console = false\n", "--windowed", "--console"),
        ("console = false\n[windows]\nconsole = true\n", "--console", "--windowed"),
    ],
)
def test_pyinstaller_console_or_windowed(tmp_workspace, setting, flag, other):
    """console ([windows], else [app]) chooses PyInstaller's --console or --windowed."""
    (tmp_workspace.lib / "scaldys-project.toml").write_text(
        '[app]\ndeployment_mode = "pyinstaller"\n' + setting
    )
    env = WindowsBuildEnvironment(tmp_workspace.lib)
    with patch.object(env, "run_command", return_value=("", "")) as run_command:
        Compiler(env).run_pyinstaller()
    cmd = run_command.call_args.args[0]
    assert flag in cmd
    assert other not in cmd


def _record_steps(builder: WindowsBuilder, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace the public steps of a build by recorders; return the names they record."""
    steps: list[str] = []

    def recorder(name: str) -> Callable[..., None]:
        return lambda *args, **kwargs: steps.append(name)

    monkeypatch.setattr(builder.env, "check_compliance", recorder("check_compliance"))
    monkeypatch.setattr(builder.env, "pre_flight_checks", recorder("pre_flight_checks"))
    for name in ("clean", "build_docs", "build_internal_deps", "build_exe", "build_installer"):
        monkeypatch.setattr(builder, name, recorder(name))
    return steps


def test_distribution_steps_include_internal_deps_for_apps_only(tmp_workspace, monkeypatch):
    """Only non-wheel_only members with a closure build their internal dependencies."""
    app = WindowsBuilder(tmp_workspace.app)
    app_steps = _record_steps(app, monkeypatch)
    app.build_distribution()
    lib = WindowsBuilder(tmp_workspace.lib)
    lib_steps = _record_steps(lib, monkeypatch)
    lib.build_distribution()
    assert app_steps.index("build_internal_deps") < app_steps.index("build_exe")
    assert "build_internal_deps" not in lib_steps


def test_pyruntime_offline_finds_internal_wheels(tmp_workspace, monkeypatch, fake_uv):
    """The offline PythonRuntime install also looks in build/internal_wheels."""
    (tmp_workspace.app / "scaldys-project.toml").write_text(
        '[app]\ndeployment_mode = "wheel_only"\n[windows]\ndeployment_mode = "pyruntime"\nbundle_pyruntime = true\n'
    )
    env = build_windows(tmp_workspace.app, monkeypatch).env

    assert (env.internal_wheels_dir_path / "wslib-0.1.0-py3-none-any.whl").exists()
    cmd = fake_uv.pip_install()
    links = [cmd[i + 1] for i, a in enumerate(cmd) if a == "--find-links"]
    assert links == [str(env.dist_dir_path), str(env.internal_wheels_dir_path)]
    assert cmd[-2:] == ["wsapp", "pyyaml"]


def test_pyruntime_stages_internal_wheels(tmp_workspace):
    """prepare_windows_files copies internal wheels next to the app wheel."""
    (tmp_workspace.app / "scaldys-project.toml").write_text(
        '[app]\ndeployment_mode = "wheel_only"\n[windows]\ndeployment_mode = "pyruntime"\n'
    )
    env = WindowsBuildEnvironment(tmp_workspace.app)
    env.dist_dir_path.mkdir(parents=True)
    (env.dist_dir_path / "wsapp-0.2.0-py3-none-any.whl").write_bytes(b"")
    env.internal_wheels_dir_path.mkdir(parents=True)
    (env.internal_wheels_dir_path / "wslib-0.1.0-py3-none-any.whl").write_bytes(b"")

    with patch("scaldys_project.platforms.windows.shutil.which", return_value=None):
        Packager(env).prepare_windows_files()

    staged = sorted(p.name for p in (env.dist_exe_dir_path / "wheels").iterdir())
    assert staged == ["wsapp-0.2.0-py3-none-any.whl", "wslib-0.1.0-py3-none-any.whl"]


def test_main_skips_docs_step_without_docs_dir(tmp_workspace, monkeypatch):
    """build all on a member without docs/ has no documentation step."""
    builder = WindowsBuilder(tmp_workspace.lib)
    steps = _record_steps(builder, monkeypatch)
    builder.main()
    assert "build_docs" not in steps


def test_pyruntime_without_internal_wheels_has_one_find_links(tmp_path, monkeypatch, fake_uv):
    """Outside a workspace the PythonRuntime install looks in dist/ only."""
    build_windows(_pyruntime_project(tmp_path / "my-app"), monkeypatch)
    assert fake_uv.pip_install().count("--find-links") == 1


def test_member_without_config_file_uses_root(tmp_workspace):
    """A member with no scaldys-project.toml takes every setting from the root."""
    (tmp_workspace.lib / "scaldys-project.toml").unlink()
    (tmp_workspace.root / "scaldys-project.toml").write_text(
        '[app]\ndeployment_mode = "wheel_only"\n[windows]\ndeployment_mode = "wheel_only"\nscript_dir = "win"\n'
    )
    env = WindowsBuildEnvironment(tmp_workspace.lib)
    assert env.config.windows.script_dir == "win"
    assert env.script_dir_path == (tmp_workspace.lib / "win").resolve()


def test_unmet_constraint_fails_compliance(tmp_workspace, caplog):
    """check_compliance exits when an internal constraint is not met."""
    pyproject = tmp_workspace.app / "pyproject.toml"
    pyproject.write_text(pyproject.read_text().replace("wslib>=0.1", "wslib>=2"))
    env = WindowsBuildEnvironment(tmp_workspace.app)
    with (
        patch("importlib.metadata.distribution"),
        caplog.at_level(logging.ERROR),
        pytest.raises(SystemExit),
    ):
        env.check_compliance(require_exe=True, require_installer=False)
    assert any("wslib>=2" in r.message for r in caplog.records)


def test_app_compliance_passes_when_installed(tmp_workspace):
    """With its dists installed, the app member passes the compliance check."""
    env = WindowsBuildEnvironment(tmp_workspace.app)
    with patch("importlib.metadata.distribution"):
        env.check_compliance(require_exe=True, require_installer=False)


def test_build_distribution_step_order_for_app(tmp_workspace, monkeypatch):
    """build windows on an app: clean, then internal deps, then the executable."""
    builder = WindowsBuilder(tmp_workspace.app)
    steps = _record_steps(builder, monkeypatch)
    builder.build_distribution()
    assert steps == [
        "check_compliance",
        "pre_flight_checks",
        "clean",
        "build_internal_deps",
        "build_exe",
        "build_installer",
    ]


def test_main_step_order_with_docs(tmp_workspace, monkeypatch):
    """build all on an app with docs/: docs come before internal deps."""
    (tmp_workspace.app / "docs").mkdir()
    builder = WindowsBuilder(tmp_workspace.app)
    steps = _record_steps(builder, monkeypatch)
    builder.main()
    assert steps.index("build_docs") < steps.index("build_internal_deps")


def test_internal_deps_rebuilt_when_cached_wheel_deleted(tmp_workspace, fake_uv):
    """A cached wheel that no longer exists is rebuilt."""
    WindowsBuilder(tmp_workspace.app).build_internal_deps()
    (tmp_workspace.lib / "dist" / "wslib-0.1.0-py3-none-any.whl").unlink()
    WindowsBuilder(tmp_workspace.app).build_internal_deps()
    assert fake_uv.wheel_builds() == [tmp_workspace.lib, tmp_workspace.lib]
