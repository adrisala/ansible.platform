"""Regression tests for P03 natural-key and scope resolution fixes."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from ansible_collections.ansible.platform.plugins.plugin_utils.api.controller.v2.job_template import (
    JobTemplateTransformMixin_v2,
)
from ansible_collections.ansible.platform.plugins.plugin_utils.api.eda.v1.decision_environment import (
    DecisionEnvironmentTransformMixin_v1,
)
from ansible_collections.ansible.platform.plugins.plugin_utils.platform.base_client import BaseAPIClient
from ansible_collections.ansible.platform.plugins.plugin_utils.platform.base_transform import BaseTransformMixin
from ansible_collections.ansible.platform.plugins.plugin_utils.platform.config import GatewayConfig
from ansible_collections.ansible.platform.plugins.plugin_utils.platform.exceptions import APIError


class _LookupClient(BaseAPIClient):
    def _authenticate(self):
        pass

    def _detect_api_version(self):
        return "2"

    def _detect_service_version(self, service):
        return "2"

    def _get_json(self, *args, **kwargs):
        return {}

    def _post_json(self, *args, **kwargs):
        return {}

    def _probe_service_root(self, service):
        return {}, None

    def execute(self, *args, **kwargs):
        return {}

    def search_api(self, endpoint, query_params=None, **kwargs):
        if endpoint.endswith("/p03-literal++name/"):
            raise APIError("not found", status_code=404)
        if endpoint.endswith("/inventories") and query_params == {"name": "p03-literal++name"}:
            return {"count": 1, "results": [{"id": 7, "name": "p03-literal++name"}]}
        if endpoint.endswith("/organizations/"):
            return {"count": 0, "results": []}
        return {"count": 0, "results": []}


def test_literal_plus_plus_name_is_resolved_before_composite_parsing():
    client = _LookupClient(GatewayConfig("https://gateway.example"))

    assert client.lookup_resource_id("inventories", "name", "p03-literal++name", service="controller") == 7


def test_path_like_named_key_is_rejected_before_any_request():
    client = _LookupClient(GatewayConfig("https://gateway.example"))

    with pytest.raises(ValueError, match="path separators and dot segments"):
        client.lookup_resource_id("inventories", "name", "anything++/../7", service="controller")


def test_empty_scope_reference_is_rejected():
    client = _LookupClient(GatewayConfig("https://gateway.example"))

    with pytest.raises(ValueError, match="must not be empty"):
        client.lookup_resource_id("organizations", "name", "", service="controller")


def test_eda_decision_environment_uses_eda_organization_namespace():
    manager = MagicMock()
    manager.lookup_resource_id.side_effect = [983]
    instance = MagicMock(
        name="de",
        new_name=None,
        credential=None,
        organization_name="Org",
        description=None,
        image_url="image",
        pull_policy=None,
        id=None,
    )

    result = DecisionEnvironmentTransformMixin_v1.from_ansible_data(instance, {"manager": manager, "operation": "create"})

    assert result.organization_id == 983
    manager.lookup_resource_id.assert_called_once_with("organizations", "name", "Org", service="eda", require_unique=True)


def test_job_template_uses_summary_fields_when_fk_detail_is_forbidden():
    manager = MagicMock()
    manager.search_api.side_effect = APIError("forbidden", status_code=403)
    api_data = {
        "id": 9,
        "name": "JT",
        "project": 42,
        "inventory": None,
        "summary_fields": {"project": {"name": "Private Project"}},
    }

    result = JobTemplateTransformMixin_v2.from_api(api_data, {"manager": manager, "service": "controller", "api_version": "2"})

    assert result.project == "Private Project"


def test_default_transform_lookup_rejects_ambiguous_exact_names():
    with pytest.raises(ValueError, match="matched multiple"):
        BaseTransformMixin.select_find_result(
            {"count": 3, "results": [{"id": 1, "name": "same"}, {"id": 2, "name": "same"}, {"id": 3, "name": "same-copy"}]},
            "name",
            "same",
        )
