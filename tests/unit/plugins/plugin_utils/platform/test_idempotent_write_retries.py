# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Verify that idempotent writes (associate, disassociate, DELETE) are retried
while non-idempotent create POSTs remain single-attempt."""

from io import BytesIO
from unittest.mock import Mock

import pytest
import requests
from urllib.error import HTTPError

from ansible_collections.ansible.platform.plugins.plugin_utils.manager.platform_manager import PlatformService
from ansible_collections.ansible.platform.plugins.plugin_utils.platform.config import GatewayConfig
from ansible_collections.ansible.platform.plugins.plugin_utils.platform.direct_client import DirectHTTPClient
from ansible_collections.ansible.platform.plugins.plugin_utils.platform.exceptions import APIError
from ansible_collections.ansible.platform.plugins.plugin_utils.platform.retry import RetryConfig

URL = "https://gateway.example/api/controller/v2/credentials/1/roles/"
CONFIG = GatewayConfig(base_url="https://gateway.example", max_retries=2, retry_backoff_factor=1)


@pytest.fixture(params=["manager", "direct"])
def client_and_transport(request, monkeypatch):
    monkeypatch.setattr(PlatformService, "_authenticate", lambda self: None)
    monkeypatch.setattr(PlatformService, "get_api_version", lambda self, svc: "2")
    monkeypatch.setattr("time.sleep", lambda _: None)

    def create(status):
        if request.param == "manager":
            client = PlatformService(CONFIG)
            response = requests.Response()
            response.url = URL
            response.status_code = status
            response._content = b"{}"
            transport = Mock(return_value=response)
            for m in ("get", "post", "delete", "put", "patch"):
                monkeypatch.setattr(client.session, m, transport)
        else:
            client = DirectHTTPClient(CONFIG)
            transport = Mock(side_effect=HTTPError(URL, status, "err", {}, BytesIO(b"{}")))
            monkeypatch.setattr(client.session, "open", transport)
        return client, transport, request.param

    return create


def test_associate_post_is_retried(client_and_transport):
    client, transport, mode = client_and_transport(503)

    with pytest.raises((ValueError, APIError)):
        client._make_request("POST", URL, operation="associate", resource="roles")

    assert transport.call_count == 3


def test_disassociate_post_is_retried(client_and_transport):
    client, transport, mode = client_and_transport(503)

    with pytest.raises((ValueError, APIError)):
        client._make_request("POST", URL, operation="disassociate", resource="roles")

    assert transport.call_count == 3


def test_create_post_is_not_retried(client_and_transport):
    client, transport, mode = client_and_transport(503)

    with pytest.raises((ValueError, APIError)):
        client._make_request("POST", URL, operation="create", resource="credentials")

    assert transport.call_count == 1


def test_delete_is_retried(client_and_transport):
    client, transport, mode = client_and_transport(503)

    with pytest.raises((ValueError, APIError)):
        client._make_request("DELETE", URL, operation="delete", resource="credentials")

    assert transport.call_count == 3
