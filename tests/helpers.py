"""Helpers shared by the tests."""

import tomllib
from pathlib import Path

#: The deployment_mode a test configuration gets when it sets none.
DEFAULT_TEST_MODE = "wheel_only"


def with_deployment_mode(text: str, mode: str = DEFAULT_TEST_MODE) -> str:
    """
    Return *text* with the ``deployment_mode`` scaldys-project requires.

    Unchanged when ``[app]`` or both platform sections set it; otherwise *mode*
    goes into ``[app]`` (added at the top when absent).
    """
    data = tomllib.loads(text)
    if "deployment_mode" in data.get("app", {}) or all(
        "deployment_mode" in data.get(s, {}) for s in ("windows", "linux")
    ):
        return text
    line = f'deployment_mode = "{mode}"\n'
    if "[app]\n" in text:
        return text.replace("[app]\n", "[app]\n" + line, 1)
    return "[app]\n" + line + text


def write_config(path: Path, text: str = "", mode: str = DEFAULT_TEST_MODE) -> Path:
    """Write ``scaldys-project.toml`` in *path*: *text* with a deployment_mode."""
    path.mkdir(parents=True, exist_ok=True)
    target = path / "scaldys-project.toml"
    target.write_text(with_deployment_mode(text, mode), encoding="utf-8")
    return target


def write_file(path: Path, text: str = "") -> Path:
    """Write *text* to *path*, creating its parent folders, and return *path*."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def make_member(
    root: Path,
    name: str,
    *,
    version: str,
    mode: str,
    dependencies: list[str] | None = None,
    workspace_sources: list[str] | None = None,
    main: bool = False,
    extra_project: str = "",
) -> Path:
    """Create a workspace member under ``root/packages/<name>`` and return its path."""
    path = root / "packages" / name
    pkg = name.replace("-", "_")
    deps = ", ".join(f'"{d}"' for d in dependencies or [])
    text = (
        "[project]\n"
        f'name = "{name}"\n'
        f'version = "{version}"\n'
        'requires-python = ">=3.13"\n'
        f"dependencies = [{deps}]\n"
        f"{extra_project}"
        "\n[build-system]\n"
        'requires = ["setuptools"]\n'
        'build-backend = "setuptools.build_meta"\n'
    )
    if workspace_sources:
        text += "\n[tool.uv.sources]\n" + "".join(
            f"{s} = {{ workspace = true }}\n" for s in workspace_sources
        )
    write_file(path / "pyproject.toml", text)
    write_file(path / "src" / pkg / "__init__.py", "")
    if main:
        write_file(path / "src" / pkg / "__main__.py", "print('hello')\n")
    write_file(path / "tests" / "test_dummy.py", "def test_ok():\n    pass\n")
    write_file(path / "scaldys-project.toml", f'[app]\ndeployment_mode = "{mode}"\n')
    return path
