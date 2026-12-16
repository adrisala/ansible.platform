# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Regression tests for connection-variable scoping."""

from ansible_collections.ansible.platform.plugins.plugin_utils.platform.config import extract_gateway_config


def test_generic_inventory_variables_do_not_change_connection():
    config = extract_gateway_config(
        task_args={"aap_hostname": "https://gateway.example", "aap_username": "admin", "aap_password": "secret"},
        host_vars={"validate_certs": False, "request_timeout": 0.001, "max_retries": 0},
        environment={"AAP_VALIDATE_CERTS": "true"},
    )

    assert config.verify_ssl is True
    assert config.request_timeout == 10.0
    assert config.max_retries is None


def test_generic_gateway_url_inventory_variable_is_ignored():
    config = extract_gateway_config(
        task_args={},
        host_vars={"gateway_url": "https://wrong.example"},
        environment={"AAP_HOSTNAME": "https://right.example"},
    )

    assert config.base_url == "https://right.example"
