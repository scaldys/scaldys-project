"""Unit tests of ``scaldys_project.common.config``: loading, merging and validating the settings."""

import tempfile
from pathlib import Path

import pytest

from scaldys_project.common.config import (
    SOURCE_APP,
    SOURCE_DEFAULT,
    SOURCE_PROJECT,
    SOURCE_ROOT,
    AppConfig,
    ConfigError,
    ConfigNotFoundError,
    is_virtual_root,
    load_config,
    read_config_data,
    setting_source,
)
from tests.helpers import write_file

pytestmark = pytest.mark.unit


MODE = 'deployment_mode = "wheel_only"\n'


def _with_mode(text: str) -> str:
    """*text* with the required deployment_mode in [app], unless it sets one."""
    if "deployment_mode" in text:
        return text
    if "[app]\n" in text:
        return text.replace("[app]\n", "[app]\n" + MODE, 1)
    return "[app]\n" + MODE + text


def _write_config(path: Path, text: str) -> None:
    (path / "scaldys-project.toml").write_text(_with_mode(text), encoding="utf-8")


def test_load_config_without_a_file_stops():
    """No scaldys-project.toml: no defaults, an error naming where it looked."""
    with tempfile.TemporaryDirectory() as tmpdir, pytest.raises(ConfigNotFoundError) as info:
        load_config(Path(tmpdir))
    assert info.value.project_path == Path(tmpdir)
    assert info.value.workspace_root is None
    assert "scaldys-project.toml" in str(info.value)


def test_a_member_and_its_root_without_a_file_stop(tmp_path):
    member = tmp_path / "packages" / "lib"
    member.mkdir(parents=True)
    with pytest.raises(ConfigNotFoundError) as info:
        load_config(member, tmp_path)
    assert info.value.workspace_root == tmp_path
    assert "workspace root" in str(info.value)


def test_an_empty_file_needs_deployment_mode(tmp_path):
    (tmp_path / "scaldys-project.toml").write_text("", encoding="utf-8")
    with pytest.raises(ConfigError, match="deployment_mode is required, and it is not set"):
        load_config(tmp_path)


@pytest.mark.parametrize(
    ("text", "missing"),
    [
        ('[windows]\ndeployment_mode = "pyinstaller"\n', "linux"),
        ('[linux]\ndeployment_mode = "pyinstaller"\n', "windows"),
    ],
)
def test_one_platform_alone_is_not_enough(tmp_path, text, missing):
    (tmp_path / "scaldys-project.toml").write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match=rf"but \[{missing}\] does not"):
        load_config(tmp_path)


def test_deployment_mode_in_every_platform_section_is_enough(tmp_path):
    (tmp_path / "scaldys-project.toml").write_text(
        '[windows]\ndeployment_mode = "pyinstaller"\n[linux]\ndeployment_mode = "pyruntime"\n',
        encoding="utf-8",
    )
    cfg = load_config(tmp_path)
    assert (cfg.windows.deployment_mode, cfg.linux.deployment_mode) == ("pyinstaller", "pyruntime")
    assert cfg.app.deployment_mode is None


def test_a_minimal_file_gives_the_defaults(tmp_path):
    _write_config(tmp_path, "")
    cfg = load_config(tmp_path)
    assert cfg.app == AppConfig(deployment_mode="wheel_only")
    assert cfg.cython.compiled_modules == []
    assert cfg.cython.source_root == "src"
    assert cfg.windows.script_dir == "packaging/windows"
    assert cfg.docs.public_doc_dirs == []
    assert cfg.format.markdown_targets is None


def test_a_virtual_workspace_root_needs_no_deployment_mode(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["packages/*"]\n', encoding="utf-8"
    )
    (tmp_path / "scaldys-project.toml").write_text(
        '[format]\nmarkdown_targets = ["README.md"]\n', encoding="utf-8"
    )
    assert is_virtual_root(tmp_path)
    assert load_config(tmp_path).format.markdown_targets == ["README.md"]


