# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Regression tests for declared runtime dependencies."""

from pathlib import Path


def test_requests_runtime_dependency_is_declared():
    requirements = Path(__file__).parents[2] / "requirements.txt"
    assert "requests" in requirements.read_text()
