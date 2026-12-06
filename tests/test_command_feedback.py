"""Every step shows its full command in the terminal before it runs ("Command: ...")."""

import json
import logging
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from scaldys_project.cli.commands import cmd_ci, cmd_format, cmd_init, cmd_publish, cmd_test
from scaldys_project.common.utils import format_command
from scaldys_project.platforms import container
from scaldys_project.platforms.windows import WindowsBuildEnvironment


def _write(path: Path, text: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _ok(*args, **kwargs) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args, 0, stdout="", stderr="")


def _commands(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The 'Command:' lines logged, without the markup around them."""
    return [
        r.getMessage().strip().removeprefix("[dim]").removesuffix("[/dim]")
        for r in caplog.records
        if "Command:" in r.getMessage() and r.levelno == logging.INFO
    ]


@pytest.fixture(autouse=True)
def _info(caplog):
    caplog.set_level(logging.INFO)


# --- the build steps: run_command --------------------------------------------------


def test_run_command_shows_the_command_before_running_it(tmp_workspace, caplog):
    env = WindowsBuildEnvironment(tmp_workspace.lib)
    cmd = [sys.executable, "-c", "print('ran')"]
    out, _ = env.run_command(cmd, "should not fail")
    assert out.strip() == "ran"
    assert _commands(caplog) == [f"Command: {format_command(cmd)}"]


def test_run_command_shows_the_command_that_failed(tmp_workspace, caplog):
    env = WindowsBuildEnvironment(tmp_workspace.lib)
    cmd = [sys.executable, "-c", "raise SystemExit(2)"]
    with pytest.raises(RuntimeError, match="expected failure"):
        env.run_command(cmd, "expected failure")
    assert _commands(caplog) == [f"Command: {format_command(cmd)}"]


# --- publish ----------------------------------------------------------------------


@pytest.mark.parametrize("test_index", [False, True])
def test_publish_shows_the_uv_publish_command(tmp_path, monkeypatch, caplog, test_index):
    wheel = _write(tmp_path / "dist" / "demo-1.0-cp313-cp313-win_amd64.whl")
    run = MagicMock(side_effect=_ok)
    monkeypatch.setattr(cmd_publish.subprocess, "run", run)
    cmd_publish._publish_one(tmp_path, test=test_index)
    cmd = run.call_args.args[0]
    assert cmd[:3] == ["uv", "publish", str(wheel)]
    assert ("testpypi" in cmd) is test_index
    assert _commands(caplog) == [f"Command: {format_command(cmd)}"]


# --- init -------------------------------------------------------------------------


def test_init_shows_the_git_and_uv_sync_commands(tmp_path, monkeypatch, caplog):
    run = MagicMock(side_effect=_ok)
    monkeypatch.setattr(cmd_init.subprocess, "run", run)
    cmd_init._run_post_init(tmp_path, init_git=True, run_sync=True)
    ran = [c.args[0] for c in run.call_args_list]
    assert [c[:2] for c in ran] == [
        ["git", "init"],
        ["git", "add"],
        ["git", "commit"],
        ["uv", "sync"],
    ]
    lines = _commands(caplog)
    assert len(lines) == 4
    for cmd, line in zip(ran, lines, strict=True):
        assert line.startswith(f"Command: {format_command(cmd)}")
        assert f"(in {tmp_path})" in line
    # The commit message has spaces: it is quoted, so the line can be pasted.
    assert format_command(["chore: initial project scaffolded from scaldys-template"]) in lines[2]


def test_init_stops_git_at_the_first_failure(tmp_path, monkeypatch, caplog):
    run = MagicMock(return_value=subprocess.CompletedProcess([], 128))
    monkeypatch.setattr(cmd_init.subprocess, "run", run)
    cmd_init._run_post_init(tmp_path, init_git=True, run_sync=False)
    assert run.call_count == 1
    assert len(_commands(caplog)) == 1
    assert "git initialisation failed" in caplog.text


# --- the container build ----------------------------------------------------------


def test_container_build_shows_the_docker_command(tmp_path, monkeypatch, caplog):
    project = _write(
        tmp_path / "demo-app" / "pyproject.toml",
        '[project]\nname = "demo-app"\nversion = "1.0.0"\n',
    ).parent
    run = MagicMock(side_effect=_ok)
    monkeypatch.setattr(container, "check_docker", lambda: "docker")
    monkeypatch.setattr(container.subprocess, "run", run)
    container.build_in_container(project, "x86_64")
    cmd = run.call_args.args[0]
    assert cmd[:2] == ["docker", "run"]
    assert _commands(caplog) == [f"Command: {format_command(cmd)}"]


# --- ci, format and test ----------------------------------------------------------


@pytest.mark.parametrize("run_step", [cmd_ci._run, cmd_ci._run_format_diff, cmd_format._run])
def test_ci_and_format_show_their_commands(tmp_path, monkeypatch, caplog, run_step):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(subprocess, "run", MagicMock(side_effect=_ok))
    run_step(["uv", "run", "ruff", "check", "."])
    assert _commands(caplog) == ["Command: uv run ruff check ."]


def test_test_shows_its_command_and_folder(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(cmd_test.subprocess, "run", MagicMock(side_effect=_ok))
    cmd_test._run(["uv", "run", "pytest"], tmp_path)
    assert _commands(caplog) == [f"Command: uv run pytest  (in {tmp_path})"]


# --- a shown command can be copied and run -----------------------------------------


def test_a_shown_command_runs_as_is_in_the_shell(tmp_path):
    """Run the shown line through the platform's shell: the program gets the same arguments."""
    args = ["plain", "with space", 'say "hi"', str(tmp_path / "a folder" / "file.txt"), ""]
    script = _write(
        tmp_path / "echo args.py", "import json, sys\nprint(json.dumps(sys.argv[1:]))\n"
    )
    line = format_command([sys.executable, str(script), *args])
    result = subprocess.run(line, shell=True, capture_output=True, text=True, check=True)
    assert json.loads(result.stdout) == args
