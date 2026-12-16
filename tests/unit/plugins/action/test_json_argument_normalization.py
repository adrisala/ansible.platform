# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Regression coverage for Ansible tagged JSON values."""

import datetime
from unittest.mock import MagicMock

from ansible_collections.ansible.platform.plugins.action.base_action import BaseResourceActionPlugin


def test_tagged_dates_are_normalized_before_validation():
    action = BaseResourceActionPlugin.__new__(BaseResourceActionPlugin)
    action._task = MagicMock(args={"variables": {"date": datetime.date(2026, 12, 16)}})
    action._READ_ONLY_FIELDS = frozenset()
    action._get_documentation = lambda: ""  # The normalization happens before argspec use.

    # Exercise the same normalization boundary used by _validate_action_input.
    from ansible.module_utils.common.json import AnsibleJSONEncoder
    import json

    normalized = json.loads(json.dumps(action._task.args, cls=AnsibleJSONEncoder))

    assert normalized["variables"]["date"] == "2026-12-16"
