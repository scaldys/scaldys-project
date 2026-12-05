import tempfile
from pathlib import Path

import pytest

from scaldys_project.common.config import load_config


def test_load_config_defaults_when_no_file():
    """load_config returns all defaults when scaldys-project.toml is absent."""
    with tempfile.TemporaryDirectory() as tmpdir:
        config = load_config(Path(tmpdir))
    assert config.cython.compiled_modules == []
    assert config.cython.source_root == "src"
    assert config.windows.script_dir == "packaging/windows"
    assert config.docs.public_doc_dirs == []
    assert config.format.markdown_targets is None


def test_load_config_reads_compiled_modules():
    """load_config reads compiled_modules from the [cython] section."""
    with tempfile.TemporaryDirectory() as tmpdir:
        (Path(tmpdir) / "scaldys-project.toml").write_text(
            '[cython]\ncompiled_modules = ["myapp.core.foo", "myapp.core.bar"]\n'
        )
        config = load_config(Path(tmpdir))
    assert config.cython.compiled_modules == ["myapp.core.foo", "myapp.core.bar"]


def test_load_config_reads_source_root():
    """load_config reads source_root from the [cython] section."""
    with tempfile.TemporaryDirectory() as tmpdir:
        (Path(tmpdir) / "scaldys-project.toml").write_text('[cython]\nsource_root = "source"\n')
        config = load_config(Path(tmpdir))
    assert config.cython.source_root == "source"


def test_load_config_reads_windows_script_dir():
    """load_config reads script_dir from the [windows] section."""
    with tempfile.TemporaryDirectory() as tmpdir:
        (Path(tmpdir) / "scaldys-project.toml").write_text('[windows]\nscript_dir = "build/win"\n')
        config = load_config(Path(tmpdir))
    assert config.windows.script_dir == "build/win"


def test_load_config_partial_cython_section():
    """load_config applies defaults for keys absent from a partial [cython] section."""
    with tempfile.TemporaryDirectory() as tmpdir:
        (Path(tmpdir) / "scaldys-project.toml").write_text("[cython]\ncompiled_modules = []\n")
        config = load_config(Path(tmpdir))
    assert config.cython.source_root == "src"
    assert config.windows.script_dir == "packaging/windows"


def test_load_config_empty_file():
    """load_config returns all defaults for an empty scaldys-project.toml."""
    with tempfile.TemporaryDirectory() as tmpdir:
        (Path(tmpdir) / "scaldys-project.toml").write_text("")
        config = load_config(Path(tmpdir))
    assert config.cython.compiled_modules == []
    assert config.cython.source_root == "src"
    assert config.windows.script_dir == "packaging/windows"


def test_load_config_defaults_docs_section():
    """load_config returns an empty list for docs when the section is absent."""
    with tempfile.TemporaryDirectory() as tmpdir:
        config = load_config(Path(tmpdir))
    assert config.docs.public_doc_dirs == []


def test_load_config_reads_public_doc_dirs():
    """load_config reads public_doc_dirs from the [docs] section."""
    with tempfile.TemporaryDirectory() as tmpdir:
        (Path(tmpdir) / "scaldys-project.toml").write_text('[docs]\npublic_doc_dirs = ["manual"]\n')
        config = load_config(Path(tmpdir))
    assert config.docs.public_doc_dirs == ["manual"]


def test_load_config_docs_defaults_when_empty_file():
    """load_config returns docs defaults for an empty scaldys-project.toml."""
    with tempfile.TemporaryDirectory() as tmpdir:
        (Path(tmpdir) / "scaldys-project.toml").write_text("")
        config = load_config(Path(tmpdir))
    assert config.docs.public_doc_dirs == []
    assert config.format.markdown_targets is None


