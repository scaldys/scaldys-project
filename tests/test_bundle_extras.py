"""Extras an application bundles: [app] bundle_extras and the workspace closure."""

from pathlib import Path

import pytest

from scaldys_project.common.build import BuildEnvironment
from scaldys_project.common.workspace import WorkspaceError, load_workspace
from scaldys_project.platforms.linux import LinuxBuildEnvironment
from tests.helpers import make_member, write_config, write_file


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    """An umbrella app with extras, like trill-py; 'core' has an extra 'report'."""
    root = tmp_path / "ws"
    write_file(
        root / "pyproject.toml",
        '[tool.uv.workspace]\nmembers = ["packages/*"]\n'
        "[tool.uv.sources]\n"
        + "".join(
            f"{n} = {{ workspace = true }}\n" for n in ("store", "report", "core", "viz", "app")
        ),
    )
    write_file(root / ".python-version", "3.13\n")
    make_member(root, "store", version="1.0.0", mode="wheel_only")
    make_member(root, "report", version="1.0.0", mode="wheel_only", dependencies=["store==1.0.0"])
    make_member(
        root,
        "core",
        version="1.0.0",
        mode="wheel_only",
        dependencies=["store==1.0.0"],
        extra_project='[project.optional-dependencies]\nreport = ["report==1.0.0"]\n',
    )
    make_member(root, "viz", version="1.0.0", mode="wheel_only", dependencies=["store==1.0.0"])
    make_member(
        root,
        "app",
        version="1.0.0",
        mode="pyinstaller",
        dependencies=["store==1.0.0"],
        main=True,
        extra_project="[project.optional-dependencies]\n"
        'rotating = ["core[report]==1.0.0"]\n'
        'viz = ["viz==1.0.0"]\n'
        'all = ["app[rotating,viz]"]\n',
    )
    return root


def test_the_closure_without_extras(ws):
    assert load_workspace(ws).internal_closure("app") == ["store"]


def test_an_extra_and_the_extras_it_asks_of_another_member(ws):
    # rotating -> core[report] -> report, and core and report need store.
    closure = load_workspace(ws).internal_closure("app", ["rotating"])
    assert set(closure) == {"store", "core", "report"}
    assert closure[0] == "store"


def test_an_extra_that_names_the_member_itself(ws):
    assert set(load_workspace(ws).internal_closure("app", ["all"])) == {
        "store",
        "core",
        "report",
        "viz",
    }


def test_an_unknown_extra(ws):
    with pytest.raises(WorkspaceError, match="no extra 'nope'"):
        load_workspace(ws).internal_closure("app", ["nope"])


def test_extras_order_the_build(ws):
    order = load_workspace(ws).topological_order()
    assert order.index("viz") < order.index("app")
    assert order.index("report") < order.index("core") < order.index("app")


def test_bundle_extras_in_the_environment(ws):
    app = ws / "packages" / "app"
    write_file(
        app / "scaldys-project.toml",
        '[app]\ndeployment_mode = "pyinstaller"\nbundle_extras = ["rotating"]\n',
    )
    env = BuildEnvironment(app)
    assert [m.name for m in env.internal_closure()] in (
        ["store", "core", "report"],
        ["store", "report", "core"],
    )
    assert env.requirement == "app[rotating]"
    assert env._check_internal_constraints() == []
    linux = LinuxBuildEnvironment(app, arch="x86_64")
    assert linux.script_values()["REQUIREMENT"] == "app[rotating]==1.0.0"


def test_an_unknown_bundled_extra_is_a_compliance_issue(ws):
    app = ws / "packages" / "app"
    write_config(app, '[app]\nbundle_extras = ["nope"]\n')
    issues = BuildEnvironment(app)._check_internal_constraints()
    assert any("bundle_extras names 'nope'" in i for i in issues)


def test_a_bundled_extra_constraint_is_checked(ws):
    app = ws / "packages" / "app"
    text = (
        (app / "pyproject.toml").read_text().replace('viz = ["viz==1.0.0"]', 'viz = ["viz==2.0.0"]')
    )
    write_file(app / "pyproject.toml", text)
    write_config(app, '[app]\nbundle_extras = ["viz"]\n')
    issues = BuildEnvironment(app)._check_internal_constraints()
    assert any("viz==2.0.0" in i for i in issues)


def test_without_bundle_extras_the_requirement_is_the_name(ws):
    assert BuildEnvironment(ws / "packages" / "app").requirement == "app"


def test_bundle_extras_must_be_a_list(tmp_path):
    from scaldys_project.common.config import load_config

    write_file(tmp_path / "scaldys-project.toml", '[app]\nbundle_extras = "all"\n')
    with pytest.raises(RuntimeError, match="bundle_extras"):
        load_config(tmp_path)
