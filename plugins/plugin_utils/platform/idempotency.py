"""Helpers for comparing values across API and Ansible representations."""

import json
from typing import Any

import yaml


def canonical_json_object(value: Any) -> Any:
    """Return one comparison form for a dict or its JSON object string."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (json.JSONDecodeError, TypeError):
            try:
                value = yaml.safe_load(value)
            except yaml.YAMLError:
                return value
        if not isinstance(value, (dict, list)):
            return value

    if isinstance(value, (dict, list)):
        try:
            return json.dumps(value, sort_keys=True, default=str)
        except (TypeError, ValueError):
            return value
    return value
