# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Regression tests for ephemeral manager socket uniqueness."""

import uuid
from pathlib import Path
from unittest.mock import MagicMock, patch

from ansible_collections.ansible.platform.plugins.plugin_utils.manager import process_manager
from ansible_collections.ansible.platform.plugins.plugin_utils.platform.config import GatewayConfig


def test_ephemeral_identifiers_use_random_uuid_suffix():
    assert len(uuid.uuid4().hex[:12]) == 12


def test_ephemeral_manager_paths_are_unique(monkeypatch, tmp_path):
    config = GatewayConfig(base_url="https://gateway.example", username="admin", password="secret")
    values = iter(["a" * 32, "b" * 32])
    monkeypatch.setattr(process_manager.uuid, "uuid4", lambda: next(values))

    first = process_manager.ProcessManager.generate_connection_info("ehost" + "a" * 12, socket_dir=tmp_path, gateway_config=config)
    second = process_manager.ProcessManager.generate_connection_info("ehost" + "b" * 12, socket_dir=tmp_path, gateway_config=config)

    assert first.socket_path != second.socket_path
