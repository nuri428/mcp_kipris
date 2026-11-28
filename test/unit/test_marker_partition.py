"""Every test must be classifiable as unit (mocked) or integration (live API).

CI runs `-m "not integration"` without secrets on fork PRs, so a live-API test
that slips through unmarked would fail there (and would hit the real API on
every run). Marking is automatic by location: anything under test/unit is
`unit`, everything else under test/ is `integration`.
"""

import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]


def _collect(*marker_args):
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "test", "--collect-only", "-q", "-p", "no:cacheprovider", *marker_args],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout[-500:] + result.stderr[-500:]
    return [line.split("::")[0] for line in result.stdout.splitlines() if "::" in line]


def test_not_integration_selects_only_files_under_test_unit():
    files = set(_collect("-m", "not integration"))

    assert files, "no tests collected"
    assert all(name.startswith("test/unit/") for name in files), sorted(
        f for f in files if not f.startswith("test/unit/")
    )


def test_integration_selects_only_files_outside_test_unit():
    files = set(_collect("-m", "integration"))

    assert files, "no integration tests collected"
    assert not any(name.startswith("test/unit/") for name in files)


def test_unit_and_integration_partition_every_test():
    everything = _collect()
    unit = _collect("-m", "unit")
    integration = _collect("-m", "integration")

    assert len(unit) + len(integration) == len(everything)
