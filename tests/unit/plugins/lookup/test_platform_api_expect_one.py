# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Regression tests for expect_one pagination semantics."""

from unittest.mock import Mock

import pytest
from ansible.errors import AnsibleError

from ansible_collections.ansible.platform.plugins.lookup import platform_api
from ansible_collections.ansible.platform.plugins.plugin_utils.manager import process_manager


def test_expect_one_uses_server_match_count(monkeypatch):
    client = Mock(search_api=Mock(return_value={"count": 3, "results": [{"id": 1}]}), _process=None)
    monkeypatch.setattr(process_manager, "spawn_ephemeral_client", Mock(return_value=(client, None)))
    monkeypatch.setattr(process_manager.ProcessManager, "terminate_manager_process", lambda process: None)

    plugin = platform_api.LookupModule()
    plugin._options = {"expect_objects": False, "expect_one": True, "return_objects": True, "return_ids": False, "max_objects": 1000, "query_params": {}, "return_all": False}
    plugin.get_option = lambda name: plugin._options.get(name)
    plugin.set_options = lambda **kwargs: plugin._options.update(kwargs.get("direct") or {})
    with pytest.raises(AnsibleError, match="obtained 3"):
        plugin.run(["users"], expect_one=True)
