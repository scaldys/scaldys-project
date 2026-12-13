"""Unit tests of ``scaldys_project.common.compile_runner``: the extensions it compiles."""

import os
import runpy
import sys
from typing import Any

import pytest
import setuptools
from Cython import Build

from tests.helpers import write_config

pytestmark = pytest.mark.unit


def _run_compile_runner(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any] | None:
    """
    Run ``python -m scaldys_project.common.compile_runner build_ext`` in this process.

    Cython and setuptools are replaced at their entry points: the extensions are not
    compiled. Returns the keyword arguments given to ``setup()``, or None when the
    runner exits before it.
    """
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(setuptools, "setup", lambda **kwargs: calls.append(kwargs))
    monkeypatch.setattr(Build, "cythonize", lambda extensions, **kwargs: extensions)
    monkeypatch.setattr(sys, "argv", ["compile_runner", "build_ext"])
    monkeypatch.delitem(sys.modules, "scaldys_project.common.compile_runner", raising=False)
    try:
        runpy.run_module("scaldys_project.common.compile_runner", run_name="__main__")
    except SystemExit as exc:
        assert exc.code == 0
        return None
    (kwargs,) = calls
    return kwargs


def test_compile_runner_uses_root_defaults(tmp_workspace, monkeypatch):
    """The Cython runner reads compiled_modules merged with the workspace root defaults."""
    (tmp_workspace.root / "scaldys-project.toml").write_text(
        '[cython]\ncompiled_modules = ["wslib.fast"]\nsource_root = "src"\n'
    )
    monkeypatch.chdir(tmp_workspace.lib)
    kwargs = _run_compile_runner(monkeypatch)
    assert kwargs is not None
    assert [(e.name, e.sources) for e in kwargs["ext_modules"]] == [
        ("wslib.fast", [os.path.join("src", "wslib", "fast.py")])
    ]
    assert kwargs["package_dir"] == {"": "src"}


def test_compile_runner_standalone(tmp_path, monkeypatch):
    """Outside a workspace the runner reads only the project's own file."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "solo"\nversion = "1"\n')
    write_config(tmp_path, '[cython]\ncompiled_modules = ["solo.x"]\nsource_root = "lib"\n')
    monkeypatch.chdir(tmp_path)
    kwargs = _run_compile_runner(monkeypatch)
    assert kwargs is not None
    assert [e.name for e in kwargs["ext_modules"]] == ["solo.x"]
    assert kwargs["package_dir"] == {"": "lib"}


def test_compile_runner_without_modules_compiles_nothing(tmp_path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "solo"\nversion = "1"\n')
    write_config(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert _run_compile_runner(monkeypatch) is None
