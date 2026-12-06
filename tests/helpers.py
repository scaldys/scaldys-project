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
