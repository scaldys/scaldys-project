"""Real builds on a Linux host: a frozen sample and a compiled manylinux wheel."""

import subprocess
import sys
import tarfile

import pytest

from scaldys_project.platforms.linux import (
    LinuxBuilder,
)
from tests.helpers import (
    make_app,
    run_sh,
    write_file,
)

pytestmark = [pytest.mark.integration, pytest.mark.slow]


@pytest.mark.slow
@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="a native Linux build")
def test_build_install_and_run_a_frozen_sample(tmp_path):
    app = make_app(tmp_path / "demo-app")
    write_file(
        app / "src" / "demo_app" / "__main__.py", "import sys\nprint('frozen', *sys.argv[1:])\n"
    )
    builder = LinuxBuilder(app)
    builder.build_distribution()

    out = tmp_path / "unpacked"
    with tarfile.open(builder.env.archive_file_path) as tar:
        tar.extractall(out, filter="tar")
    prefix = tmp_path / "prefix"
    result = run_sh(out / "demo-app-1.2.0" / "install.sh", "--prefix", prefix)
    assert result.returncode == 0, result.stderr
    run = subprocess.run(
        [str(prefix / "bin" / "demo"), "ok"], capture_output=True, text=True, check=True
    )
    assert run.stdout.strip() == "frozen ok"


@pytest.mark.slow
@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="a native Linux build")
def test_a_compiled_sample_gives_a_manylinux_wheel(tmp_path):
    import zipfile

    app = make_app(
        tmp_path / "demo-app",
        linux='[linux]\ndeployment_mode = "wheel_only"\n',
    )
    write_file(app / "src" / "demo_app" / "fast.py", "def twice(x):\n    return 2 * x\n")
    text = (app / "scaldys-project.toml").read_text()
    write_file(
        app / "scaldys-project.toml", '[cython]\ncompiled_modules = ["demo_app.fast"]\n' + text
    )
    write_file(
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
