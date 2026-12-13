"""install.sh and uninstall.sh of a Linux archive, run with ``sh``."""

import tarfile
from pathlib import Path

import pytest

from scaldys_project.platforms.linux import LinuxBuildEnvironment, LinuxPackager
from tests.helpers import (
    FAKE_UV_SCRIPT,
    SH,
    fake_freeze,
    make_app,
    make_pyruntime_app,
    run_sh,
    write_file,
)

pytestmark = pytest.mark.integration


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
        result = run_sh(_unpacked(tmp_path, version) / "install.sh", "--prefix", prefix, "--force")
        assert result.returncode == 0, result.stderr
        assert (root / version / "bin" / "demo").exists()
        assert (root / version / "uninstall.sh").exists()
        assert not (root / version / "install.sh").exists()
        assert run_sh(launcher, "x").stdout.strip() == f"hello from {version} x"

    # Removing the version the command runs: it falls back to the newest left.
    result = run_sh(root / "1.10.0" / "uninstall.sh")
    assert result.returncode == 0, result.stderr
    assert not (root / "1.10.0").exists()
    assert run_sh(launcher).stdout.strip() == "hello from 1.2.0"

    result = run_sh(root / "1.2.0" / "uninstall.sh")
    assert result.returncode == 0, result.stderr
    assert not launcher.exists()
    assert not root.exists()


@pytest.mark.skipif(SH is None, reason="needs sh")
def test_install_does_not_replace_a_foreign_command(tmp_path):
    prefix = tmp_path / "prefix"
    write_file(prefix / "bin" / "demo", "#!/bin/sh\necho mine\n")
    result = run_sh(_unpacked(tmp_path, "1.2.0") / "install.sh", "--prefix", prefix, "--force")
    assert result.returncode == 1
    assert "not written by demo-app" in result.stderr
    assert (prefix / "bin" / "demo").read_text() == "#!/bin/sh\necho mine\n"


@pytest.mark.skipif(SH is None, reason="needs sh")
def test_install_checks_the_architecture(tmp_path):
    unpacked = _unpacked(tmp_path, "1.2.0")
    text = (unpacked / "install.sh").read_text().replace("ARCH='x86_64'", "ARCH='riscv64'")
    write_file(unpacked / "install.sh", text)
    result = run_sh(unpacked / "install.sh", "--prefix", tmp_path / "prefix")
    assert result.returncode == 1
    assert "this archive is for riscv64" in result.stderr


@pytest.mark.skipif(SH is None, reason="needs sh")
def test_install_help_and_unknown_option(tmp_path):
    unpacked = _unpacked(tmp_path, "1.2.0")
    result = run_sh(unpacked / "install.sh", "--help")
    assert result.returncode == 0
    assert "--prefix DIR" in result.stdout
    result = run_sh(unpacked / "install.sh", "--bogus")
    assert result.returncode == 2


@pytest.mark.skipif(SH is None, reason="needs sh")
@pytest.mark.parametrize("bundle", [False, True])
def test_install_creates_the_pyruntime(tmp_path, bundle, fake_uv):
    env = LinuxBuildEnvironment(make_pyruntime_app(tmp_path / "a", bundle=bundle), arch="x86_64")
    packager = LinuxPackager(env)
    root = packager.stage()
    # An offline archive downloads the dependency wheels when it is staged.
    assert any("download" in cmd for cmd in fake_uv.commands()) is bundle
    write_file(root / "bin" / "uv", FAKE_UV_SCRIPT)
    out = tmp_path / "unpacked"
    with tarfile.open(packager.archive(root)) as tar:
        tar.extractall(out, filter="tar")

    prefix = tmp_path / "prefix"
    result = run_sh(out / "demo-app-1.2.0" / "install.sh", "--prefix", prefix, "--force")
    assert result.returncode == 0, result.stderr
    dest = prefix / "share" / "demo-app" / "1.2.0"
    log = (dest / "uv.log").read_text()
    assert "venv --quiet --python 3.13" in log
    assert ("--offline --no-index" in log) is bundle
    # The path as the shell spells it (Git Bash on Windows writes /tmp/...).
    assert "/prefix/share/demo-app/1.2.0/wheels demo-app==1.2.0" in log
    assert run_sh(prefix / "bin" / "demo", "x").stdout.strip() == "pyruntime x"