def test_a_project_is_not_a_virtual_root(tmp_path):
    assert not is_virtual_root(tmp_path)  # no pyproject.toml
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "x"\n[tool.uv.workspace]\nmembers = []\n', encoding="utf-8"
    )
    assert not is_virtual_root(tmp_path)


def test_a_malformed_file_is_a_config_error(tmp_path):
    (tmp_path / "scaldys-project.toml").write_text("[app\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="malformed TOML"):
        load_config(tmp_path)


def test_setting_source_of_a_standalone_project(tmp_path):
    _write_config(tmp_path, '[windows]\nscript_dir = "w"\n[format]\nmarkdown_targets = []\n')
    raw = read_config_data(tmp_path)
    assert not raw.member
    assert setting_source(raw, "windows", "script_dir") == SOURCE_PROJECT
    assert setting_source(raw, "windows", "deployment_mode") == SOURCE_APP
    assert setting_source(raw, "app", "deployment_mode") == SOURCE_PROJECT
    assert setting_source(raw, "linux", "manylinux") == SOURCE_DEFAULT
    assert setting_source(raw, "format", "markdown_targets") == SOURCE_PROJECT


def test_setting_source_of_a_member(tmp_path):
    member = tmp_path / "packages" / "lib"
    member.mkdir(parents=True)
    _write_config(tmp_path, '[linux]\nmanylinux = "2_34"\n[format]\nmarkdown_targets = []\n')
    (member / "scaldys-project.toml").write_text(
        '[cython]\nsource_root = "lib"\n[format]\nmarkdown_targets = ["x.md"]\n',
        encoding="utf-8",
    )
    raw = read_config_data(member, tmp_path)
    assert raw.member
    assert raw.own_file == member / "scaldys-project.toml"
    assert raw.root_file == tmp_path / "scaldys-project.toml"
    assert setting_source(raw, "cython", "source_root") == SOURCE_PROJECT
    assert setting_source(raw, "linux", "manylinux") == SOURCE_ROOT
    assert setting_source(raw, "app", "deployment_mode") == SOURCE_ROOT
    assert setting_source(raw, "linux", "deployment_mode") == SOURCE_APP
    # [format] is the root's: the member's own is ignored.
    assert setting_source(raw, "format", "markdown_targets") == SOURCE_ROOT
    assert load_config(member, tmp_path).format.markdown_targets == []


def test_a_member_may_use_the_root_file_alone(tmp_path):
    member = tmp_path / "packages" / "lib"
    member.mkdir(parents=True)
    _write_config(tmp_path, "")
    raw = read_config_data(member, tmp_path)
    assert raw.own_file is None
    assert raw.file == tmp_path / "scaldys-project.toml"
    assert load_config(member, tmp_path).windows.deployment_mode == "wheel_only"


def test_load_config_reads_compiled_modules(tmp_path):
    _write_config(tmp_path, '[cython]\ncompiled_modules = ["myapp.core.foo", "myapp.core.bar"]\n')
    assert load_config(tmp_path).cython.compiled_modules == ["myapp.core.foo", "myapp.core.bar"]


def test_load_config_reads_source_root(tmp_path):
    _write_config(tmp_path, '[cython]\nsource_root = "source"\n')
    assert load_config(tmp_path).cython.source_root == "source"


def test_load_config_reads_windows_script_dir(tmp_path):
    _write_config(tmp_path, '[windows]\nscript_dir = "build/win"\n')
    assert load_config(tmp_path).windows.script_dir == "build/win"


def test_load_config_partial_cython_section(tmp_path):
    """Keys absent from a partial [cython] section take their defaults."""
    _write_config(tmp_path, "[cython]\ncompiled_modules = []\n")
    config = load_config(tmp_path)
    assert config.cython.source_root == "src"
    assert config.windows.script_dir == "packaging/windows"


def test_load_config_reads_public_doc_dirs(tmp_path):
    _write_config(tmp_path, '[docs]\npublic_doc_dirs = ["manual"]\n')
    assert load_config(tmp_path).docs.public_doc_dirs == ["manual"]


def test_load_config_reads_markdown_targets(tmp_path):
    _write_config(tmp_path, '[format]\nmarkdown_targets = ["README.md", "docs/manual"]\n')
    assert load_config(tmp_path).format.markdown_targets == ["README.md", "docs/manual"]


def test_load_config_reads_empty_markdown_targets(tmp_path):
    """An explicit empty list of markdown_targets is kept."""
    _write_config(tmp_path, "[format]\nmarkdown_targets = []\n")
    assert load_config(tmp_path).format.markdown_targets == []


def test_load_config_exe_name_defaults_to_none(tmp_path):
    """exe_name is None when not set, so the project name is used."""
    _write_config(tmp_path, "")
    assert load_config(tmp_path).windows.exe_name is None


def test_load_config_reads_exe_name(tmp_path):
    _write_config(tmp_path, '[windows]\nexe_name = "trill"\n')
    assert load_config(tmp_path).windows.exe_name == "trill"


@pytest.mark.parametrize(
    "value", ['""', '"  "', '"bin/trill"', r"'bin\trill'", '"trill.exe"', "42"]
)
def test_load_config_rejects_invalid_exe_name(tmp_path, value):
    """exe_name must be a plain file base name."""
    _write_config(tmp_path, f"[windows]\nexe_name = {value}\n")
    with pytest.raises(ConfigError, match="exe_name"):
        load_config(tmp_path)


def _write(tmp_path, text):
    _write_config(tmp_path, text)
    return load_config(tmp_path)


def test_a_platform_section_does_not_leak_into_the_other(tmp_path):
    cfg = _write(
        tmp_path,
        '[windows]\nscript_dir = "pkg/win"\ndeployment_mode = "pyinstaller"\nexe_name = "trill"\n'
        '[linux]\ndeployment_mode = "wheel_only"\n',
    )
    assert (cfg.windows.script_dir, cfg.windows.deployment_mode, cfg.windows.exe_name) == (
        "pkg/win",
        "pyinstaller",
        "trill",
    )
    assert cfg.windows.bundle_pyruntime is False
    # Nothing of [windows] leaks into [linux].
    assert cfg.linux.deployment_mode == "wheel_only"
    assert cfg.linux.exe_name is None


def test_app_is_the_fallback_of_every_platform(tmp_path):
    cfg = _write(
        tmp_path,
        '[app]\ndeployment_mode = "pyinstaller"\nexe_name = "trill"\n'
        '[windows]\ndeployment_mode = "pyruntime"\n',
    )
    assert cfg.windows.deployment_mode == "pyruntime"  # the platform section wins
    assert cfg.windows.exe_name == "trill"
    assert cfg.linux.deployment_mode == "pyinstaller"
    assert cfg.linux.exe_name == "trill"
    assert cfg.platform("linux") is cfg.linux


def test_linux_defaults(tmp_path):
    cfg = _write(tmp_path, "")
    assert cfg.linux.script_dir == "packaging/linux"
    assert cfg.linux.archive == "tar.gz"
    assert cfg.linux.architectures == ["x86_64", "aarch64"]
    assert cfg.linux.manylinux == "2_28"


def test_linux_reads_its_section(tmp_path):
    cfg = _write(
        tmp_path,
        '[linux]\nscript_dir = "pkg/linux"\narchitectures = ["x86_64"]\nmanylinux = "2_34"\n',
    )
    assert (cfg.linux.script_dir, cfg.linux.architectures, cfg.linux.manylinux) == (
        "pkg/linux",
        ["x86_64"],
        "2_34",
    )


@pytest.mark.parametrize(
    "text",
    [
        '[app]\ndeployment_mode = "frozen"\n',
        '[linux]\ndeployment_mode = "frozen"\n',
        '[app]\nexe_name = "bin/trill"\n',
        '[linux]\narchive = "zip"\n',
        '[linux]\narchitectures = ["armv7l"]\n',
        "[linux]\narchitectures = []\n",
        '[linux]\nmanylinux = "2.28"\n',
    ],
)
def test_invalid_app_or_linux_settings_are_rejected(tmp_path, text):
    with pytest.raises(RuntimeError, match=r"\[(app|linux)\]"):
        _write(tmp_path, text)


def test_console_defaults_to_true(tmp_path):
    cfg = _write(tmp_path, '[app]\ndeployment_mode = "pyinstaller"\n')
    assert cfg.app.console is None
    assert cfg.windows.console is True


def test_console_of_app_applies_to_windows(tmp_path):
    cfg = _write(tmp_path, '[app]\ndeployment_mode = "pyinstaller"\nconsole = false\n')
    assert cfg.app.console is False
    assert cfg.windows.console is False


def test_console_of_windows_wins_over_app(tmp_path):
    cfg = _write(
        tmp_path,
        '[app]\ndeployment_mode = "pyinstaller"\nconsole = false\n[windows]\nconsole = true\n',
    )
    assert cfg.windows.console is True


@pytest.mark.parametrize(
    ("section", "text"),
    [
        ("app", 'console = "no"\n'),
        ("windows", '[windows]\nconsole = "no"\n'),
    ],
)
def test_console_must_be_a_boolean(tmp_path, section, text):
    _write_config(tmp_path, '[app]\ndeployment_mode = "pyinstaller"\n' + text)
    with pytest.raises(ConfigError, match=rf"\[{section}\] console must be true or false"):
        load_config(tmp_path)


def test_unknown_platform():
    from scaldys_project.common.config import BuildConfig

    with pytest.raises(ValueError, match="macos"):
        BuildConfig().platform("macos")


_ROOT = Path(__file__).resolve().parents[3]


def test_the_reference_file_documents_every_setting():
    """scaldys-project.toml, the user guide's full reference, names every section and key."""
    import dataclasses
    import re

    from scaldys_project.common.config import BuildConfig

    text = (_ROOT / "scaldys-project.toml").read_text(encoding="utf-8")
    for section in dataclasses.fields(BuildConfig):
        assert re.search(rf"^(# )?\[{section.name}\]$", text, re.MULTILINE), section.name
        for key in dataclasses.fields(section.type):  # type: ignore[arg-type]
            assert re.search(rf"^(# )?{key.name} = ", text, re.MULTILINE), (
                f"[{section.name}] {key.name}"
            )


def test_the_reference_file_keeps_the_defaults_of_scaldys_project():
    """
    The reference file is scaldys-project's own: wheel_only, the user guide shipped,
    README.md and the design documents formatted, otherwise the defaults.
    """
    from scaldys_project.common.config import BuildConfig, DocsConfig, FormatConfig

    expected = BuildConfig(
        app=AppConfig(deployment_mode="wheel_only"),
        docs=DocsConfig(public_doc_dirs=["user_guide"]),
        format=FormatConfig(markdown_targets=["README.md", "docs/design"]),
    )
    assert load_config(_ROOT) == expected


def test_the_user_guide_includes_the_reference_file():
    """The user guide includes scaldys-project.toml rather than a copy that would drift."""
    page = _ROOT / "docs/user_guide/source/topics/scaldys_project_toml_reference.rst"
    text = page.read_text(encoding="utf-8")
    assert ".. literalinclude:: ../../../../scaldys-project.toml" in text
    assert (page.parent / "../../../../scaldys-project.toml").resolve() == (
        _ROOT / "scaldys-project.toml"
    )
    assert ".. code-block:: toml" not in text


def test_ci_typecheck_platforms_default_to_unset(tmp_path):
    _write_config(tmp_path, "")
    assert load_config(tmp_path).ci.typecheck_platforms is None


def test_ci_typecheck_platforms_are_read_without_repetitions(tmp_path):
    _write_config(tmp_path, '[ci]\ntypecheck_platforms = ["linux", "macos", "linux"]\n')
    assert load_config(tmp_path).ci.typecheck_platforms == ["linux", "macos"]


@pytest.mark.parametrize(
    "value",
    ["[]", '"linux"', '["linux", "darwin"]', '["Windows"]', "[1]"],
)
def test_ci_typecheck_platforms_must_be_known_platforms(tmp_path, value):
    _write_config(tmp_path, f"[ci]\ntypecheck_platforms = {value}\n")
    with pytest.raises(ConfigError, match=r"\[ci\] typecheck_platforms must be"):
        load_config(tmp_path)


def test_ci_of_a_member_is_the_roots(tmp_path):
    member = tmp_path / "packages" / "lib"
    member.mkdir(parents=True)
    _write_config(tmp_path, '[ci]\ntypecheck_platforms = ["linux"]\n')
    (member / "scaldys-project.toml").write_text(
        '[ci]\ntypecheck_platforms = ["macos"]\n', encoding="utf-8"
    )
    raw = read_config_data(member, tmp_path)
    assert setting_source(raw, "ci", "typecheck_platforms") == SOURCE_ROOT
    assert load_config(member, tmp_path).ci.typecheck_platforms == ["linux"]


def test_ci_of_a_standalone_project_is_its_own(tmp_path):
    _write_config(tmp_path, '[ci]\ntypecheck_platforms = ["windows"]\n')
    raw = read_config_data(tmp_path)
    assert setting_source(raw, "ci", "typecheck_platforms") == SOURCE_PROJECT


def test_bundle_extras_must_be_a_list(tmp_path):
    from scaldys_project.common.config import load_config

    write_file(tmp_path / "scaldys-project.toml", '[app]\nbundle_extras = "all"\n')
    with pytest.raises(RuntimeError, match="bundle_extras"):
        load_config(tmp_path)


def test_config_root_defaults_merge(tmp_workspace):
    """Root scaldys-project.toml gives defaults; member keys win, section by section."""
    (tmp_workspace.app / "scaldys-project.toml").write_text(
        '[app]\ndeployment_mode = "wheel_only"\n[windows]\ndeployment_mode = "pyinstaller"\nexe_name = "wa"\n\n'
        '[format]\nmarkdown_targets = ["ignored.md"]\n'
    )
    (tmp_workspace.root / "scaldys-project.toml").write_text(
        '[cython]\ncompiled_modules = ["wsapp.core"]\n\n'
        '[windows]\nscript_dir = "pkg/win"\ndeployment_mode = "wheel_only"\n\n'
        '[format]\nmarkdown_targets = ["README.md"]\n'
    )
    config = load_config(tmp_workspace.app, tmp_workspace.root)
    assert config.cython.compiled_modules == ["wsapp.core"]  # from the root
    assert config.windows.script_dir == "pkg/win"  # from the root
    assert config.windows.deployment_mode == "pyinstaller"  # member wins
    assert config.windows.exe_name == "wa"
    assert config.format.markdown_targets == ["README.md"]  # root only

    # Without a workspace root, only the member file is read (as before).
    alone = load_config(tmp_workspace.app)
    assert alone.cython.compiled_modules == []
    assert alone.format.markdown_targets == ["ignored.md"]


def test_config_merged_value_is_validated(tmp_workspace):
    """A bad value inherited from the root is still rejected."""
    (tmp_workspace.lib / "scaldys-project.toml").unlink()
    (tmp_workspace.root / "scaldys-project.toml").write_text(
        '[app]\ndeployment_mode = "wheel_only"\n[windows]\ndeployment_mode = "bogus"\n'
    )
    with pytest.raises(RuntimeError, match="deployment_mode"):
        load_config(tmp_workspace.lib, tmp_workspace.root)
