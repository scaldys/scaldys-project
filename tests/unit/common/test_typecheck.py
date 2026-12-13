"""Unit tests of ``scaldys_project.common.typecheck``: the platforms 'ci typecheck' checks."""

from pathlib import Path

import pytest

from scaldys_project.common.config import TYPECHECK_PLATFORMS, CiConfig, ConfigError
from scaldys_project.common.typecheck import (
    PYRIGHT_PLATFORMS,
    declared_platforms,
    pyright_platform_args,
    typecheck_platforms,
)

pytestmark = pytest.mark.unit


def _file(path: Path, text: str) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    target = path / "scaldys-project.toml"
    target.write_text(text, encoding="utf-8")
    return target


def test_every_platform_has_a_pyright_name():
    assert set(PYRIGHT_PLATFORMS) == set(TYPECHECK_PLATFORMS)
    assert PYRIGHT_PLATFORMS["macos"] == "Darwin"


def test_declared_platforms_of_several_files(tmp_path):
    root = _file(tmp_path, '[app]\ndeployment_mode = "wheel_only"\n')
    lib = _file(tmp_path / "lib", '[linux]\narchitectures = ["x86_64"]\n')
    app = _file(tmp_path / "app", "[windows]\n[linux]\n")
    assert declared_platforms([root]) == []
    assert declared_platforms([root, lib]) == ["linux"]
    assert declared_platforms([lib, app, tmp_path / "missing.toml"]) == ["windows", "linux"]


def test_a_commented_section_declares_nothing(tmp_path):
    config = _file(tmp_path, '# [linux]\n[app]\ndeployment_mode = "wheel_only"\n')
    assert declared_platforms([config]) == []


def test_declared_platforms_of_a_malformed_file(tmp_path):
    config = _file(tmp_path, "[linux\n")
    with pytest.raises(ConfigError, match="malformed TOML"):
        declared_platforms([config])


@pytest.mark.parametrize(
    ("host", "sections", "expected"),
    [
        ("windows", "", ["windows"]),  # no platform section: this computer only
        ("windows", "[windows]\n", ["windows"]),
        ("windows", "[windows]\n[linux]\n", ["windows", "linux"]),
        ("windows", "[linux]\n", ["windows", "linux"]),
        ("linux", "[windows]\n[linux]\n", ["linux", "windows"]),  # this computer first
        ("macos", "[windows]\n[linux]\n", ["macos", "windows", "linux"]),
    ],
)
def test_the_default_platforms(tmp_path, host, sections, expected):
    config = _file(tmp_path, sections)
    assert typecheck_platforms(CiConfig(), [config], host) == expected


def test_the_configured_platforms_win(tmp_path):
    config = _file(tmp_path, "[windows]\n[linux]\n")
    ci = CiConfig(typecheck_platforms=["linux", "macos"])
    assert typecheck_platforms(ci, [config], "windows") == ["linux", "macos"]


def test_pyright_arguments():
    assert pyright_platform_args("windows", "windows") == []  # pyright's default
    assert pyright_platform_args("linux", "windows") == ["--pythonplatform", "Linux"]
    assert pyright_platform_args("macos", "windows") == ["--pythonplatform", "Darwin"]
    assert pyright_platform_args("windows", "linux") == ["--pythonplatform", "Windows"]
