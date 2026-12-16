# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Regression tests for ansible-core deprecation compatibility."""

from pathlib import Path


def test_collection_does_not_import_removed_six_or_text_modules():
    root = Path(__file__).parents[2] / "plugins"
    source = "\n".join(path.read_text() for path in root.rglob("*.py"))
    assert "ansible.module_utils.six" not in source
    assert "ansible.module_utils._text" not in source
