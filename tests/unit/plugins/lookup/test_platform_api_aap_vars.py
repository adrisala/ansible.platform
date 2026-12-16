# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Regression tests for lookup connection variables."""

from unittest.mock import MagicMock

from ansible_collections.ansible.platform.plugins.lookup.platform_api import LookupModule


def test_lookup_uses_aap_variables_when_options_are_not_explicit():
    lookup = LookupModule()
    lookup.get_option = MagicMock(
        side_effect=lambda name: {
            "host": None,
            "username": None,
            "password": None,
            "oauth_token": None,
            "verify_ssl": True,
            "request_timeout": 60,
            "aap_max_retries": None,
            "aap_retry_backoff_factor": None,
        }.get(name)
    )

    config = lookup._build_gateway_config(
        variables={
            "aap_hostname": "https://vars.example",
            "aap_username": "vars-user",
            "aap_password": "vars-pass",
            "aap_validate_certs": False,
        },
    )

    assert config.base_url == "https://vars.example"
    assert config.username == "vars-user"
    assert config.password == "vars-pass"
    assert config.verify_ssl is False


def test_explicit_lookup_options_override_aap_variables():
    lookup = LookupModule()
    lookup.get_option = MagicMock(
        side_effect=lambda name: {
            "host": "https://explicit.example",
            "username": "explicit-user",
            "password": "explicit-pass",
            "oauth_token": None,
            "verify_ssl": True,
            "request_timeout": 60,
            "aap_max_retries": None,
            "aap_retry_backoff_factor": None,
        }.get(name)
    )

    config = lookup._build_gateway_config(
        variables={"aap_hostname": "https://vars.example", "aap_username": "vars-user"},
        direct_options={"host": "explicit.example", "username": "explicit-user", "password": "explicit-pass"},
    )

    assert config.base_url == "https://explicit.example"
    assert config.username == "explicit-user"
