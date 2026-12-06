"""The Linux packager: scripts, the archive's layout, install.sh and uninstall.sh."""

import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from scaldys_project.platforms.linux import (
    LinuxBuildEnvironment,
    LinuxBuilder,
    LinuxPackager,
    normalize_arch,
    render,
)

EXE_SCRIPT = '#!/bin/sh\necho "hello from @V@ $*"\n'


def _write(path: Path, text: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def make_app(root: Path, version: str = "1.2.0", linux: str = "") -> Path:
    """A standalone application project frozen for Linux in pyinstaller mode."""
    _write(
        root / "pyproject.toml",
        "[project]\n"
        'name = "demo-app"\n'
        f'version = "{version}"\n'
        'requires-python = ">=3.13"\n'
        'license-files = ["LICENSE"]\n',
    )
    _write(root / "LICENSE", "MIT\n")
    _write(root / ".python-version", "3.13\n")
    _write(root / "src" / "demo_app" / "__init__.py")
    _write(root / "src" / "demo_app" / "__main__.py", "print('hi')\n")
    _write(root / "tests" / "test_x.py", "def test_x():\n    pass\n")
    _write(root / "examples" / "sample.txt", "example\n")
    _write(
        root / "scaldys-project.toml",
        '[app]\ndeployment_mode = "pyinstaller"\nexe_name = "demo"\n'
        '[docs]\npublic_doc_dirs = ["manual"]\n' + linux,
    )
    _write(root / "build" / "manual" / "html" / "index.html", "<html></html>")
    _write(root / "build" / "manual" / "html" / "_sources" / "index.rst.txt", "x")
    _write(root / "build" / "manual" / "html" / "objects.inv", "x")
    _write(root / "build" / "manual" / "html" / ".doctrees" / "index.doctree", "x")
    return root


def fake_freeze(env: LinuxBuildEnvironment) -> None:
    """What PyInstaller leaves: bin/<exe> and bin/_internal/ with a dist-info."""
    bin_dir = env.dist_exe_dir_path / "bin"
    _write(bin_dir / env.exe_name, EXE_SCRIPT.replace("@V@", env.version))
    _write(bin_dir / "_internal" / "libfoo.cpython-313-x86_64-linux-gnu.so", "elf")
    _write(bin_dir / "_internal" / "rich-14.0.0.dist-info" / "licenses" / "LICENSE", "MIT rich")
    _write(bin_dir / "_internal" / "rich-14.0.0.dist-info" / "METADATA", "x")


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
    _write(app / "packaging" / "linux" / "install.sh", "#!/bin/sh\necho own @NAME@ @VERSION@\n")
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
    _write(app / "packaging" / "linux" / "postinst.sh", "")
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
    _write(app / "dist" / "demo_app-1.2.0-cp313-cp313-win_amd64.whl")
    _write(app / "dist" / "demo_app-1.2.0-cp313-cp313-manylinux_2_28_x86_64.whl")
    _write(app / "artifacts" / "portable" / "bin" / "demo.exe")
    _write(app / "artifacts" / "linux-aarch64" / "x")
    builder.clean_linux()
    assert not builder.env.linux_artifacts_dir_path.exists()
    assert (app / "dist" / "demo_app-1.2.0-cp313-cp313-win_amd64.whl").exists()
    assert not (app / "dist" / "demo_app-1.2.0-cp313-cp313-manylinux_2_28_x86_64.whl").exists()
    assert (app / "artifacts" / "portable" / "bin" / "demo.exe").exists()
    assert (app / "artifacts" / "linux-aarch64" / "x").exists()


# --- install.sh and uninstall.sh, run with sh ------------------------------------

SH = shutil.which("sh")


def _sh(*args: str | Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    assert SH is not None
    return subprocess.run(
        [SH, *(Path(a).as_posix() if isinstance(a, Path) else a for a in args)],
        capture_output=True,
        text=True,
        env={**os.environ, **(env or {})},
        check=False,
    )


def _unpacked(tmp_path: Path, version: str) -> Path:
    """Build, archive and unpack the demo application of *version*."""
    app = make_app(tmp_path / f"src-{version}", version=version)
    env = LinuxBuildEnvironment(app, arch="x86_64")
    fake_freeze(env)
    packager = LinuxPackager(env)
    archive = packager.archive(packager.stage())
    out = tmp_path / f"unpacked-{version}"
    with tarfile.open(archive) as tar:
        tar.extractall(out, filter="tar")
    return out / f"demo-app-{version}"


@pytest.mark.skipif(SH is None, reason="needs sh")
def test_install_run_and_uninstall_two_versions(tmp_path):
    prefix = tmp_path / "prefix"
    launcher = prefix / "bin" / "demo"
    root = prefix / "share" / "demo-app"

    for version in ("1.2.0", "1.10.0"):
        result = _sh(_unpacked(tmp_path, version) / "install.sh", "--prefix", prefix, "--force")
        assert result.returncode == 0, result.stderr
        assert (root / version / "bin" / "demo").exists()
        assert (root / version / "uninstall.sh").exists()
        assert not (root / version / "install.sh").exists()
        assert _sh(launcher, "x").stdout.strip() == f"hello from {version} x"

    # Removing the version the command runs: it falls back to the newest left.
    result = _sh(root / "1.10.0" / "uninstall.sh")
    assert result.returncode == 0, result.stderr
    assert not (root / "1.10.0").exists()
    assert _sh(launcher).stdout.strip() == "hello from 1.2.0"

    result = _sh(root / "1.2.0" / "uninstall.sh")
    assert result.returncode == 0, result.stderr
    assert not launcher.exists()
    assert not root.exists()


@pytest.mark.skipif(SH is None, reason="needs sh")
def test_install_does_not_replace_a_foreign_command(tmp_path):
    prefix = tmp_path / "prefix"
    _write(prefix / "bin" / "demo", "#!/bin/sh\necho mine\n")
    result = _sh(_unpacked(tmp_path, "1.2.0") / "install.sh", "--prefix", prefix, "--force")
    assert result.returncode == 1
    assert "not written by demo-app" in result.stderr
    assert (prefix / "bin" / "demo").read_text() == "#!/bin/sh\necho mine\n"


@pytest.mark.skipif(SH is None, reason="needs sh")
def test_install_checks_the_architecture(tmp_path):
    unpacked = _unpacked(tmp_path, "1.2.0")
    text = (unpacked / "install.sh").read_text().replace("ARCH='x86_64'", "ARCH='riscv64'")
    _write(unpacked / "install.sh", text)
    result = _sh(unpacked / "install.sh", "--prefix", tmp_path / "prefix")
    assert result.returncode == 1
    assert "this archive is for riscv64" in result.stderr


@pytest.mark.skipif(SH is None, reason="needs sh")
def test_install_help_and_unknown_option(tmp_path):
    unpacked = _unpacked(tmp_path, "1.2.0")
    result = _sh(unpacked / "install.sh", "--help")
    assert result.returncode == 0
    assert "--prefix DIR" in result.stdout
    result = _sh(unpacked / "install.sh", "--bogus")
    assert result.returncode == 2


# --- a real build on Linux -------------------------------------------------------


@pytest.mark.slow
@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="a native Linux build")
def test_build_install_and_run_a_frozen_sample(tmp_path):
    app = make_app(tmp_path / "demo-app")
    _write(app / "src" / "demo_app" / "__main__.py", "import sys\nprint('frozen', *sys.argv[1:])\n")
    builder = LinuxBuilder(app)
    builder.build_distribution()

    out = tmp_path / "unpacked"
    with tarfile.open(builder.env.archive_file_path) as tar:
        tar.extractall(out, filter="tar")
    prefix = tmp_path / "prefix"
    result = _sh(out / "demo-app-1.2.0" / "install.sh", "--prefix", prefix)
    assert result.returncode == 0, result.stderr
    run = subprocess.run(
        [str(prefix / "bin" / "demo"), "ok"], capture_output=True, text=True, check=True
    )
    assert run.stdout.strip() == "frozen ok"


# --- pyruntime -------------------------------------------------------------------

FAKE_UV = """#!/bin/sh
# Records its calls; 'venv' makes the environment, 'pip install' the command.
echo "$*" >> "$(dirname "$0")/../uv.log"
case "$1" in
    venv) for a; do last=$a; done; mkdir -p "$last/bin" ;;
    pip)
        bin=$(dirname "$5")
        printf '#!/bin/sh\necho "pyruntime $*"\n' > "$bin/demo"
        chmod 755 "$bin/demo" ;;
esac
"""


def make_pyruntime_app(root: Path, bundle: bool = False) -> Path:
    app = make_app(
        root,
        linux='[linux]\ndeployment_mode = "pyruntime"\n'
        + ("bundle_pyruntime = true\n" if bundle else ""),
    )
    _write(app / "dist" / "demo_app-1.2.0-py3-none-any.whl", "wheel")
    _write(app / "dist" / "demo_app-1.2.0-cp313-cp313-win_amd64.whl", "windows wheel")
    _write(app / "build" / "internal_wheels" / "demo_lib-1.0.0-py3-none-any.whl", "lib")
    return app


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
    uv = str(_write(tmp_path / "fake-bin" / "uv", "#!/bin/sh\n"))
    monkeypatch.setattr("scaldys_project.platforms.linux.shutil.which", lambda name: uv)
    root = LinuxPackager(env).stage()
    assert "OFFLINE='1'" in (root / "bin" / "setup_pyruntime.sh").read_text()
    (cmd,) = calls
    assert cmd[:6] == [uv, "tool", "run", "--python", "3.13", "pip"]
    assert "download" in cmd and "demo-app==1.2.0" in cmd
    assert cmd[cmd.index("--dest") + 1] == str(root / "wheels")


@pytest.mark.skipif(SH is None, reason="needs sh")
@pytest.mark.parametrize("bundle", [False, True])
def test_install_creates_the_pyruntime(tmp_path, monkeypatch, bundle):
    env = LinuxBuildEnvironment(make_pyruntime_app(tmp_path / "a", bundle=bundle), arch="x86_64")
    monkeypatch.setattr(LinuxPackager, "_download_dependencies", lambda self, wheels: None)
    packager = LinuxPackager(env)
    root = packager.stage()
    _write(root / "bin" / "uv", FAKE_UV)
    out = tmp_path / "unpacked"
    with tarfile.open(packager.archive(root)) as tar:
        tar.extractall(out, filter="tar")

    prefix = tmp_path / "prefix"
    result = _sh(out / "demo-app-1.2.0" / "install.sh", "--prefix", prefix, "--force")
    assert result.returncode == 0, result.stderr
    dest = prefix / "share" / "demo-app" / "1.2.0"
    log = (dest / "uv.log").read_text()
    assert "venv --quiet --python 3.13" in log
    assert ("--offline --no-index" in log) is bundle
    # The path as the shell spells it (Git Bash on Windows writes /tmp/...).
    assert "/prefix/share/demo-app/1.2.0/wheels demo-app==1.2.0" in log
    assert _sh(prefix / "bin" / "demo", "x").stdout.strip() == "pyruntime x"


# --- auditwheel ------------------------------------------------------------------


def test_a_pure_wheel_is_not_repaired(app, monkeypatch):
    env = LinuxBuildEnvironment(app, arch="x86_64")
    monkeypatch.setattr("scaldys_project.platforms.linux.sys.platform", "linux")
    monkeypatch.setattr(env, "run_command", lambda *a, **k: pytest.fail("ran auditwheel"))
    wheel = _write(app / "dist" / "demo_app-1.2.0-py3-none-any.whl", "w")
    assert env.repair_wheel(wheel) == wheel


def test_a_compiled_wheel_is_repaired_for_manylinux(tmp_path, monkeypatch):
    app = make_app(tmp_path / "demo-app", linux='[linux]\nmanylinux = "2_34"\n')
    env = LinuxBuildEnvironment(app, arch="aarch64")
    wheel = _write(app / "dist" / "demo_app-1.2.0-cp313-cp313-linux_aarch64.whl", "w")
    monkeypatch.setattr("scaldys_project.platforms.linux.sys.platform", "linux")
    monkeypatch.setattr(
        "scaldys_project.platforms.linux.shutil.which",
        lambda name: "/usr/bin/auditwheel" if name == "auditwheel" else None,
    )
    calls: list[list[str]] = []

    def run(cmd, *args, **kwargs):
        calls.append(cmd)
        out = Path(cmd[cmd.index("--wheel-dir") + 1])
        _write(out / "demo_app-1.2.0-cp313-cp313-manylinux_2_34_aarch64.whl", "repaired")
        return "", ""

    monkeypatch.setattr(env, "run_command", run)
    repaired = env.repair_wheel(wheel)
    assert calls[0][:4] == ["/usr/bin/auditwheel", "repair", "--plat", "manylinux_2_34_aarch64"]
    assert repaired == app / "dist" / "demo_app-1.2.0-cp313-cp313-manylinux_2_34_aarch64.whl"
    assert repaired.read_text() == "repaired"
    assert not wheel.exists()


def test_auditwheel_runs_through_uv_when_not_installed(app, monkeypatch):
    env = LinuxBuildEnvironment(app, arch="x86_64")
    wheel = _write(app / "dist" / "demo_app-1.2.0-cp313-cp313-linux_x86_64.whl", "w")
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
    wheel = _write(app / "dist" / "demo_app-1.2.0-cp313-cp313-linux_x86_64.whl", "w")
    assert env.repair_wheel(wheel) == wheel


def test_windows_wheels_are_not_repaired(tmp_path):
    from scaldys_project.common.build import BuildEnvironment

    app = make_app(tmp_path / "demo-app")
    wheel = tmp_path / "x-1-cp313-cp313-win_amd64.whl"
    assert BuildEnvironment(app).repair_wheel(wheel) == wheel


@pytest.mark.slow
@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="a native Linux build")
def test_a_compiled_sample_gives_a_manylinux_wheel(tmp_path):
    import zipfile

    app = make_app(
        tmp_path / "demo-app",
        linux='[linux]\ndeployment_mode = "wheel_only"\n',
    )
    _write(app / "src" / "demo_app" / "fast.py", "def twice(x):\n    return 2 * x\n")
    text = (app / "scaldys-project.toml").read_text()
    _write(app / "scaldys-project.toml", '[cython]\ncompiled_modules = ["demo_app.fast"]\n' + text)
    _write(
        app / "pyproject.toml",
        (app / "pyproject.toml").read_text()
        + '\n[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n',
    )
    builder = LinuxBuilder(app)
    builder.build_distribution()

    (wheel,) = (app / "dist").glob("*.whl")
    assert f"manylinux_2_28_{builder.env.arch}" in wheel.name
    names = zipfile.ZipFile(wheel).namelist()
    assert any(n.startswith("demo_app/fast.") and n.endswith(".so") for n in names)
    assert "demo_app/fast.py" not in names
