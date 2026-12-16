# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Regression tests for Gateway URL validation."""

import pytest

from ansible_collections.ansible.platform.plugins.plugin_utils.platform.config import GatewayConfig


def test_gateway_url_rejects_api_path_prefix():
    with pytest.raises(ValueError, match="must not include an API path"):
        GatewayConfig(base_url="https://gateway.example/api/v2/jobs/")


def test_gateway_url_accepts_root_path():
    assert GatewayConfig(base_url="https://gateway.example/").base_url == "https://gateway.example/"


def test_gateway_url_accepts_proxy_subpath():
    cfg = GatewayConfig(base_url="https://proxy.example/aap/")
    assert cfg.base_url == "https://proxy.example/aap/"