def test_load_config_reads_markdown_targets():
    """load_config reads markdown_targets from the [format] section."""
    with tempfile.TemporaryDirectory() as tmpdir:
        (Path(tmpdir) / "scaldys-project.toml").write_text(
            '[format]\nmarkdown_targets = ["README.md", "docs/manual"]\n'
        )
        config = load_config(Path(tmpdir))
    assert config.format.markdown_targets == ["README.md", "docs/manual"]


def test_load_config_reads_empty_markdown_targets():
    """load_config preserves explicit empty list for markdown_targets."""
    with tempfile.TemporaryDirectory() as tmpdir:
        (Path(tmpdir) / "scaldys-project.toml").write_text("[format]\nmarkdown_targets = []\n")
        config = load_config(Path(tmpdir))
    assert config.format.markdown_targets == []


def test_load_config_exe_name_defaults_to_none():
    """exe_name is None when not set, so the project name is used."""
    with tempfile.TemporaryDirectory() as tmpdir:
        (Path(tmpdir) / "scaldys-project.toml").write_text(
            '[windows]\ndeployment_mode = "pyinstaller"\n'
        )
        config = load_config(Path(tmpdir))
    assert config.windows.exe_name is None


def test_load_config_reads_exe_name():
    """load_config reads exe_name from the [windows] section."""
    with tempfile.TemporaryDirectory() as tmpdir:
        (Path(tmpdir) / "scaldys-project.toml").write_text('[windows]\nexe_name = "trill"\n')
        config = load_config(Path(tmpdir))
    assert config.windows.exe_name == "trill"


@pytest.mark.parametrize(
    "value", ['""', '"  "', '"bin/trill"', r"'bin\trill'", '"trill.exe"', "42"]
)
def test_load_config_rejects_invalid_exe_name(value):
    """load_config rejects exe_name values that are not a plain file base name."""
    with tempfile.TemporaryDirectory() as tmpdir:
        (Path(tmpdir) / "scaldys-project.toml").write_text(f"[windows]\nexe_name = {value}\n")
        with pytest.raises(RuntimeError, match="exe_name"):
            load_config(Path(tmpdir))


# --- [app] and [linux] ---------------------------------------------------------


def _write(tmp_path, text):
    (tmp_path / "scaldys-project.toml").write_text(text, encoding="utf-8")
    return load_config(tmp_path)


def test_a_windows_only_configuration_is_unchanged(tmp_path):
    cfg = _write(
        tmp_path,
        '[windows]\nscript_dir = "pkg/win"\ndeployment_mode = "pyinstaller"\nexe_name = "trill"\n',
    )
    assert (cfg.windows.script_dir, cfg.windows.deployment_mode, cfg.windows.exe_name) == (
        "pkg/win",
        "pyinstaller",
        "trill",
    )
    assert cfg.windows.bundle_pyruntime is False
    # [linux] has its defaults: nothing of [windows] leaks into it.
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
    cfg = load_config(tmp_path)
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


def test_unknown_platform():
    from scaldys_project.common.config import BuildConfig

    with pytest.raises(ValueError, match="macos"):
        BuildConfig().platform("macos")


_ROOT = Path(__file__).resolve().parents[1]


def test_the_reference_file_documents_every_setting():
    """scaldys-project.toml, the manual's full reference, names every section and key."""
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
    """The reference file is scaldys-project's own: it configures nothing beyond the defaults."""
    from scaldys_project.common.config import BuildConfig, FormatConfig

    expected = BuildConfig(format=FormatConfig(markdown_targets=["README.md"]))
    assert load_config(_ROOT) == expected


def test_the_manual_includes_the_reference_file():
    """The manual includes scaldys-project.toml rather than a copy that would drift."""
    page = _ROOT / "docs/manual/source/users/topics/scaldys_project_toml_reference.rst"
    text = page.read_text(encoding="utf-8")
    assert ".. literalinclude:: ../../../../../scaldys-project.toml" in text
    assert (page.parent / "../../../../../scaldys-project.toml").resolve() == (
        _ROOT / "scaldys-project.toml"
    )
    assert ".. code-block:: toml" not in text
