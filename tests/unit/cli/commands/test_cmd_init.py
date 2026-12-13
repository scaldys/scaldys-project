"""
Unit tests of ``scaldys_project.cli.commands.cmd_init``: its options, prompts, template
download and name substitution.

``init`` reads its answers from stdin and copies a template from ``tmp_path``; the network
(``urlretrieve``) and git / uv (``subprocess.run``) are replaced.
"""

import datetime
import io
import subprocess
import urllib.error
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import typer

from scaldys_project.cli.commands import cmd_init
from scaldys_project.common.config import load_config
from tests.helpers import completed_ok, init_answers, make_template, write_file

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("info_logs")]


@pytest.fixture
def work(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty working directory (``init`` is answered not to run git or uv sync)."""
    path = tmp_path / "work"
    path.mkdir()
    monkeypatch.chdir(path)
    return path


def _init(
    monkeypatch: pytest.MonkeyPatch,
    answers: str,
    local: Path | None,
    *,
    template_ref: str = "main",
    force: bool = False,
    no_git: bool = False,
    no_sync: bool = False,
) -> None:
    """Run ``init`` with *answers* on stdin."""
    monkeypatch.setattr("sys.stdin", io.StringIO(answers))
    cmd_init.init(
        local=local, template_ref=template_ref, force=force, no_git=no_git, no_sync=no_sync
    )


def _zip_template(template: Path, archive: Path, root: str) -> None:
    """Write *template* to *archive* under the folder *root*, as GitHub serves it."""
    with zipfile.ZipFile(archive, "w") as zf:
        for path in template.rglob("*"):
            zf.write(path, f"{root}/{path.relative_to(template).as_posix()}")


def test_init_derives_the_package_name_and_slug(tmp_path, work, monkeypatch):
    _init(
        monkeypatch, init_answers("wheel_only", name="My Cool App"), make_template(tmp_path / "t")
    )

    project = work / "my-cool-app"
    assert (project / "src" / "my_cool_app" / "__init__.py").is_file()
    assert 'name = "my-cool-app"' in (project / "pyproject.toml").read_text(encoding="utf-8")


def test_init_asks_again_for_an_unknown_deployment_mode(tmp_path, work, monkeypatch, caplog):
    answers = init_answers("exe\npyruntime")  # a wrong answer, then a valid one

    _init(monkeypatch, answers, make_template(tmp_path / "t"))

    assert "Invalid mode" in caplog.text
    assert load_config(work / "demo-app").app.deployment_mode == "pyruntime"


def test_init_replaces_the_template_names(tmp_path, work, monkeypatch):
    template = make_template(tmp_path / "t")
    write_file(
        template / "README.md",
        "# Scaldys-Template\nimport scaldys_template\n"
        "https://github.com/scaldys/scaldys-template\nscaldys@scaldys.net\n(c) Scaldys\n",
    )

    answers = init_answers("wheel_only", organization="Acme", github="octo")

    _init(monkeypatch, answers, template)

    assert (work / "demo-app" / "README.md").read_text(encoding="utf-8") == (
        "# demo-app\nimport demo_app\nhttps://github.com/octo/demo-app\n\n(c) Acme\n"
    )


def _conf_template(root: Path) -> Path:
    """A template with the pyproject.toml and Sphinx conf.py placeholders ``init`` fills in."""
    template = make_template(root)
    write_file(
        template / "pyproject.toml",
        '[project]\nname = "scaldys-template"\nversion = "0.9.0"\n'
        'description = "A skeleton for Python projects by Scaldys."\n',
    )
    write_file(
        template / "docs" / "conf.py",
        'copyright = "2024-2026, scaldys_template"\nauthor = "scaldys_template"\n',
    )
    return template


def test_init_sets_the_description_and_version(tmp_path, work, monkeypatch):
    answers = init_answers("wheel_only", description="Tools.", version="1.2.3")

    _init(monkeypatch, answers, _conf_template(tmp_path / "t"))

    pyproject = (work / "demo-app" / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "1.2.3"' in pyproject
    assert 'description = "Tools."' in pyproject


@pytest.mark.parametrize(
    ("author", "credited"), [("Ada", "Ada"), ("", "demo_app")], ids=["author", "no author"]
)
def test_init_credits_the_author_in_the_docs(tmp_path, work, monkeypatch, author, credited):
    """The Sphinx copyright is this year's, the author's, or the package's without one."""
    before = datetime.datetime.now(datetime.UTC).year

    _init(monkeypatch, init_answers("wheel_only", author=author), _conf_template(tmp_path / "t"))

    after = datetime.datetime.now(datetime.UTC).year
    conf = (work / "demo-app" / "docs" / "conf.py").read_text(encoding="utf-8")
    assert conf in {
        f'copyright = "{year}, {credited}"\nauthor = "{credited}"\n' for year in (before, after)
    }


@pytest.mark.parametrize(
    ("written", "left_out"),
    [
        (".git/HEAD", ".git"),
        ("dist/x.whl", "dist"),
        ("src/scaldys_template/__pycache__/a.pyc", "src/demo_app/__pycache__"),
        ("uv.lock", "uv.lock"),
        ("x.egg-info/PKG-INFO", "x.egg-info"),
    ],
    ids=["git", "dist", "pycache", "lock file", "egg-info"],
)
def test_init_leaves_out_build_output_and_caches(tmp_path, work, monkeypatch, written, left_out):
    template = make_template(tmp_path / "t")
    write_file(template / written)

    _init(monkeypatch, init_answers("wheel_only"), template)

    assert not (work / "demo-app" / left_out).exists()


def test_init_copies_binary_files_unchanged(tmp_path, work, monkeypatch):
    template = make_template(tmp_path / "t")
    (template / "logo.png").write_bytes(b"\x89PNG scaldys_template")

    _init(monkeypatch, init_answers("wheel_only"), template)

    assert (work / "demo-app" / "logo.png").read_bytes() == b"\x89PNG scaldys_template"


def test_init_aborts_when_not_confirmed(tmp_path, work, monkeypatch, caplog):
    with pytest.raises(typer.Exit) as stopped:
        _init(monkeypatch, init_answers("wheel_only", proceed=False), make_template(tmp_path / "t"))

    assert stopped.value.exit_code == 0
    assert "Aborted" in caplog.text
    assert list(work.iterdir()) == []


def test_init_refuses_an_existing_target_without_force(tmp_path, work, monkeypatch, caplog):
    kept = write_file(work / "demo-app" / "mine.txt", "keep me")

    with pytest.raises(typer.Exit) as stopped:
        _init(monkeypatch, init_answers("wheel_only"), make_template(tmp_path / "t"))

    assert stopped.value.exit_code == 1
    assert "already exists" in caplog.text
    assert kept.read_text(encoding="utf-8") == "keep me"


def test_init_force_replaces_an_existing_target(tmp_path, work, monkeypatch):
    old = write_file(work / "demo-app" / "mine.txt")

    _init(monkeypatch, init_answers("wheel_only"), make_template(tmp_path / "t"), force=True)

    assert not old.exists()
    assert (work / "demo-app" / "pyproject.toml").is_file()


@pytest.mark.parametrize(
    ("answers", "no_git", "no_sync"),
    [
        (init_answers("wheel_only", git=True), True, False),
        (init_answers("wheel_only", sync=True), False, True),
    ],
    ids=["--no-git", "--no-sync"],
)
def test_init_options_overrule_the_answers(tmp_path, work, monkeypatch, answers, no_git, no_sync):
    run = MagicMock(side_effect=completed_ok)
    monkeypatch.setattr(cmd_init.subprocess, "run", run)

    _init(monkeypatch, answers, make_template(tmp_path / "t"), no_git=no_git, no_sync=no_sync)

    run.assert_not_called()


def test_init_warns_when_uv_sync_fails(tmp_path, work, monkeypatch, caplog):
    monkeypatch.setattr(
        cmd_init.subprocess, "run", MagicMock(return_value=subprocess.CompletedProcess([], 1))
    )

    _init(monkeypatch, init_answers("wheel_only", sync=True), make_template(tmp_path / "t"))

    assert "uv sync failed" in caplog.text
    assert (work / "demo-app" / "pyproject.toml").is_file()


def test_init_rejects_a_local_template_that_is_no_folder(tmp_path, work, monkeypatch, caplog):
    with pytest.raises(typer.Exit) as stopped:
        _init(monkeypatch, init_answers("wheel_only"), tmp_path / "missing")

    assert stopped.value.exit_code == 1
    assert "not a directory" in caplog.text
    assert not (work / "demo-app").exists()


HEADS_URL = "https://github.com/scaldys/scaldys-template/archive/refs/heads/v1.zip"
TAGS_URL = "https://github.com/scaldys/scaldys-template/archive/refs/tags/v1.zip"


@pytest.mark.parametrize(
    ("branch", "tried"),
    [(True, [HEADS_URL]), (False, [HEADS_URL, TAGS_URL])],
    ids=["branch", "tag"],
)
def test_init_downloads_the_template_ref(tmp_path, work, monkeypatch, branch, tried):
    """The ref is looked up as a branch, then as a tag."""
    template = make_template(tmp_path / "t")
    urls: list[str] = []

    def urlretrieve(url: str, filename: Path) -> None:
        urls.append(url)
        if "/heads/" in url and not branch:
            raise urllib.error.URLError("Not Found")
        _zip_template(template, filename, "scaldys-template-v1")

    monkeypatch.setattr(cmd_init.urllib.request, "urlretrieve", urlretrieve)

    _init(monkeypatch, init_answers("wheel_only"), None, template_ref="v1")

    assert urls == tried
    assert (work / "demo-app" / "src" / "demo_app" / "__init__.py").is_file()


def test_init_stops_when_the_download_fails(work, monkeypatch, caplog):
    monkeypatch.setattr(
        cmd_init.urllib.request, "urlretrieve", MagicMock(side_effect=OSError("offline"))
    )
    temp_dirs: list[Path] = []
    mkdtemp = cmd_init.tempfile.mkdtemp

    def tracked_mkdtemp() -> str:
        temp_dirs.append(Path(mkdtemp()))
        return str(temp_dirs[-1])

    monkeypatch.setattr(cmd_init.tempfile, "mkdtemp", tracked_mkdtemp)

    with pytest.raises(typer.Exit) as stopped:
        _init(monkeypatch, init_answers("wheel_only"), None)

    assert stopped.value.exit_code == 1
    assert "Download failed" in caplog.text
    assert "offline" in caplog.text
    assert not (work / "demo-app").exists()
    assert temp_dirs and not any(d.exists() for d in temp_dirs)  # the download folder is removed


def test_init_rejects_an_archive_without_one_root_folder(tmp_path, work, monkeypatch, caplog):
    template = make_template(tmp_path / "t")

    def urlretrieve(url: str, filename: Path) -> None:
        _zip_template(template, filename, "a")
        with zipfile.ZipFile(filename, "a") as zf:
            zf.writestr("b/README.md", "")

    monkeypatch.setattr(cmd_init.urllib.request, "urlretrieve", urlretrieve)

    with pytest.raises(typer.Exit) as stopped:
        _init(monkeypatch, init_answers("wheel_only"), None)

    assert stopped.value.exit_code == 1
    assert "expected exactly one root directory" in caplog.text
    assert not (work / "demo-app").exists()
