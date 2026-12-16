# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Regression tests for manager credential transport."""

from pathlib import Path
from unittest.mock import MagicMock, patch

from ansible_collections.ansible.platform.plugins.plugin_utils.manager.process_manager import ProcessManager
from ansible_collections.ansible.platform.plugins.plugin_utils.platform.config import GatewayConfig


def test_spawn_manager_does_not_put_credentials_in_argv():
    config = GatewayConfig(base_url="https://gateway.example", username="admin", password="secret", oauth_token="token")
    fake_process = MagicMock()

    with patch("ansible_collections.ansible.platform.plugins.plugin_utils.manager.process_manager.subprocess.Popen", return_value=fake_process) as popen:
        ProcessManager.spawn_manager_process(
            script_path=Path("/tmp/manager_process.py"),
            socket_path="/tmp/manager.sock",
            socket_dir="/tmp",
            identifier="host",
            gateway_config=config,
            authkey_b64="authkey",
        )

    argv = popen.call_args.args[0]
    assert "secret" not in argv
    assert "token" not in argv
    environment = popen.call_args.kwargs["env"]
    assert environment["ANSIBLE_PLATFORM_GATEWAY_PASSWORD"] == "secret"
    assert environment["ANSIBLE_PLATFORM_GATEWAY_TOKEN"] == "token"
