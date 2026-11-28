"""The published package is installed with pip, which ignores uv.lock.

`mcp[cli]>=1.6.0` had no upper bound, so when mcp 2.x shipped (it removed
`Server.list_tools`, renamed `McpError`, ...) every fresh install of 0.1.3 and
0.1.4 failed at import, while CI stayed green because it installs from uv.lock.
These tests keep the declared range inside what is actually verified.
"""

import tomllib
from pathlib import Path

import pytest
from packaging.requirements import Requirement

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]


def _mcp_requirement():
    dependencies = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    (requirement,) = [Requirement(d) for d in dependencies if Requirement(d).name == "mcp"]
    return requirement


def test_mcp_range_excludes_the_incompatible_2x_series():
    spec = _mcp_requirement().specifier

    assert "2.0.0" not in spec
    assert "2.3.0" not in spec


@pytest.mark.parametrize("version", ["1.9.4", "1.30.0"])
def test_mcp_range_includes_the_versions_that_are_actually_tested(version):
    # 1.9.4 is what uv.lock (and so the unit job) runs; 1.30.0 is what a fresh pip
    # install resolves, which the package-smoke CI job runs.
    assert version in _mcp_requirement().specifier


@pytest.mark.parametrize("version", ["1.6.0", "1.8.0"])
def test_mcp_range_excludes_old_versions_that_fail_with_current_pydantic(version):
    assert version not in _mcp_requirement().specifier
