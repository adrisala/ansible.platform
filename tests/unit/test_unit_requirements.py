# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from pathlib import Path


def test_unit_test_requirements_include_manager_dependencies():
    requirements = (Path(__file__).parent / "requirements.txt").read_text()
    assert "requests" in requirements
