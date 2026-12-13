"""Unit tests of ``scaldys_project.platforms.windows``: environment, packager, builder."""

import logging
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from scaldys_project.common import build
from scaldys_project.platforms import windows as windows_platform
from scaldys_project.platforms.windows import WindowsBuildEnvironment, WindowsBuilder
from scaldys_project.windows.builder import Compiler, Packager
from tests.helpers import (
    FAKE_UV_EXE,
    declare_compiled_modules,
    pre_flight_step,
    stub_build_work,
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
    checks = MagicMock()
    monkeypatch.setattr(builder.env, "pre_flight_checks", checks)
    pre_flight_step(builder)()
    assert checks.call_args.kwargs["require_c_compiler"] is compiled


def test_windows_build_without_msvc_builds_nothing(tmp_workspace, monkeypatch):
    declare_compiled_modules(tmp_workspace.lib, "wheel_only")
    monkeypatch.setattr(windows_platform, "find_msvc", lambda: None)
    builder = WindowsBuilder(tmp_workspace.lib)
    work = stub_build_work(builder, monkeypatch)
    with pytest.raises(RuntimeError, match="Pre-flight"):
        builder.build_distribution()
    assert work.mock_calls == []


def _install_cmd(run_command: MagicMock) -> list[str]:
    """Return the command of the last ``run_command`` call (the package install step)."""
    return run_command.call_args_list[-1].args[0]


def _mock_env(tmp_path: Path) -> MagicMock:
    """Build a mocked WindowsBuildEnvironment rooted at *tmp_path*."""
    (tmp_path / ".python-version").write_text("3.13\n")
    env = MagicMock()
    env.project_name = "my-app"
    env.requirement = "my-app"  # with [app] bundle_extras: "my-app[a,b]"
    env.python_version_file_path = tmp_path / ".python-version"
    env.artifacts_dir_path = tmp_path / "artifacts"
    env.pyruntime_dir_path = tmp_path / "artifacts" / "windows-x86_64" / "pyruntime"
    env.dist_wheels_dir_path = tmp_path / "dist"
    return env


def test_build_pyruntime_installs_project_wheel(tmp_path):
    """The install step installs the project's own package and pyyaml from dist/."""
    env = _mock_env(tmp_path)
    with patch("scaldys_project.windows.builder.shutil.which", return_value=FAKE_UV_EXE):
        Packager(env)._build_pyruntime()

    cmd = _install_cmd(env.run_command)
    python_exe = tmp_path / "artifacts" / "windows-x86_64" / "pyruntime" / "Scripts" / "python.exe"
    assert cmd[:3] == [FAKE_UV_EXE, "pip", "install"]
    assert cmd[cmd.index("--python") + 1] == str(python_exe)
    assert cmd[cmd.index("--find-links") + 1] == str(tmp_path / "dist")
    assert cmd[-2:] == ["my-app", "pyyaml"]
    assert "softspin" not in cmd


def test_build_pyruntime_installs_the_bundled_extras(tmp_path):
    env = _mock_env(tmp_path)
    env.requirement = "my-app[report,demos]"
    with patch("scaldys_project.windows.builder.shutil.which", return_value=FAKE_UV_EXE):
        Packager(env)._build_pyruntime()
    assert _install_cmd(env.run_command)[-2:] == ["my-app[report,demos]", "pyyaml"]


def test_build_pyruntime_without_uv_raises(tmp_path):
    """A missing uv executable raises RuntimeError before any command runs."""
    env = _mock_env(tmp_path)
    with (
        patch("scaldys_project.windows.builder.shutil.which", return_value=None),
        pytest.raises(RuntimeError, match="uv not found"),
    ):
        Packager(env)._build_pyruntime()
    env.run_command.assert_not_called()


def test_build_pyruntime_uses_name_from_pyproject(tmp_path):
    """The package name flows from pyproject.toml through the environment to uv."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "my-app"\nversion = "1.2.3"\n', encoding="utf-8"
    )
    (tmp_path / "scaldys-project.toml").write_text(
        '[app]\ndeployment_mode = "wheel_only"\n[windows]\ndeployment_mode = "pyruntime"\nbundle_pyruntime = true\n',
        encoding="utf-8",
    )
    (tmp_path / ".python-version").write_text("3.13\n")

    env = WindowsBuildEnvironment(tmp_path)
    assert env.config.windows.bundle_pyruntime is True

    with (
        patch.object(env, "run_command", return_value=("", "")) as run_command,
        patch("scaldys_project.windows.builder.shutil.which", return_value=FAKE_UV_EXE),
    ):
        Packager(env)._build_pyruntime()

    pyruntime_dir = env.project_path / "artifacts" / "windows-x86_64" / "pyruntime"
    commands = [c.args[0] for c in run_command.call_args_list]
    assert commands == [
        [FAKE_UV_EXE, "python", "install", "3.13"],
        [FAKE_UV_EXE, "venv", str(pyruntime_dir), "--python", "3.13"],
        [
            FAKE_UV_EXE,
            "pip",
            "install",
            "--python",
            str(pyruntime_dir / "Scripts" / "python.exe"),
            "--find-links",
            str(env.project_path / "dist"),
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
    from scaldys_project.windows.builder import WindowsBuilder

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
    from scaldys_project.windows.builder import WindowsBuilder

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
    from scaldys_project.windows.builder import WindowsBuilder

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
    from scaldys_project.windows.builder import WindowsBuildEnvironment

    env = WindowsBuildEnvironment(tmp_path)
    windows = tmp_path / "artifacts" / "windows-x86_64"
    assert env.windows_artifacts_dir_path == windows
    assert env.dist_exe_dir_path == windows / "portable"
    assert env.dist_setup_dir_path == windows / "installer"
    assert env.pyruntime_dir_path == windows / "pyruntime"


def test_a_windows_build_cleans_only_windows(tmp_path):
    """The first step of a Windows build (clean) leaves Linux and the guides alone."""
    _setup_mock_project(tmp_path)
    from scaldys_project.windows.builder import WindowsBuilder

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
    (tmp_workspace.lib / "packaging" / "hooks").mkdir(parents=True)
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
    hooks = [cmd[i + 1] for i, a in enumerate(cmd) if a == "--additional-hooks-dir"]
    assert str(tmp_workspace.lib / "packaging" / "hooks") in hooks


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


def test_distribution_steps_include_internal_deps_for_apps_only(tmp_workspace):
    """Only non-wheel_only members with a closure get the internal-deps step."""
    app_steps = [name for name, _ in WindowsBuilder(tmp_workspace.app)._distribution_steps()]
    lib_steps = [name for name, _ in WindowsBuilder(tmp_workspace.lib)._distribution_steps()]
    assert "Building internal dependencies" in app_steps
    assert app_steps.index("Building internal dependencies") < app_steps.index(
        "Building executable"
    )
    assert "Building internal dependencies" not in lib_steps


def test_pyruntime_offline_finds_internal_wheels(tmp_workspace):
    """The offline PythonRuntime install also looks in build/internal_wheels."""
    (tmp_workspace.app / "scaldys-project.toml").write_text(
        '[app]\ndeployment_mode = "wheel_only"\n[windows]\ndeployment_mode = "pyruntime"\nbundle_pyruntime = true\n'
    )
    env = WindowsBuildEnvironment(tmp_workspace.app)
    env.internal_wheels_dir_path.mkdir(parents=True)
    (env.internal_wheels_dir_path / "wslib-0.1.0-py3-none-any.whl").write_bytes(b"")

    with (
        patch.object(env, "run_command", return_value=("", "")) as run_command,
        patch("scaldys_project.windows.builder.shutil.which", return_value=FAKE_UV_EXE),
    ):
        Packager(env)._build_pyruntime()

    cmd = run_command.call_args_list[-1].args[0]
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

    with patch("scaldys_project.windows.builder.shutil.which", return_value=None):
        Packager(env).prepare_windows_files()

    staged = sorted(p.name for p in (env.dist_exe_dir_path / "wheels").iterdir())
    assert staged == ["wsapp-0.2.0-py3-none-any.whl", "wslib-0.1.0-py3-none-any.whl"]


def test_main_skips_docs_step_without_docs_dir(tmp_workspace):
    """build all on a member without docs/ has no documentation step."""
    builder = WindowsBuilder(tmp_workspace.lib)
    with patch.object(builder, "_run_steps") as run_steps:
        builder.main()
    names = [name for name, _ in run_steps.call_args.args[0]]
    assert "Building documentation" not in names


def test_mock_env_without_internal_wheels_unchanged(tmp_path):
    """A MagicMock environment (as in older tests) gets no extra --find-links."""
    (tmp_path / ".python-version").write_text("3.13\n")
    env = MagicMock()
    env.project_name = "my-app"
    env.python_version_file_path = tmp_path / ".python-version"
    env.artifacts_dir_path = tmp_path / "artifacts"
    env.dist_wheels_dir_path = tmp_path / "dist"
    env.internal_wheels_dir_path = tmp_path / "build" / "internal_wheels"
    with patch("scaldys_project.windows.builder.shutil.which", return_value=FAKE_UV_EXE):
        Packager(env)._build_pyruntime()
    cmd = env.run_command.call_args_list[-1].args[0]
    assert cmd.count("--find-links") == 1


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


def test_build_distribution_step_order_for_app(tmp_workspace):
    """build windows on an app: clean, then internal deps, then the executable."""
    builder = WindowsBuilder(tmp_workspace.app)
    with patch.object(builder, "_run_steps") as run_steps:
        builder.build_distribution()
    names = [name for name, _ in run_steps.call_args.args[0]]
    assert names == [
        "Checking project compliance",
        "Pre-flight checks",
        "Cleaning build directories",
        "Building internal dependencies",
        "Building executable",
        "Building installer",
    ]


def test_main_step_order_with_docs(tmp_workspace):
    """build all on an app with docs/: docs come before internal deps."""
    (tmp_workspace.app / "docs").mkdir()
    builder = WindowsBuilder(tmp_workspace.app)
    with patch.object(builder, "_run_steps") as run_steps:
        builder.main()
    names = [name for name, _ in run_steps.call_args.args[0]]
    assert names.index("Building documentation") < names.index("Building internal dependencies")


def test_internal_deps_rebuilt_when_cached_wheel_deleted(tmp_workspace):
    """A cached wheel that no longer exists is rebuilt."""
    calls = []

    def fake_build_wheel(self):
        calls.append(self.env.project_path)
        self.env.dist_dir_path.mkdir(parents=True, exist_ok=True)
        wheel = self.env.dist_dir_path / "wslib-0.1.0-py3-none-any.whl"
        wheel.write_bytes(b"")
        return wheel

    with (
        patch.object(WindowsBuilder, "clean"),
        patch.object(Compiler, "run_cython"),
        patch.object(Compiler, "_build_wheel", autospec=True, side_effect=fake_build_wheel),
    ):
        WindowsBuilder(tmp_workspace.app).build_internal_deps()
        (tmp_workspace.lib / "dist" / "wslib-0.1.0-py3-none-any.whl").unlink()
        WindowsBuilder(tmp_workspace.app).build_internal_deps()
    assert calls == [tmp_workspace.lib, tmp_workspace.lib]
