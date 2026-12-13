"""Unit tests of ``scaldys_project.platforms.linux``: environment, packager, pre-flight checks."""

import sys
import tarfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from scaldys_project.platforms import linux as linux_platform
from scaldys_project.platforms.linux import (
    LinuxBuildEnvironment,
    LinuxBuilder,
    LinuxPackager,
    normalize_arch,
    render,
)
from tests.helpers import (
    declare_compiled_modules,
    fake_freeze,
    make_app,
    make_pyruntime_app,
    pre_flight_step,
    stub_build_work,
    write_file,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def linux_host(monkeypatch):
    """Act as a native x86_64 Linux host (wheel_only: no PyInstaller needed)."""
    monkeypatch.setattr(linux_platform.sys, "platform", "linux")
    monkeypatch.setattr(linux_platform.platform, "machine", lambda: "x86_64")


def test_linux_pre_flight_fails_without_toolchain(tmp_workspace, monkeypatch, linux_host, caplog):
    declare_compiled_modules(tmp_workspace.lib, "wheel_only")
    monkeypatch.setattr(linux_platform, "linux_toolchain_issues", lambda: ["the C compiler 'gcc'"])
    env = LinuxBuildEnvironment(tmp_workspace.lib, arch="x86_64")
    with pytest.raises(RuntimeError, match="Pre-flight"):
        env.pre_flight_checks(require_c_compiler=True)
    assert "the C compiler 'gcc'" in caplog.text


def test_linux_pre_flight_with_toolchain(tmp_workspace, monkeypatch, linux_host):
    declare_compiled_modules(tmp_workspace.lib, "wheel_only")
    monkeypatch.setattr(linux_platform, "linux_toolchain_issues", list)
    LinuxBuildEnvironment(tmp_workspace.lib, arch="x86_64").pre_flight_checks(
        require_c_compiler=True
    )


def test_linux_container_build_needs_no_local_compiler(tmp_workspace, monkeypatch):
    """Not native: the manylinux image has the compiler and the headers."""
    issues = MagicMock(return_value=["the C compiler 'gcc'"])
    monkeypatch.setattr(linux_platform, "linux_toolchain_issues", issues)
    LinuxBuildEnvironment(tmp_workspace.lib, arch="x86_64").pre_flight_checks(
        native=False, require_c_compiler=True
    )
    issues.assert_not_called()


@pytest.mark.parametrize("compiled", [True, False])
def test_linux_build_asks_for_a_compiler_when_it_compiles(tmp_workspace, monkeypatch, compiled):
    if compiled:
        declare_compiled_modules(tmp_workspace.lib, "wheel_only")
    builder = LinuxBuilder(tmp_workspace.lib, arch="x86_64")
    checks = MagicMock()
    monkeypatch.setattr(builder.env, "pre_flight_checks", checks)
    pre_flight_step(builder)()
    assert checks.call_args.kwargs["require_c_compiler"] is compiled


def test_linux_build_without_compiler_builds_nothing(tmp_workspace, monkeypatch, linux_host):
    declare_compiled_modules(tmp_workspace.lib, "wheel_only")
    monkeypatch.setattr(linux_platform, "linux_toolchain_issues", lambda: ["the C compiler 'gcc'"])
    builder = LinuxBuilder(tmp_workspace.lib, arch="x86_64")
    work = stub_build_work(builder, monkeypatch)
    with pytest.raises(RuntimeError, match="Pre-flight"):
        builder.build_distribution()
    assert work.mock_calls == []


@pytest.fixture
def app(tmp_path: Path) -> Path:
    return make_app(tmp_path / "demo-app")


def test_normalize_arch():
    assert normalize_arch("AMD64") == "x86_64"
    assert normalize_arch("x86_64") == "x86_64"
    assert normalize_arch("arm64") == "aarch64"
    assert normalize_arch("aarch64") == "aarch64"


def test_render_replaces_placeholders_and_uses_lf():
    assert render("a=@NAME@\r\nb=@VERSION@\r\n", {"NAME": "x", "VERSION": "1"}) == "a=x\nb=1\n"


def test_the_environment_of_an_architecture(app):
    env = LinuxBuildEnvironment(app, arch="aarch64")
    assert env.exe_name == "demo"  # from [app]
    assert env.deployment_mode == "pyinstaller"
    assert env.dist_exe_dir_path == app / "artifacts" / "linux-aarch64" / "portable"
    assert env.archive_file_path.name == "demo-app-1.2.0-linux-aarch64.tar.gz"
    values = env.script_values()
    assert (values["NAME"], values["VERSION"], values["EXE"], values["ARCH"]) == (
        "demo-app",
        "1.2.0",
        "demo",
        "aarch64",
    )
    if not sys.platform.startswith("linux"):
        assert values["GLIBC"] == "2.28"  # the [linux] manylinux baseline


def test_the_templates_are_rendered_into_the_archive(app):
    env = LinuxBuildEnvironment(app, arch="x86_64")
    fake_freeze(env)
    root = LinuxPackager(env).stage()
    install = (root / "install.sh").read_bytes()
    assert b"\r\n" not in install
    text = install.decode()
    assert "NAME='demo-app'" in text and "EXE='demo'" in text and "ARCH='x86_64'" in text
    assert "@" + "NAME@" not in text
    assert "VERSION='1.2.0'" in (root / "uninstall.sh").read_text()


def test_a_project_script_replaces_the_template(tmp_path):
    app = make_app(tmp_path / "demo-app")
    write_file(app / "packaging" / "linux" / "install.sh", "#!/bin/sh\necho own @NAME@ @VERSION@\n")
    env = LinuxBuildEnvironment(app, arch="x86_64")
    fake_freeze(env)
    root = LinuxPackager(env).stage()
    assert (root / "install.sh").read_text() == "#!/bin/sh\necho own demo-app 1.2.0\n"
    assert "set -eu" in (root / "uninstall.sh").read_text()  # still the template


def test_the_layout_of_the_archive(app):
    env = LinuxBuildEnvironment(app, arch="x86_64")
    fake_freeze(env)
    packager = LinuxPackager(env)
    archive = packager.archive(packager.stage())
    assert archive == app / "artifacts" / "linux-x86_64" / "demo-app-1.2.0-linux-x86_64.tar.gz"
    with tarfile.open(archive) as tar:
        members = {m.name: m for m in tar.getmembers()}
    top = "demo-app-1.2.0"
    for name in (
        "bin/demo",
        "bin/_internal/libfoo.cpython-313-x86_64-linux-gnu.so",
        "docs/manual/index.html",
        "examples/sample.txt",
        "LICENSE",
        "licenses/rich/licenses/LICENSE",
        "install.sh",
        "uninstall.sh",
    ):
        assert f"{top}/{name}" in members, name
    assert f"{top}/docs/manual/_sources" not in members
    assert f"{top}/docs/manual/objects.inv" not in members
    assert not [m for m in members if m.startswith(f"{top}/docs/manual/.doctrees")]
    assert members[f"{top}/install.sh"].mode == 0o755
    assert members[f"{top}/bin/demo"].mode == 0o755
    assert members[f"{top}/bin/_internal/libfoo.cpython-313-x86_64-linux-gnu.so"].mode == 0o755
    assert members[f"{top}/LICENSE"].mode == 0o644
    assert members[f"{top}/LICENSE"].uname == "root"


def test_staging_needs_the_frozen_executable(app):
    env = LinuxBuildEnvironment(app, arch="x86_64")
    with pytest.raises(RuntimeError, match="PyInstaller executable"):
        LinuxPackager(env).stage()


def test_wheel_only_distributes_the_docs_only(tmp_path):
    app = make_app(tmp_path / "demo-app", linux='[linux]\ndeployment_mode = "wheel_only"\n')
    env = LinuxBuildEnvironment(app, arch="x86_64")
    LinuxPackager(env).build()
    assert (app / "artifacts" / "documentation" / "manual" / "index.html").exists()
    assert not env.archive_file_path.exists()


def test_compliance_rejects_an_unknown_script_and_architecture(tmp_path):
    app = make_app(tmp_path / "demo-app", linux='[linux]\narchitectures = ["x86_64"]\n')
    write_file(app / "packaging" / "linux" / "postinst.sh", "")
    env = LinuxBuildEnvironment(app, arch="aarch64")
    with pytest.raises(SystemExit):
        env.check_compliance(require_exe=True)
    LinuxBuildEnvironment(app, arch="x86_64")  # the architecture alone is fine
    (app / "packaging" / "linux" / "postinst.sh").unlink()
    LinuxBuildEnvironment(app, arch="x86_64").check_compliance(require_exe=True)


@pytest.mark.skipif(sys.platform.startswith("linux"), reason="checks a non-Linux host")
def test_a_native_build_needs_a_linux_host(app):
    with pytest.raises(RuntimeError, match="Pre-flight"):
        LinuxBuildEnvironment(app, arch="x86_64").pre_flight_checks()


def test_clean_linux_keeps_other_platforms(app):
    builder = LinuxBuilder(app, arch="x86_64")
    fake_freeze(builder.env)
    write_file(app / "dist" / "demo_app-1.2.0-cp313-cp313-win_amd64.whl")
    write_file(app / "dist" / "demo_app-1.2.0-cp313-cp313-manylinux_2_28_x86_64.whl")
    write_file(app / "artifacts" / "portable" / "bin" / "demo.exe")
    write_file(app / "artifacts" / "linux-aarch64" / "x")
    builder.clean_linux()
    assert not builder.env.linux_artifacts_dir_path.exists()
    assert (app / "dist" / "demo_app-1.2.0-cp313-cp313-win_amd64.whl").exists()
    assert not (app / "dist" / "demo_app-1.2.0-cp313-cp313-manylinux_2_28_x86_64.whl").exists()
    assert (app / "artifacts" / "portable" / "bin" / "demo.exe").exists()
    assert (app / "artifacts" / "linux-aarch64" / "x").exists()


def test_pyruntime_stages_the_wheels_and_the_setup_script(tmp_path):
    env = LinuxBuildEnvironment(make_pyruntime_app(tmp_path / "demo-app"), arch="x86_64")
    root = LinuxPackager(env).stage()
    assert sorted(p.name for p in (root / "wheels").iterdir()) == [
        "demo_app-1.2.0-py3-none-any.whl",
        "demo_lib-1.0.0-py3-none-any.whl",
    ]
    setup = (root / "bin" / "setup_pyruntime.sh").read_text()
    assert "OFFLINE='0'" in setup and "NAME='demo-app'" in setup
    assert (root / ".python-version").read_text().strip() == "3.13"
    assert not (root / "bin" / "demo").exists()
    assert "MODE='pyruntime'" in (root / "install.sh").read_text()


def test_pyruntime_needs_the_project_wheel(tmp_path):
    app = make_pyruntime_app(tmp_path / "demo-app")
    (app / "dist" / "demo_app-1.2.0-py3-none-any.whl").unlink()
    with pytest.raises(RuntimeError, match="No Linux or pure wheel"):
        LinuxPackager(LinuxBuildEnvironment(app, arch="x86_64")).stage()


def test_linux_ignores_console(tmp_path, monkeypatch):
    """console = false does not make the Linux executable windowed."""
    from scaldys_project.common.build import Compiler

    app = make_app(tmp_path / "demo-app")
    config = app / "scaldys-project.toml"
    config.write_text(config.read_text().replace("[app]\n", "[app]\nconsole = false\n", 1))
    env = LinuxBuildEnvironment(app, arch="x86_64")
    assert env.config.app.console is False
    assert env.console is True
    calls: list[list[str]] = []
    monkeypatch.setattr(env, "run_command", lambda cmd, *a, **k: calls.append(cmd) or ("", ""))
    Compiler(env).run_pyinstaller()
    assert "--console" in calls[0]
    assert "--windowed" not in calls[0]


def test_bundle_pyruntime_downloads_the_dependencies(tmp_path, monkeypatch):
    env = LinuxBuildEnvironment(make_pyruntime_app(tmp_path / "a", bundle=True), arch="x86_64")
    calls: list[list[str]] = []
    monkeypatch.setattr(env, "run_command", lambda cmd, *a, **k: calls.append(cmd) or ("", ""))
    # A real file: on Linux, stage() also copies uv into the archive.
    uv = str(write_file(tmp_path / "fake-bin" / "uv", "#!/bin/sh\n"))
    monkeypatch.setattr("scaldys_project.platforms.linux.shutil.which", lambda name: uv)
    root = LinuxPackager(env).stage()
    assert "OFFLINE='1'" in (root / "bin" / "setup_pyruntime.sh").read_text()
    (cmd,) = calls
    assert cmd[:6] == [uv, "tool", "run", "--python", "3.13", "pip"]
    assert "download" in cmd and "demo-app==1.2.0" in cmd
    assert cmd[cmd.index("--dest") + 1] == str(root / "wheels")


def test_a_pure_wheel_is_not_repaired(app, monkeypatch):
    env = LinuxBuildEnvironment(app, arch="x86_64")
    monkeypatch.setattr("scaldys_project.platforms.linux.sys.platform", "linux")
    monkeypatch.setattr(env, "run_command", lambda *a, **k: pytest.fail("ran auditwheel"))
    wheel = write_file(app / "dist" / "demo_app-1.2.0-py3-none-any.whl", "w")
    assert env.repair_wheel(wheel) == wheel


def test_a_compiled_wheel_is_repaired_for_manylinux(tmp_path, monkeypatch):
    app = make_app(tmp_path / "demo-app", linux='[linux]\nmanylinux = "2_34"\n')
    env = LinuxBuildEnvironment(app, arch="aarch64")
    wheel = write_file(app / "dist" / "demo_app-1.2.0-cp313-cp313-linux_aarch64.whl", "w")
    monkeypatch.setattr("scaldys_project.platforms.linux.sys.platform", "linux")
    monkeypatch.setattr(
        "scaldys_project.platforms.linux.shutil.which",
        lambda name: "/usr/bin/auditwheel" if name == "auditwheel" else None,
    )
    calls: list[list[str]] = []

    def run(cmd, *args, **kwargs):
        calls.append(cmd)
        out = Path(cmd[cmd.index("--wheel-dir") + 1])
        write_file(out / "demo_app-1.2.0-cp313-cp313-manylinux_2_34_aarch64.whl", "repaired")
        return "", ""

    monkeypatch.setattr(env, "run_command", run)
    repaired = env.repair_wheel(wheel)
    assert calls[0][:4] == ["/usr/bin/auditwheel", "repair", "--plat", "manylinux_2_34_aarch64"]
    assert repaired == app / "dist" / "demo_app-1.2.0-cp313-cp313-manylinux_2_34_aarch64.whl"
    assert repaired.read_text() == "repaired"
    assert not wheel.exists()


def test_auditwheel_runs_through_uv_when_not_installed(app, monkeypatch):
    env = LinuxBuildEnvironment(app, arch="x86_64")
    wheel = write_file(app / "dist" / "demo_app-1.2.0-cp313-cp313-linux_x86_64.whl", "w")
    monkeypatch.setattr("scaldys_project.platforms.linux.sys.platform", "linux")
    monkeypatch.setattr(
        "scaldys_project.platforms.linux.shutil.which",
        lambda name: "/bin/uv" if name == "uv" else None,
    )
    calls: list[list[str]] = []
    monkeypatch.setattr(env, "run_command", lambda cmd, *a, **k: calls.append(cmd) or ("", ""))
    with pytest.raises(RuntimeError, match="0 wheels"):
        env.repair_wheel(wheel)
    assert calls[0][:4] == ["/bin/uv", "tool", "run", "auditwheel"]


def test_no_auditwheel_off_linux(app, monkeypatch):
    env = LinuxBuildEnvironment(app, arch="x86_64")
    monkeypatch.setattr("scaldys_project.platforms.linux.sys.platform", "win32")
    wheel = write_file(app / "dist" / "demo_app-1.2.0-cp313-cp313-linux_x86_64.whl", "w")
    assert env.repair_wheel(wheel) == wheel


def test_windows_wheels_are_not_repaired(tmp_path):
    from scaldys_project.common.build import BuildEnvironment

    app = make_app(tmp_path / "demo-app")
    wheel = tmp_path / "x-1-cp313-cp313-win_amd64.whl"
    assert BuildEnvironment(app).repair_wheel(wheel) == wheel
