"""Regression tests for P05 value normalization."""

from __future__ import annotations

from ansible_collections.ansible.platform.plugins.plugin_utils.platform.idempotency import canonical_json_object


def test_yaml_mapping_and_json_mapping_have_same_canonical_form():
    desired = {"a": 1, "nested": {"b": [True, "x"]}}
    stored = "a: 1\nnested:\n  b: [true, x]\n"

    assert canonical_json_object(desired) == canonical_json_object(stored)


def test_yaml_dates_are_serializable_for_comparison():
    desired = {"date": "2026-12-15"}
    stored = "date: 2026-12-15\n"

    assert canonical_json_object(desired) == canonical_json_object(stored)
