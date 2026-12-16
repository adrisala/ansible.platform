# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Regression tests for cross-container persistent-manager isolation."""

from ansible_collections.ansible.platform.plugins.plugin_utils.manager.process_manager import ProcessManager
from ansible_collections.ansible.platform.plugins.plugin_utils.platform.config import GatewayConfig


def test_pid_namespace_is_part_of_manager_identity():
    config = GatewayConfig(base_url="https://gateway.example", username="admin", password="secret")

    first = ProcessManager.manager_identity_hash(config, namespace_id="pid-ns-a")
    second = ProcessManager.manager_identity_hash(config, namespace_id="pid-ns-b")

    assert first != second


def test_namespace_identity_is_stable_within_namespace():
    config = GatewayConfig(base_url="https://gateway.example", username="admin", password="secret")

    assert ProcessManager.manager_identity_hash(config, namespace_id="pid-ns-a") == ProcessManager.manager_identity_hash(config, namespace_id="pid-ns-a")
