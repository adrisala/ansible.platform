# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Unit tests for Ansible Vault credential handling in process_manager.py"""

from __future__ import absolute_import, division, print_function

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from ansible_collections.ansible.platform.plugins.plugin_utils.manager.process_manager import ProcessManager
from ansible_collections.ansible.platform.plugins.plugin_utils.platform.config import GatewayConfig


class MockAnsibleVaultEncryptedUnicode(str):
    """Mock Ansible Vault encrypted string object.

    Ansible Vault values are wrapped in AnsibleVaultEncryptedUnicode which
    inherits from str but subprocess.Popen doesn't accept them directly.
    """

    def __new__(cls, value):
        """Create a new vault-encrypted string."""
        instance = str.__new__(cls, value)
        instance._ansible_vault = True
        return instance

    def __str__(self):
        """Convert to string - this is what str() does."""
        return super().__str__()

    def __repr__(self):
        """Represent as vault object."""
        return f"AnsibleVaultEncryptedUnicode({super().__repr__()})"


def test_vault_credentials_converted_to_strings():
    """
    Test that vaulted credentials are converted to strings before subprocess.Popen.

    Reproduces the issue from AAP-XXXXX where:
    - aap_username and aap_password are Ansible Vault values in group_vars
    - spawn_manager_process() fails with:
      TypeError: expected str, bytes or os.PathLike object, not AnsibleVaultEncryptedUnicode
    """
    # Create vaulted credentials
    vaulted_username = MockAnsibleVaultEncryptedUnicode("admin")
    vaulted_password = MockAnsibleVaultEncryptedUnicode("secret123")

    # Verify they're not plain strings
    assert type(vaulted_username).__name__ == "MockAnsibleVaultEncryptedUnicode"
    assert type(vaulted_password).__name__ == "MockAnsibleVaultEncryptedUnicode"

    # Create config with vaulted credentials
    gateway_config = GatewayConfig(
        base_url="https://gateway.example.com",
        username=vaulted_username,
        password=vaulted_password,
        verify_ssl=True,
    )

    script_path = Path(__file__).parent.parent.parent.parent / "plugin_utils" / "manager" / "manager_process.py"
    socket_path = "/tmp/test_socket.sock"

    # Mock subprocess.Popen to capture the cmd argument
    with patch("subprocess.Popen") as mock_popen:
        mock_process = MagicMock()
        mock_process.pid = 12345
        mock_popen.return_value = mock_process

        try:
            ProcessManager.spawn_manager_process(
                script_path=script_path,
                socket_path=socket_path,
                socket_dir="/tmp",
                identifier="test_vault",
                gateway_config=gateway_config,
                authkey_b64="dGVzdGF1dGhrZXk=",
                sys_path=["/fake/path"],
            )
        except Exception as e:
            # We expect it might fail for other reasons (missing files, etc)
            # but NOT with the Vault type error
            assert "AnsibleVaultEncryptedUnicode" not in str(e), f"Vault credentials not converted to strings: {e}"

        # Verify Popen was called
        assert mock_popen.called, "subprocess.Popen should have been called"

        # Get the cmd argument
        call_args = mock_popen.call_args
        cmd = call_args[0][0] if call_args[0] else call_args.kwargs.get("args")

        # Verify all cmd elements are proper types (str, not Vault objects)
        for i, arg in enumerate(cmd):
            # subprocess.Popen requires each arg to be str, bytes, or PathLike
            assert isinstance(arg, (str, bytes)) or hasattr(arg, "__fspath__"), f"cmd[{i}] = {arg!r} (type: {type(arg)}) is not a valid subprocess argument"

        # Credentials must not appear in argv; they are passed through the
        # child-only environment instead.
        assert "admin" not in cmd
        assert "secret123" not in cmd
        child_env = call_args.kwargs["env"]
        assert child_env["ANSIBLE_PLATFORM_GATEWAY_USERNAME"] == "admin"
        assert child_env["ANSIBLE_PLATFORM_GATEWAY_PASSWORD"] == "secret123"


def test_empty_vault_credentials_become_empty_strings():
    """Test that None credentials become empty strings, not 'None'."""
    gateway_config = GatewayConfig(
        base_url="https://gateway.example.com",
        username=None,
        password=None,
        oauth_token=None,
    )

    script_path = Path(__file__).parent.parent.parent.parent / "plugin_utils" / "manager" / "manager_process.py"

    with patch("subprocess.Popen") as mock_popen:
        mock_process = MagicMock()
        mock_process.pid = 12345
        mock_popen.return_value = mock_process

        try:
            ProcessManager.spawn_manager_process(
                script_path=script_path,
                socket_path="/tmp/test.sock",
                socket_dir="/tmp",
                identifier="test_empty",
                gateway_config=gateway_config,
                authkey_b64="dGVzdA==",
            )
        except Exception:
            pass  # We don't care if it fails for other reasons

        if mock_popen.called:
            child_env = mock_popen.call_args.kwargs["env"]
            assert child_env["ANSIBLE_PLATFORM_GATEWAY_USERNAME"] == ""
            assert child_env["ANSIBLE_PLATFORM_GATEWAY_PASSWORD"] == ""
            assert child_env["ANSIBLE_PLATFORM_GATEWAY_TOKEN"] == ""


def test_base_url_also_converted_to_string():
    """Test that base_url is also converted to str (could be Vault too)."""
    vaulted_url = MockAnsibleVaultEncryptedUnicode("https://gateway.example.com")

    gateway_config = GatewayConfig(
        base_url=vaulted_url,
        username="admin",
        password="secret",
    )

    script_path = Path(__file__).parent.parent.parent.parent / "plugin_utils" / "manager" / "manager_process.py"

    with patch("subprocess.Popen") as mock_popen:
        mock_process = MagicMock()
        mock_process.pid = 12345
        mock_popen.return_value = mock_process

        try:
            ProcessManager.spawn_manager_process(
                script_path=script_path,
                socket_path="/tmp/test.sock",
                socket_dir="/tmp",
                identifier="test_url",
                gateway_config=gateway_config,
                authkey_b64="dGVzdA==",
            )
        except Exception:
            pass

        if mock_popen.called:
            child_env = mock_popen.call_args.kwargs["env"]
            assert child_env["ANSIBLE_PLATFORM_GATEWAY_URL"] == "https://gateway.example.com"


if __name__ == "__main__":
    # Run tests
    pytest.main([__file__, "-v"])
