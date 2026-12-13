"""Fixtures of the unit tests of ``scaldys_project.common``."""

from pathlib import Path

import pytest

from tests.helpers import make_member, write_file


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    """An umbrella app with extras, like trill-py; 'core' has an extra 'report'."""
    root = tmp_path / "ws"
    write_file(
        root / "pyproject.toml",
        '[tool.uv.workspace]\nmembers = ["packages/*"]\n'
        "[tool.uv.sources]\n"
        + "".join(
            f"{n} = {{ workspace = true }}\n" for n in ("store", "report", "core", "viz", "app")
        ),
    )
    write_file(root / ".python-version", "3.13\n")
    make_member(root, "store", version="1.0.0", mode="wheel_only")
    make_member(root, "report", version="1.0.0", mode="wheel_only", dependencies=["store==1.0.0"])
    make_member(
        root,
        "core",
        version="1.0.0",
        mode="wheel_only",
        dependencies=["store==1.0.0"],
        extra_project='[project.optional-dependencies]\nreport = ["report==1.0.0"]\n',
    )
    make_member(root, "viz", version="1.0.0", mode="wheel_only", dependencies=["store==1.0.0"])
    make_member(
        root,
        "app",
        version="1.0.0",
        mode="pyinstaller",
        dependencies=["store==1.0.0"],
        main=True,
        extra_project="[project.optional-dependencies]\n"
        'rotating = ["core[report]==1.0.0"]\n'
        'viz = ["viz==1.0.0"]\n'
        'all = ["app[rotating,viz]"]\n',
    )
    return root
