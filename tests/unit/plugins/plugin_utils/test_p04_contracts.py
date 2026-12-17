"""Regression tests for P04 result, validation, and coercion contracts."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from ansible_collections.ansible.platform.plugins.action.feature_flag import ActionModule as FeatureFlagAction
from ansible_collections.ansible.platform.plugins.plugin_utils.api.eda.v1.event_stream import EventStreamTransformMixin_v1
from ansible_collections.ansible.platform.plugins.plugin_utils.api.gateway.v1.team import TeamTransformMixin_v1


def test_validation_error_identifies_unsupported_parameters():
    action = FeatureFlagAction.__new__(FeatureFlagAction)
    action._display = MagicMock()

    with pytest.raises(Exception, match="Unsupported parameters for feature_flag module"):
        action._validate_data({"unknown_option": True}, {"argument_spec": {"name": {"type": "str"}}}, "input")


def test_feature_flag_output_preserves_documented_read_only_fields():
    action = FeatureFlagAction.__new__(FeatureFlagAction)
    action._display = MagicMock()
    argspec = {"argument_spec": {"name": {"type": "str"}, "value": {"type": "bool"}}}
    manager_result = {
        "id": 4,
        "name": "FEATURE_TEST",
        "value": True,
        "ui_name": "Test",
        "condition": "always",
        "required": False,
        "support_level": "core",
        "visibility": True,
        "toggle_type": "run-time",
        "description": "desc",
        "support_url": "https://example.invalid",
        "labels": ["test"],
        "state": True,
    }

    output, extra_flat = action._format_resource_output(manager_result, argspec)

    assert output["ui_name"] == "Test"
    assert output["labels"] == ["test"]
    assert output["state"] is True


def test_event_stream_result_includes_webhook_url():
    result = EventStreamTransformMixin_v1.from_api(
        {"id": 5, "name": "stream", "url": "https://example.invalid/webhook/5/", "uuid": "12345678-1234-5678-1234-567812345678"},
        {"manager": None},
    )

    assert result.url == "https://example.invalid/webhook/5/"


def test_team_result_preserves_ansible_id_from_resource_summary():
    result = TeamTransformMixin_v1.from_api(
        {
            "id": 9,
            "name": "team",
            "organization": 2,
            "summary_fields": {"resource": {"ansible_id": "team-uuid"}},
        },
        {"manager": None},
    )

    assert result.ansible_id == "team-uuid"
