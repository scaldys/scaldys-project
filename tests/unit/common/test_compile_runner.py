"""Unit tests of ``scaldys_project.common.compile_runner``: the Cython configuration it reads."""

import pytest

from scaldys_project.common.compile_runner import _load_cython_config
from tests.helpers import write_config

pytestmark = pytest.mark.unit


def test_compile_runner_uses_root_defaults(tmp_workspace, monkeypatch):
    """The Cython runner reads compiled_modules merged with the workspace root defaults."""
    (tmp_workspace.root / "scaldys-project.toml").write_text(
        '[cython]\ncompiled_modules = ["wslib.fast"]\nsource_root = "src"\n'
    )
    monkeypatch.chdir(tmp_workspace.lib)
    assert _load_cython_config() == (["wslib.fast"], "src")


def test_compile_runner_standalone(tmp_path, monkeypatch):
    """Outside a workspace the runner reads only the project's own file."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "solo"\nversion = "1"\n')
    write_config(tmp_path, '[cython]\ncompiled_modules = ["solo.x"]\nsource_root = "lib"\n')
    monkeypatch.chdir(tmp_path)
    assert _load_cython_config() == (["solo.x"], "lib")
