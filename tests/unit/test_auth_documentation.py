# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from ansible_collections.ansible.platform.plugins.doc_fragments.auth import ModuleDocFragment


def test_token_precedence_is_documented():
    assert "token authentication takes precedence" in ModuleDocFragment.DOCUMENTATION
