# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Regression tests for authentication setup errors."""

import base64
from unittest.mock import MagicMock, patch

import pytest

from ansible_collections.ansible.platform.plugins.plugin_utils.platform.config import GatewayConfig
from ansible_collections.ansible.platform.plugins.plugin_utils.platform.direct_client import DirectHTTPClient
from ansible_collections.ansible.platform.plugins.plugin_utils.platform.exceptions import AuthenticationError


def test_basic_auth_header_supports_utf8_password():
    client = DirectHTTPClient.__new__(DirectHTTPClient)
    client._auth_lock = __import__("threading").Lock()
    client.credential_store = type(
        "Store", (), {"get_auth_credentials": lambda self: ("admin", "päss", None)}
    )()
    client.session = type("Session", (), {"headers": {}})()
    client._last_auth_error = None

    client._authenticate()

    expected = base64.b64encode("admin:päss".encode("utf-8")).decode("ascii")
    assert client.session.headers["Authorization"] == f"Basic {expected}"


def test_auth_failure_raises_authentication_error():
    """PlatformService.__init__ must raise AuthenticationError, not silently continue."""
    from ansible_collections.ansible.platform.plugins.plugin_utils.manager.platform_manager import PlatformService

    config = GatewayConfig(
        base_url="https://gateway.example",
        username="admin",
        password="wrong",
    )

    with patch.object(PlatformService, "_authenticate", side_effect=RuntimeError("bad creds")):
        with pytest.raises(AuthenticationError, match="Authentication setup failed"):
            PlatformService(config)
