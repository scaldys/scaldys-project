"""Unit tests of ``scaldys_project.common.config_file``: the scaldys-project.toml written."""

import tomllib

import pytest

from scaldys_project.common.config_file import ConfigAnswers, render_config

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("info_logs")]


@pytest.mark.parametrize("kind", ["project", "member", "virtual_root"])
@pytest.mark.parametrize("mode", ["pyinstaller", "pyruntime", "wheel_only"])
def test_render_config_is_valid_toml(kind, mode):
    answers = ConfigAnswers(
        project_name="demo",
        deployment_mode=mode,
        bundle_pyruntime=True,
        exe_name="demo-cli",
        compiled_modules=["demo.core"],
        public_doc_dirs=["manual"],
        markdown_targets=["README.md"],
        kind=kind,
    )
    data = tomllib.loads(render_config(answers))
    assert data["app"]["deployment_mode"] == mode
    assert ("bundle_pyruntime" in data["app"]) is (mode == "pyruntime")
    assert ("cython" in data) is (kind != "virtual_root")
    assert ("format" in data) is (kind != "member")
    assert ("ci" in data) is (kind != "member")  # workspace-wide, as [format]
    if kind != "virtual_root":
        assert data["app"]["exe_name"] == "demo-cli"
        assert data["cython"]["compiled_modules"] == ["demo.core"]
        assert data["docs"]["public_doc_dirs"] == ["manual"]


def test_render_config_documents_what_it_does_not_set():
    text = render_config(ConfigAnswers(project_name="demo", deployment_mode="wheel_only"))
    assert "# exe_name" in text
    assert "# console = true" in text
    assert "# markdown_targets" in text
    assert '# typecheck_platforms = ["windows", "linux", "macos"]' in text
    assert tomllib.loads(text)["ci"] == {}
    assert "# bundle_pyruntime" in text
    assert "configuration.html" in text
    assert "markdown_targets" not in tomllib.loads(text).get("format", {})
